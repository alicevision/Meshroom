import pytest

from meshroom.common import DataListModel


def test_insertRemoveResetSetRow():
    m = DataListModel(keys=["a", "b"])
    m.insert(0, [{"a": 1, "b": 2}, {"a": 3, "b": 4}])
    assert len(m) == 2 and m.at(1) == {"a": 3, "b": 4}
    m.removeAt(0)
    assert list(m) == [{"a": 3, "b": 4}]
    m.setRow(0, {"a": 5, "b": 6})
    assert m.at(0)["a"] == 5
    m.reset([{"a": 7, "b": 8}] * 3)
    assert m.size() == 3


def test_removeOutOfRangeRaisesAndKeepsState():
    m = DataListModel(keys=["a"])
    with pytest.raises(IndexError):
        m.removeAt(0)
    m.insert(0, [{"a": 1}])
    rev = m.revision
    with pytest.raises(IndexError):
        m.removeAt(1, 2)
    assert len(m) == 1 and m.revision == rev


def _qtModel(keys=("a", "b"), rows=()):
    pytest.importorskip("PySide6.QtCore", exc_type=ImportError)
    from meshroom.common.qt import DataListModel as QtDataListModel
    m = QtDataListModel(keys=list(keys))
    m.insert(0, list(rows))
    return m


def _counter(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls


def test_qtRemoveEmitsOneRowsRemoved():
    m = _qtModel(["a"], [{"a": i} for i in range(10000)])
    removed, count, revision = _counter(m.rowsRemoved), _counter(m.countChanged), _counter(m.revisionChanged)
    m.removeAt(5000)
    assert len(removed) == 1 and len(count) == 1 and len(revision) == 1
    assert m.count == 9999


def test_qtResetEmitsModelReset():
    m = _qtModel(["a"], [{"a": 1}])
    reset, inserted, removed = _counter(m.modelReset), _counter(m.rowsInserted), _counter(m.rowsRemoved)
    m.reset([{"a": 2}, {"a": 3}])
    assert len(reset) == 1 and not inserted and not removed


def test_qtRolesAndData():
    m = _qtModel(rows=[{"a": 1, "b": 2}, {"a": 3, "b": 4}])
    roles = {name: role for role, name in m.roleNames().items()}
    assert {b"a", b"b", b"element"} <= set(roles)
    assert m.data(m.index(1), roles[b"a"]) == 3
    assert m.data(m.index(1), roles[b"element"]) == {"a": 3, "b": 4}


def test_qtSetRowEmitsDataChanged():
    m = _qtModel(rows=[{"a": 1, "b": 2}, {"a": 3, "b": 4}, {"a": 5, "b": 6}])
    changed = _counter(m.dataChanged)
    m.setRow(1, {"a": 9, "b": 9})
    assert len(changed) == 1
    assert changed[0][0].row() == 1 and changed[0][1].row() == 1
