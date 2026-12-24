"""
Rows of the nodes of a graph whose nodes are already assigned to columns, for the graph auto-layout.

The graph is split into chains of nodes linked from one column to the next, the longest ones first. Each chain is
placed on a single row, the closest to the nodes it is linked to that keeps its links from crossing the others.

This module has no Qt dependency so that its logic can be unit tested.
"""

from collections import defaultdict


def _cross(a, b, c, d):
    """ Return whether the segments [a, b] and [c, d] cross each other. """
    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return side(c, d, a) * side(c, d, b) < 0 and side(a, b, c) * side(a, b, d) < 0


def computeRows(nodes, columns, edges):
    """
    Return the row of each node, starting from 0.

    Args:
        nodes (list): the nodes to lay out.
        columns (dict): the column of each node.
        edges (iterable): the (source, destination) pairs; only the edges going from one of the nodes to another
                          one in a further column are used.
    """
    nodes = sorted(nodes, key=columns.get)
    neighbors, previous = defaultdict(list), defaultdict(list)
    for src, dst in dict.fromkeys(edges):
        if src in columns and dst in columns and columns[src] < columns[dst]:
            neighbors[src].append(dst)
            neighbors[dst].append(src)
            if columns[dst] == columns[src] + 1:
                previous[dst].append(src)

    # Split the graph into chains of nodes of consecutive columns, the longest ones first
    chains, remaining = [], dict.fromkeys(nodes)
    while remaining:
        length, origin = {}, {}
        for node in remaining:
            origin[node] = max((n for n in previous[node] if n in remaining), key=length.get, default=None)
            length[node] = length.get(origin[node], 0) + 1
        chain = [max(remaining, key=length.get)]
        while origin[chain[-1]] is not None:
            chain.append(origin[chain[-1]])
        chains.append(chain)
        for node in chain:
            del remaining[node]

    # Place the chains one after the other, starting with the ones that have the most links with the placed ones
    rows, used, links = {}, set(), []
    while chains:
        chain = max(chains, key=lambda c: sum(n in rows for node in c for n in neighbors[node]))
        chains.remove(chain)
        chainLinks = [(node, n) for node in chain for n in neighbors[node] if n in rows]
        linkedRows = [rows[n] for _, n in chainLinks] or [0]

        def isFree(row):
            return not any((row, columns[node]) in used for node in chain)

        def cost(row):
            crossings = sum(
                _cross((columns[node], row), (columns[n], rows[n]), (columns[a], rows[a]), (columns[b], rows[b]))
                for node, n in chainLinks for a, b in links if n not in (a, b))
            return crossings + sum(abs(row - r) for r in linkedRows), abs(row), row < 0

        # Candidates: the free rows among the used ones, and the ones just above and below
        usedRows = [row for row, _ in used] or [0]
        row = min(filter(isFree, range(min(usedRows) - 1, max(usedRows) + 2)), key=cost)
        for node in chain:
            rows[node] = row
            used.add((row, columns[node]))
        links += chainLinks + list(zip(chain, chain[1:]))

    firstRow = min(rows.values(), default=0)
    return {node: row - firstRow for node, row in rows.items()}
