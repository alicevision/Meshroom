from meshroom.ui.graphLayout import computeRows


def test_chainStaysOnOneRow():
    nodes = ["a", "b", "c", "d"]
    columns = {node: column for column, node in enumerate(nodes)}
    assert computeRows(nodes, columns, [("a", "b"), ("b", "c"), ("c", "d")]) == {"a": 0, "b": 0, "c": 0, "d": 0}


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


def test_irrelevantEdgesAreIgnored():
    # Edge within a column, backward edge and edges with nodes that are not laid out
    edges = [("b", "c"), ("c", "a"), ("a", "other"), ("other", "b"), ("a", "b")]
    assert computeRows(["a", "b", "c"], {"a": 0, "b": 1, "c": 1}, edges) == {"a": 0, "b": 0, "c": 1}
    assert computeRows([], {}, edges) == {}
