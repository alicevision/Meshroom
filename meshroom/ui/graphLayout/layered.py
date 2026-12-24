"""
Layered layout of a directed graph, flowing from left to right.

Python port of the layout pipeline of dagre (https://github.com/dagrejs/dagre), restricted to what a graph of nodes
of identical size needs:
  1. columns: network simplex ranking (Gansner et al., "A Technique for Drawing Directed Graphs", 1993),
  2. order within the columns: barycenter sweeps keeping the ordering with the fewest crossings,
  3. coordinate within the columns: Brandes and Köpf, "Fast and Simple Horizontal Coordinate Assignment", 2001.
Ties are broken as dagre does, to produce the same layouts.

dagre is distributed under the MIT License:

Copyright (c) 2012-2014 Chris Pettitt

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to
permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
from bisect import bisect_right, insort
from collections import defaultdict
from statistics import median

_ROOT = "_root"  # virtual node linked to all the nodes during the ranking


def _dfs(roots, neighbors):
    """ Traverse the graph depth-first from 'roots': return the nodes in preorder, in postorder, and their parents. """
    preorder, postorder, parents = [], [], {}
    for root in roots:
        if root in parents:
            continue
        parents[root] = None
        preorder.append(root)
        stack = [(root, iter(neighbors(root)))]
        while stack:
            node, remaining = stack[-1]
            child = next((n for n in remaining if n not in parents), None)
            if child is None:
                postorder.append(stack.pop()[0])
            else:
                parents[child] = node
                preorder.append(child)
                stack.append((child, iter(neighbors(child))))
    return preorder, postorder, parents


def _adjacency(edges):
    """ Return the predecessors and the successors of each node, in the order of the edges. """
    predecessors, successors = defaultdict(list), defaultdict(list)
    for src, dst in edges:
        successors[src].append(dst)
        predecessors[dst].append(src)
    return predecessors, successors


def _computeRanks(nodes, edges):
    """
    Network simplex: return the rank of each node that minimizes the total length of the edges.

    Args:
        nodes (list of str): the nodes
        edges (dict): for each edge (source, destination), its minimal length and its weight
    """
    predecessors, successors = _adjacency(edges)

    def slack(edge):
        return ranks[edge[1]] - ranks[edge[0]] - edges[edge][0]

    # Initial feasible ranking: each node as close as possible to its successors
    ranks = {}
    for node in _dfs(nodes, successors.__getitem__)[1]:
        ranks[node] = min((ranks[n] - edges[node, n][0] for n in successors[node]), default=0)

    # Spanning tree of tight edges (edges that have their minimal length)
    tree = {nodes[0]: {}}  # for each node, its neighbors in the tree
    cutValues = {}  # for each edge of the tree, stored as a sorted pair, its cut value

    def addTreeEdge(a, b):
        tree.setdefault(b, {})[a] = tree[a][b] = True
        cutValues[min(a, b), max(a, b)] = None

    while True:
        for root in list(tree):
            stack = [(root, iter(predecessors[root] + successors[root]))]
            while stack:
                node, remaining = stack[-1]
                child = next((n for n in remaining if n not in tree
                              and slack((n, node) if (n, node) in edges else (node, n)) == 0), None)
                if child is None:
                    stack.pop()
                else:
                    addTreeEdge(node, child)
                    stack.append((child, iter(predecessors[child] + successors[child])))
        if len(tree) == len(nodes):
            break
        # Make tight the edge with the least slack between the tree and the other nodes
        edge = min((e for e in edges if (e[0] in tree) != (e[1] in tree)), key=slack)
        delta = slack(edge) if edge[0] in tree else -slack(edge)
        for node in tree:
            ranks[node] += delta

    def treeNeighbors(node):
        return sorted(tree[node], key=lambda n: n > node)

    def updateCutValues():
        """ Number the nodes of the tree (postorder) and compute the cut value of its edges. """
        preorder, postorder, parents = _dfs(tree, treeNeighbors)
        lim = {node: i for i, node in enumerate(postorder)}
        low = dict(lim)
        for node in postorder[:-1]:
            parent = parents[node]
            low[parent] = min(low[parent], low[node])
            # Cut value: weight of the edges from the tail component to the head one, minus the opposite ones
            isTail = (node, parent) in edges
            value = edges[(node, parent) if isTail else (parent, node)][1]
            for src, dst in [(n, node) for n in predecessors[node]] + [(node, n) for n in successors[node]]:
                other = dst if src == node else src
                if other == parent:
                    continue
                sign = 1 if (src == node) == isTail else -1
                value += sign * edges[src, dst][1]
                if other in tree[node]:
                    value -= sign * cutValues[min(node, other), max(node, other)]
            cutValues[min(node, parent), max(node, parent)] = value
        return preorder, parents, low, lim

    preorder, parents, low, lim = updateCutValues()
    # Replace the tree edges of negative cut value by the non-tree edge of minimal slack that reconnects the tree
    while True:
        leaving = next((edge for edge, value in cutValues.items() if value < 0), None)
        if leaving is None:
            break
        src, dst = leaving if leaving in edges else leaving[::-1]
        flip = lim[src] > lim[dst]
        tail = dst if flip else src

        def isDescendant(node):
            return low[tail] <= lim[node] <= lim[tail]

        entering = min((e for e in edges if flip == isDescendant(e[0]) and flip != isDescendant(e[1])), key=slack)
        del cutValues[leaving], tree[src][dst], tree[dst][src]
        addTreeEdge(*sorted(entering))
        preorder, parents, low, lim = updateCutValues()
        for node in preorder[1:]:
            parent = parents[node]
            ranks[node] = ranks[parent] - edges[node, parent][0] if (node, parent) in edges \
                else ranks[parent] + edges[parent, node][0]
    return ranks


def _computeOrder(layers, predecessors, successors):
    """
    Order the nodes of each layer to reduce the edge crossings: sort each layer by the mean position of the neighbors
    in the previous layer, sweeping alternatively downwards and upwards, and keep the best ordering.

    Args:
        layers (list of list): the nodes of each rank
        predecessors, successors (dict): the neighbors of each node in the previous and in the next layer

    Returns:
        dict: the position of each node in its layer
    """
    ranks = {node: rank for rank, layer in enumerate(layers) for node in layer}
    # Initial order: depth-first traversal from the nodes of lowest rank
    counts = defaultdict(int)
    order = {}
    for node in _dfs(sorted(ranks, key=ranks.get), successors.__getitem__)[0]:
        order[node] = counts[ranks[node]]
        counts[ranks[node]] += 1

    def sweep(neighbors, sweptLayers, switchBias):
        biasRight = True
        for layer in sweptLayers:
            entries = [(sum(order[n] for n in neighbors[node]) / len(neighbors[node]) if neighbors[node] else None,
                        -i if biasRight else i, i, node) for i, node in enumerate(layer)]
            barycenters = [entry[0] for entry in entries if entry[0]]
            if switchBias and len(set(barycenters)) < len(barycenters):
                biasRight = not biasRight
            # The nodes without neighbors keep their index, the other ones are sorted by barycenter around them
            fixed = [entry for entry in entries if entry[0] is None]
            result = []
            for entry in sorted(entry for entry in entries if entry[0] is not None) + [None]:
                while fixed and fixed[0][2] <= len(result):
                    result.append(fixed.pop(0))
                if entry:
                    result.append(entry)
            for i, entry in enumerate(result):
                order[entry[-1]] = i

    def countCrossings():
        count = 0
        for layer in layers:
            positions = []  # sorted positions of the destination of the edges already visited
            for node in sorted(layer, key=order.get):
                for position in sorted(order[n] for n in successors[node]):
                    count += len(positions) - bisect_right(positions, position)
                    insort(positions, position)
        return count

    best, bestCount = order, float("inf")
    i = sinceBest = 0
    while sinceBest < 4:
        if i % 2:
            sweep(predecessors, layers[1:], i % 4 >= 2)
        else:
            sweep(successors, layers[::-1], i % 4 >= 2)
        count = countCrossings()
        if count <= bestCount:
            sinceBest = sinceBest if count == bestCount else 0
            best, bestCount = dict(order), count
        i += 1
        sinceBest += 1
    return best


def _computeCoordinates(layers, predecessors, successors, size, isDummy, nodeSep, edgeSep):
    """
    Brandes-Köpf: return the coordinate of the center of each node within its layer. Each node is aligned with a
    median neighbor, in four ways (upwards or downwards, leftwards or rightwards), and gets the mean of the two median
    coordinates of these four layouts.

    Args:
        layers (list of list): the ordered nodes of each rank
        predecessors, successors (dict): the neighbors of each node in the previous and in the next layer
        size (callable): the size of a node along the layers
        isDummy (callable): whether a node is an intermediate point of a long edge
        nodeSep, edgeSep (float): the space between two nodes and between two long edges
    """
    order = {node: i for layer in layers for i, node in enumerate(layer)}
    # Edges crossing the straight part of a long edge: they give way to it
    conflicts = set()
    for previous, layer in zip(layers, layers[1:]):
        start = scanned = 0
        for i, node in enumerate(layer):
            inner = next((n for n in predecessors[node] if isDummy(n)), None) if isDummy(node) else None
            end = len(previous) if inner is None else order[inner]
            if inner is not None or i == len(layer) - 1:
                for scan in layer[scanned:i + 1]:
                    conflicts.update(frozenset((n, scan)) for n in predecessors[scan]
                                     if not start <= order[n] <= end and not (isDummy(n) and isDummy(scan)))
                scanned, start = i + 1, end

    def separation(a, b):
        return (size(a) + size(b)) / 2 + sum(edgeSep if isDummy(n) else nodeSep for n in (a, b)) / 2

    def align(layers, neighbors):
        """ Group the nodes into blocks of nodes aligned with a median neighbor, then compact the blocks. """
        position = {node: i for layer in layers for i, node in enumerate(layer)}
        root = {node: node for node in position}
        aligned = set()
        for layer in layers:
            last = -1
            for node in layer:
                candidates = sorted(neighbors[node], key=position.get)
                for n in candidates[(len(candidates) - 1) // 2:len(candidates) // 2 + 1]:
                    if node not in aligned and last < position[n] and frozenset((node, n)) not in conflicts:
                        root[node] = root[n]
                        aligned.add(node)
                        last = position[n]
        # Minimal distance between the blocks, from the neighbors within the layers
        before, after = defaultdict(dict), defaultdict(dict)
        for layer in layers:
            for a, b in zip(layer, layer[1:]):
                distance = max(separation(a, b), before[root[b]].get(root[a], 0))
                before[root[b]][root[a]] = after[root[a]][root[b]] = distance
        blocks = list(dict.fromkeys(root[node] for layer in layers for node in layer))
        xs = {}
        # Blocks as close as possible to the previous ones, then blocks without constraint moved next to the next ones
        for block in _dfs(blocks, before.__getitem__)[1]:
            xs[block] = max((xs[b] + distance for b, distance in before[block].items()), default=0)
        for block in _dfs(blocks, after.__getitem__)[1]:
            xs[block] = min((xs[b] - distance for b, distance in after[block].items()), default=xs[block])
        return {node: xs[root[node]] for node in position}

    layouts = []
    for neighbors, orientedLayers in ((predecessors, layers), (successors, layers[::-1])):
        layouts.append(align(orientedLayers, neighbors))
        mirrored = align([layer[::-1] for layer in orientedLayers], neighbors)
        layouts.append({node: -x for node, x in mirrored.items()})

    # Align the layouts on the narrowest one: the leftwards ones on its minimum, the rightwards ones on its maximum
    def width(xs):
        return max(x + size(node) / 2 for node, x in xs.items()) - min(x - size(node) / 2 for node, x in xs.items())

    reference = min(layouts, key=width)
    for i, xs in enumerate(layouts):
        delta = max(reference.values()) - max(xs.values()) if i % 2 else min(reference.values()) - min(xs.values())
        layouts[i] = {node: x + delta for node, x in xs.items()}
    return {node: median(xs[node] for xs in layouts) for node in order}


def computePositions(nodes, edges, nodeWidth, nodeHeight, spacing):
    """
    Compute the position of the nodes of a directed graph laid out from left to right.

    Args:
        nodes (list of str): the names of the nodes to lay out
        edges (list of tuple): the edges of the graph as (source, destination) names
        nodeWidth, nodeHeight (int): the size of a node
        spacing (int): the space between two nodes

    Returns:
        dict: the (x, y) position of the top-left corner of each node, the top-left corner of the layout being (0, 0)
    """
    if not nodes:
        return {}
    names = set(nodes)
    edges = [edge for edge in dict.fromkeys(edges) if names.issuperset(edge) and edge[0] != edge[1]]
    # Reverse the edges closing a cycle
    finished = {node: i for i, node in enumerate(_dfs(nodes, _adjacency(edges)[1].__getitem__)[1])}
    edges = list(dict.fromkeys(edge if finished[edge[0]] > finished[edge[1]] else edge[::-1] for edge in edges))

    # Columns: edges are at least two ranks long, the odd ranks being left to the long edges
    rankedEdges = {edge: (2, 1) for edge in edges}
    rankedEdges.update({(_ROOT, node): (1, 0) for node in nodes})
    ranks = _computeRanks(nodes + [_ROOT], rankedEdges)
    firstRank = min(ranks[node] for node in nodes)
    layers = [[] for _ in range(max(ranks[node] for node in nodes) - firstRank + 1)]
    for node in nodes:
        layers[ranks[node] - firstRank].append(node)
    # Split the edges into edges between consecutive ranks, by adding dummy nodes (numbered)
    dummies = []
    shortEdges = []
    for src, dst in edges:
        for rank in range(ranks[src] + 1, ranks[dst]):
            dummies.append((rank - firstRank, len(dummies)))
            shortEdges.append((src, len(dummies) - 1))
            src = len(dummies) - 1
        shortEdges.append((src, dst))
    for rank, dummy in dummies:
        layers[rank].append(dummy)
    predecessors, successors = _adjacency(shortEdges)

    def isDummy(node):
        return isinstance(node, int)

    order = _computeOrder(layers, predecessors, successors)
    layers = [sorted(layer, key=order.get) for layer in layers]
    ys = _computeCoordinates(layers, predecessors, successors, lambda node: 0 if isDummy(node) else nodeHeight,
                             isDummy, spacing, spacing / 2)
    xs = {}
    x = 0
    for layer in layers:
        width = max((0 if isDummy(node) else nodeWidth for node in layer), default=0)
        xs.update({node: x + width / 2 for node in layer})
        x += width + spacing / 2
    left, top = min(xs[node] for node in nodes), min(ys[node] for node in nodes)
    return {node: (xs[node] - left, ys[node] - top) for node in nodes}
