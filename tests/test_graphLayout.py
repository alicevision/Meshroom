from meshroom.ui.graphLayout.backdrops import findContents, fitToContents
from meshroom.ui.graphLayout.chains import computeRows
from meshroom.ui.graphLayout.layered import computePositions


def test_parallelBranchesDoNotSwap():
    # Nodes listed in an order that makes the two branches cross when the columns are filled in this order
    nodes = ["root", "up1", "down1", "down2", "up2", "end"]
    columns = {"root": 0, "up1": 1, "down1": 1, "up2": 2, "down2": 2, "end": 3}
    edges = [("root", "up1"), ("root", "down1"), ("up1", "up2"), ("down1", "down2"), ("up2", "end"), ("down2", "end")]
    rows = computeRows(nodes, columns, edges)
    assert rows["root"] == rows["up1"] == rows["up2"] == rows["end"]
    assert rows["down1"] == rows["down2"] != rows["up1"]


def test_nodesOfAColumnDoNotOverlap():
    nodes = list(range(40))
    columns = {node: node % 8 for node in nodes}
    edges = [(a, b) for a in nodes for b in nodes if columns[a] < columns[b] and (a * 7 + b * 3) % 11 == 0]
    rows = computeRows(nodes, columns, edges)
    assert min(rows.values()) == 0
    assert len({(columns[node], rows[node]) for node in nodes}) == len(nodes)


def test_layeredLayoutMatchesDagre():
    # Two branches and a long edge, with nodes listed in an arbitrary order: positions computed by dagre itself
    nodes = ["end", "a2", "b1", "a1", "root", "b2"]
    edges = [("root", "a1"), ("root", "b1"), ("a1", "a2"), ("b1", "b2"), ("a2", "end"), ("b2", "end"), ("root", "end")]
    assert computePositions(nodes, edges, 160, 120, 40) == {
        "root": (0, 0), "b1": (200, 0), "b2": (400, 0), "end": (600, 0), "a1": (200, 160), "a2": (400, 160)}


def test_layeredLayoutUntanglesBranches():
    # Two chains interleaved in the list of nodes: each one is straight, and they do not cross
    nodes = ["a0", "b0", "b1", "a1", "a2", "b2"]
    edges = [("a0", "a1"), ("b0", "b1"), ("a1", "a2"), ("b1", "b2")]
    positions = computePositions(nodes, edges, 160, 120, 40)
    assert [positions[n][0] for n in nodes] == [0, 0, 200, 200, 400, 400]
    assert positions["a0"][1] == positions["a1"][1] == positions["a2"][1]
    assert positions["b0"][1] == positions["b1"][1] == positions["b2"][1] != positions["a0"][1]


def test_layeredLayoutOfAnyGraph():
    # Cycle, self-loop, duplicated edge, edge with an unknown node, isolated node
    nodes = ["a", "b", "c", "alone"]
    edges = [("a", "b"), ("b", "c"), ("c", "a"), ("a", "a"), ("a", "b"), ("c", "other")]
    positions = computePositions(nodes, edges, 160, 120, 40)
    assert set(positions) == set(nodes) and len(set(positions.values())) == len(nodes)
    assert min(x for x, _ in positions.values()) == min(y for _, y in positions.values()) == 0
    assert computePositions([], edges, 160, 120, 40) == {}


def test_backdropsFollowTheirContents():
    # A backdrop holding two nodes and a backdrop nested around the first one, an empty backdrop, a node outside
    rects = {"a": (0, 0, 160, 120), "b": (200, 300, 160, 120), "outside": (1000, 0, 160, 120),
             "outer": (-30, -60, 400, 500), "inner": (-10, -10, 180, 140), "empty": (2000, 2000, 600, 400)}
    contents = findContents(["outer", "inner", "empty"], rects)
    assert contents == {"inner": ["a"], "outer": ["a", "b", "inner"]}
    # Once the nodes are moved, each backdrop holds the same items with the same margins: the empty one is left as is
    movedRects = {"a": (500, 500, 160, 120), "b": (700, 500, 160, 120), "outside": (0, 0, 160, 120)}
    fitted = fitToContents(contents, rects, movedRects)
    assert fitted == {"inner": (490, 490, 180, 140), "outer": (470, 440, 400, 210)}
    assert findContents(["outer", "inner", "empty"], {**rects, **movedRects, **fitted}) == contents


def test_layoutOfASubsetOfTheNodes():
    # Only the given nodes are laid out, from the origin, whatever their links with the other nodes of the graph
    nodes = ["b", "c", "a"]
    edges = [("in", "a"), ("a", "b"), ("b", "out"), ("in", "c"), ("c", "out")]
    positions = computePositions(nodes, edges, 160, 120, 40)
    rows = computeRows(nodes, {"a": 0, "b": 1, "c": 0}, edges)
    assert {node: x for node, (x, _) in positions.items()} == {"a": 0, "b": 200, "c": 0}
    for ys in ({node: y for node, (_, y) in positions.items()}, rows):
        assert set(ys) == set(nodes) and min(ys.values()) == 0
        assert ys["a"] == ys["b"] != ys["c"]
