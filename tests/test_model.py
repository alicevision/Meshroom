import pytest

from PySide6.QtCore import QObject, Property

from meshroom.common.core import CoreDictModel, CoreListModel
from meshroom.common.qt import QObjectListModel, QTypedObjectListModel


class DummyNode(QObject):

    def __init__(self, name="", parent=None):
        super(DummyNode, self).__init__(parent)
        self._name = name

    def getName(self):
        return self._name

    name = Property(str, getName)


def test_DictModel_add_remove():
    for DictModel in (CoreDictModel, QObjectListModel):
        m = DictModel(keyAttrName='name')
        node = DummyNode("DummyNode_1")
        m.add(node)
        assert len(m) == 1
        assert len(m.keys()) == 1
        assert len(m.values()) == 1
        assert m.get("DummyNode_1") == node

        assert m.get("something") is None
        with pytest.raises(KeyError):
            m.getr("something")

        m.pop("DummyNode_1")
        assert len(m) == 0
        assert len(m.keys()) == 0
        assert len(m.values()) == 0


def test_listModel_typed_add():
    m = QTypedObjectListModel(T=DummyNode)
    assert m.roleForName('name') != -1

    node = DummyNode("DummyNode_1")
    m.add(node)
    assert m.data(m.index(0), m.roleForName('name')) == "DummyNode_1"

    obj = QObject()
    with pytest.raises(TypeError):
        m.add(obj)


def test_listModel_removeIndices_insertIndices():
    for ListModel in (CoreListModel, QObjectListModel):
        m = ListModel()
        nodes = [DummyNode(str(i)) for i in range(6)]
        m.extend(list(nodes))
        counts = []
        if hasattr(m, "countChanged"):
            m.countChanged.connect(lambda: counts.append(len(m)))

        # Scattered, consecutive and repeated indices, in any order
        m.removeIndices([4, 0, 1, 4])
        assert [m.at(i) for i in range(len(m))] == [nodes[2], nodes[3], nodes[5]]

        # Insert new objects at the indices of the removed ones
        # (the removed objects are deleted by the Qt model: they cannot be inserted back)
        newNodes = {4: DummyNode("new4"), 0: DummyNode("new0"), 1: DummyNode("new1")}
        m.insertIndices(newNodes)
        assert [m.at(i) for i in range(len(m))] == [newNodes[0], newNodes[1], nodes[2], nodes[3], newNodes[4], nodes[5]]

        if ListModel is QObjectListModel:
            # The count is notified once per call
            assert counts == [3, 6]
