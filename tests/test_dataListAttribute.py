import copy
import threading

import pytest

from meshroom.common import DataListModel
from meshroom.core import desc, hashValue
from meshroom.core.attribute import attributeDescriptionFactory
from meshroom.core.dataListAttribute import DataListAttribute
from meshroom.core.graph import Graph, loadGraph
from meshroom.core.node import Node
from meshroom.nodes.general.GraphIO import GraphInput

from .dataListNodes import VIEWPOINT_ITEMS, NodeWithViewpointsList, NodeWithViewpointsData, NodeWithDataListOutput
from .utils import registeredNodeTypes


def makeDesc():
    return desc.DataList(name="viewpoints", items=VIEWPOINT_ITEMS)


@pytest.mark.parametrize("nested", [
    desc.GroupAttribute(name="grp", label="", description="", items=[]),
    desc.ListAttribute(name="lst", label="", description="",
                       elementDesc=desc.IntParam(name="i", label="", description="", value=0, range=None)),
])
def test_descRejectsNestedItems(nested):
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[nested])


def test_descRejectsKeyableItem():
    item = desc.FloatParam(name="f", label="", description="", value=0.0, range=None, keyable=True, keyType="frame")
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[item])


def test_descRejectsCallableEnabled():
    item = desc.IntParam(name="i", label="", description="", value=0, range=None, enabled=lambda node: True)
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[item])


def test_descRejectsCallableValue():
    item = desc.IntParam(name="i", label="", description="", value=lambda attr: 0, range=None)
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[item])


def test_descRejectsCommandLineGroup():
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[], commandLineGroup="allParams")


def test_descValidateValue():
    d = makeDesc()
    assert d.validateValue("[{'viewId': 1}]") == [{"viewId": 1}]
    with pytest.raises(ValueError):
        d.validateValue(5)
    with pytest.raises(ValueError):
        d.validateValue([3])


def test_descMatchDescription():
    d = makeDesc()
    assert d.matchDescription([{"viewId": 1, "path": "a"}])
    assert not d.matchDescription([{"unknown": 1}])
    assert d.matchDescription([])


def test_descAsDictRoundTrip():
    d = makeDesc()
    assert d.invalidate is True
    rebuilt = attributeDescriptionFactory(d.asDict())
    assert isinstance(rebuilt, desc.DataList)
    assert [(i.name, type(i)) for i in rebuilt.items] == [(i.name, type(i)) for i in d.items]
    assert d.clone().asDict() == d.asDict()


# --- DataListAttribute: values, serialization, UID (compared with a ListAttribute of GroupAttributes) ---

ROWS = [{"viewId": 10 + i, "poseId": 10 + i, "path": f"/img/{i}.jpg", "intrinsicId": 1, "metadata": "{}"}
        for i in range(5)]


@pytest.fixture
def nodes():
    """ Yield a (listNode, dataNode) pair holding the same viewpoints in object mode and in plain-data mode. """
    with registeredNodeTypes([NodeWithViewpointsList, NodeWithViewpointsData, NodeWithDataListOutput]):
        graph = Graph()
        listNode = graph.addNewNode("NodeWithViewpointsList")
        dataNode = graph.addNewNode("NodeWithViewpointsData")
        yield listNode, dataNode


def setBoth(nodes, value):
    for node in nodes:
        node.viewpoints.value = copy.deepcopy(value)


def nodeUidWithType(node, nodeType):
    """ Compute the UID of 'node' as if it were of type 'nodeType' (the node type is part of the node UID). """
    previousType = node._nodeType
    node._nodeType = nodeType
    try:
        node._computeUid()
        return node._uid
    finally:
        node._nodeType = previousType
        node._computeUid()


def counter(signal):
    calls = []
    signal.connect(lambda *args: calls.append(args))
    return calls


def test_instanceType(nodes):
    _, dataNode = nodes
    assert isinstance(dataNode.viewpoints, DataListAttribute)
    assert isinstance(dataNode.viewpoints.value, DataListModel)
    assert len(dataNode.viewpoints) == 0
    assert dataNode.viewpoints.isDefault
    assert dataNode.viewpoints.getDefaultValue() == []
    assert dataNode.viewpoints.flatStaticChildren == []
    dataNode.viewpoints.value = ROWS
    assert dataNode.evaluateSize() == len(ROWS)


def test_sameUidAsListOfGroups(nodes):
    listNode, dataNode = nodes
    changedMetadata = [dict(row, metadata='{"a": 1}') for row in ROWS]
    uids = []
    for value in (ROWS, [], changedMetadata):
        setBoth(nodes, value)
        assert dataNode.viewpoints.uid() == listNode.viewpoints.uid()
        # The node type is part of the node UID: compare with the list node computed with the same type
        assert dataNode._uid == nodeUidWithType(listNode, dataNode.nodeType)
        uids.append(dataNode._uid)
    # "metadata" does not invalidate: changing it keeps the UID
    assert uids[0] == uids[2]
    assert uids[0] != uids[1]


def test_sameSerializedAndPrimitiveValues(nodes):
    listNode, dataNode = nodes
    defaultRow = {"viewId": -1, "poseId": -1, "path": "", "intrinsicId": -1, "rigId": -1, "subPoseId": -1, "metadata": ""}
    setBoth(nodes, ROWS + [defaultRow, {"path": "/x.jpg"}])
    assert dataNode.viewpoints.getSerializedValue() == listNode.viewpoints.getSerializedValue()
    for exportDefault in (True, False):
        assert dataNode.viewpoints.getPrimitiveValue(exportDefault) == listNode.viewpoints.getPrimitiveValue(exportDefault)
    # The row equal to all defaults is dropped
    assert len(dataNode.viewpoints.getPrimitiveValue(False)) == len(ROWS) + 1


MIXED_ITEMS = [
    desc.FloatParam(name="f", label="F", description="", value=0.5, range=None),
    desc.BoolParam(name="b", label="B", description="", value=False),
    desc.ChoiceParam(name="c", label="C", description="", value="x", values=["x", "y"], exclusive=True),
    desc.ChoiceParam(name="m", label="M", description="", value=["x"], values=["x", "y", "z"], exclusive=False),
    desc.File(name="p", label="P", description="", value=""),
]


class NodeWithMixedList(desc.Node):
    inputs = [desc.ListAttribute(name="rows", commandLineGroup="",
                                 elementDesc=desc.GroupAttribute(name="row", label="R", description="", items=MIXED_ITEMS))]


class NodeWithMixedData(desc.Node):
    inputs = [desc.DataList(name="rows", items=MIXED_ITEMS)]


def test_sameUidAndValuesOnOtherItemTypes():
    """ UID and values parity with a ListAttribute of GroupAttributes for float, bool, choice and file items. """
    rows = [{"f": 1, "b": True, "c": "y", "m": ["z", "x"], "p": "/a/b"}, {"m": "y,z"}, {}]
    with registeredNodeTypes([NodeWithMixedList, NodeWithMixedData]):
        graph = Graph()
        listNode = graph.addNewNode("NodeWithMixedList")
        dataNode = graph.addNewNode("NodeWithMixedData")
        defaultUid = dataNode.rows.uid()
        for node in (listNode, dataNode):
            node.rows.value = copy.deepcopy(rows)
        assert dataNode.rows.uid() == listNode.rows.uid() != defaultUid
        assert dataNode._uid == nodeUidWithType(listNode, dataNode.nodeType)
        assert dataNode.rows.getSerializedValue() == listNode.rows.getSerializedValue()
        assert dataNode.rows.getSerializedValue()[0] == {"f": 1.0, "b": True, "c": "y", "m": ["z", "x"], "p": "/a/b"}
        for exportDefault in (True, False):
            assert dataNode.rows.getPrimitiveValue(exportDefault) == listNode.rows.getPrimitiveValue(exportDefault)


def test_missingFieldsFilledWithDefaults(nodes):
    listNode, dataNode = nodes
    setBoth(nodes, [{"path": "/a.jpg"}])
    assert dataNode.viewpoints.value.at(0) == {"viewId": -1, "poseId": -1, "path": "/a.jpg", "intrinsicId": -1,
                                               "rigId": -1, "subPoseId": -1, "metadata": ""}
    assert dataNode.viewpoints.uid() == listNode.viewpoints.uid()


def test_callerDictsNotMutated(nodes):
    _, dataNode = nodes
    rows = [{"path": "/a.jpg"}]
    dataNode.viewpoints.value = rows
    assert rows == [{"path": "/a.jpg"}]
    assert dataNode.viewpoints.value.at(0) is not rows[0]


@pytest.mark.parametrize("fieldValue", ["12", 12.7, True, "x"])
def test_fieldValidatedLikeObjectMode(nodes, fieldValue):
    listNode, dataNode = nodes
    try:
        listNode.viewpoints.value = [{"viewId": fieldValue}]
    except Exception as exc:
        with pytest.raises(type(exc)):
            dataNode.viewpoints.value = [{"viewId": fieldValue}]
        return
    dataNode.viewpoints.value = [{"viewId": fieldValue}]
    expected = listNode.viewpoints.at(0).viewId.value
    assert dataNode.viewpoints.value.at(0)["viewId"] == expected
    assert type(dataNode.viewpoints.value.at(0)["viewId"]) is type(expected)


def test_unknownKeyRejected(nodes):
    _, dataNode = nodes
    dataNode.viewpoints.value = ROWS
    previous = dataNode.viewpoints.getPrimitiveValue()
    calls = counter(dataNode.viewpoints.valueChanged)
    with pytest.raises(ValueError, match="bogus"):
        dataNode.viewpoints.value = [{"bogus": 1}]
    with pytest.raises(ValueError, match="bogus"):
        dataNode.viewpoints.append({"viewId": 1, "bogus": 1})
    assert dataNode.viewpoints.getPrimitiveValue() == previous
    assert calls == []


def test_removeOutOfRange(nodes):
    _, dataNode = nodes
    dataNode.viewpoints.value = ROWS
    calls = counter(dataNode.viewpoints.valueChanged)
    with pytest.raises(IndexError):
        dataNode.viewpoints.remove(5)
    assert len(dataNode.viewpoints) == 5
    assert calls == []


def test_mutationsEmitOnce(nodes):
    _, dataNode = nodes
    attr = dataNode.viewpoints
    attr.value = ROWS
    calls = counter(attr.valueChanged)
    graphUpdates = []
    originalRequest = attr.requestGraphUpdate
    attr.requestGraphUpdate = lambda: (graphUpdates.append(1), originalRequest())

    def check(expectedLen):
        assert len(calls) == 1 and len(graphUpdates) == 1
        assert len(attr) == expectedLen
        calls.clear()
        graphUpdates.clear()

    attr.insert(1, [{"viewId": 100}, {"viewId": 101}])
    check(7)
    assert [row["viewId"] for row in attr.value][:4] == [10, 100, 101, 11]
    attr.append({"viewId": 102})
    check(8)
    attr.extend([{"viewId": 103}])
    check(9)
    attr.remove(0, 2)
    check(7)
    attr._setValue(ROWS)
    check(5)
    attr._setValue(None)
    check(0)
    attr._setValue(ROWS)
    check(5)
    attr.resetToDefaultValue()
    check(0)
    assert attr.isDefault


def test_upgradeValue(nodes):
    _, dataNode = nodes
    # Unknown keys of an older version are dropped, as GroupAttribute.upgradeValue does
    dataNode.viewpoints.upgradeValue([{"viewId": 1, "removedKey": 2}])
    assert dataNode.viewpoints.value.at(0)["viewId"] == 1
    assert "removedKey" not in dataNode.viewpoints.value.at(0)
    with pytest.raises(RuntimeError):
        dataNode.viewpoints.upgradeValue(5)


def test_removeOneOf10kBoundedSignals(nodes):
    _, dataNode = nodes
    rows = [{"viewId": i, "path": f"/img/{i}.jpg"} for i in range(10001)]

    qtRemoved = None
    try:
        from meshroom.common.qt import DataListModel as QtDataListModel
    except ImportError:
        QtDataListModel = None
    if QtDataListModel is not None:
        # The tests run on the headless backend: use the Qt model for this attribute, to count its model signals
        dataNode.viewpoints._value = QtDataListModel([item.name for item in VIEWPOINT_ITEMS])
        qtRemoved = counter(dataNode.viewpoints.value.rowsRemoved)

    dataNode.viewpoints.value = rows
    calls = counter(dataNode.viewpoints.valueChanged)
    dataNode.viewpoints.remove(0)
    assert len(calls) == 1
    assert len(dataNode.viewpoints) == 10000
    if qtRemoved is not None:
        assert len(qtRemoved) == 1

    # Reference: in object mode, every shifted element (and its children) is notified.
    # The list node is kept out of a graph: building 10k groups in a graph takes ~10x longer.
    listNode = Node("NodeWithViewpointsList")
    listNode.viewpoints.value = rows
    fullNameCalls = []
    for element in listNode.viewpoints.value:
        element.fullNameChanged.connect(lambda: fullNameCalls.append(1))
    listNode.viewpoints.remove(0)
    assert len(fullNameCalls) >= 10000


EXPECTED_OUTPUT_ROWS = [{"a": 1, "b": "x"}, {"a": 2, "b": "dflt"}]


def test_outputSetFromWorkerThread():
    with registeredNodeTypes([NodeWithDataListOutput]):
        node = Node("NodeWithDataListOutput")
        thread = threading.Thread(target=lambda: setattr(node.rows, "value", [{"a": 1, "b": "x"}, {"a": 2}]))
        thread.start()
        thread.join()
        # The model is not touched by the worker: the rows are pending until the main thread reads the value
        assert len(node.rows._value) == 0
        assert node.rows.getPrimitiveValue() == EXPECTED_OUTPUT_ROWS
        # Reading from another non-main thread does not resolve either
        readThread = threading.Thread(target=lambda: node.rows.value)
        readThread.start()
        readThread.join()
        assert len(node.rows._value) == 0
        assert node.rows.getPrimitiveValue() == EXPECTED_OUTPUT_ROWS
        assert [dict(r) for r in node.rows.value] == EXPECTED_OUTPUT_ROWS
        assert len(node.rows) == 2


def test_outputSavedAndReloaded(graphSavedOnDisk):
    with registeredNodeTypes([NodeWithDataListOutput]):
        graph = graphSavedOnDisk
        node = graph.addNewNode("NodeWithDataListOutput")
        graph.save()
        node.process(inCurrentEnv=True)
        assert node.rows.getPrimitiveValue() == EXPECTED_OUTPUT_ROWS

        reloaded = loadGraph(graph.filepath).node(node.name)
        assert reloaded.rows.getPrimitiveValue() == EXPECTED_OUTPUT_ROWS
        assert [dict(r) for r in reloaded.rows.value] == EXPECTED_OUTPUT_ROWS


def test_outputUidDerivedFromNode():
    with registeredNodeTypes([NodeWithDataListOutput]):
        node = Node("NodeWithDataListOutput")
        assert node.rows.uid() == hashValue(("rows", node._uid))


def test_outputSetNoneIsPendingReset():
    with registeredNodeTypes([NodeWithDataListOutput]):
        node = Node("NodeWithDataListOutput")
        node.rows.value = [{"a": 1}]
        assert len(node.rows) == 1
        node.rows.value = None
        assert len(node.rows._value) == 1  # not resolved yet
        assert node.rows.getPrimitiveValue() == []
        assert len(node.rows) == 0


def test_outputSetEmitsValueChanged():
    with registeredNodeTypes([NodeWithDataListOutput]):
        node = Node("NodeWithDataListOutput")
        calls = []
        node.rows.valueChanged.connect(lambda: calls.append(1))
        node.rows.value = [{"a": 1}]
        assert len(calls) == 1
        node.rows.value = None
        assert len(calls) == 2


def test_outputGetPrimitiveValueDuringSwap():
    with registeredNodeTypes([NodeWithDataListOutput]):
        node = Node("NodeWithDataListOutput")
        node.rows.value = [{"a": 1}]
        node.rows.value  # resolve: the model holds the old rows
        node.rows.value = [{"a": 2}, {"a": 3}]

        inReset = threading.Event()
        release = threading.Event()
        model = node.rows._value
        realReset = model.reset

        def blockingReset(rows):
            inReset.set()
            release.wait(5)
            realReset(rows)

        model.reset = blockingReset
        result = []

        # Run the swap in a thread seen as the main thread by _resolveValue
        import meshroom.core.dataListAttribute as module
        swapThread = threading.Thread(target=node.rows._resolveValue)
        mainThreadFn = threading.main_thread
        module.threading.main_thread = lambda: swapThread
        try:
            swapThread.start()
            assert inReset.wait(5)
            reader = threading.Thread(target=lambda: result.append(node.rows.getPrimitiveValue()))
            reader.start()
            reader.join(0.2)
            assert reader.is_alive()  # blocked by the swap in progress, instead of reading the old rows
            release.set()
            reader.join(5)
            swapThread.join(5)
        finally:
            module.threading.main_thread = mainThreadFn
            release.set()
        assert result == [[{"a": 2, "b": "dflt"}, {"a": 3, "b": "dflt"}]]


# --- Core integration: node size, partial serialization, links, AnySet, value string ---

def test_nodeSizeFromDataList(nodes):
    listNode, dataNode = nodes
    setBoth(nodes, ROWS)
    assert dataNode.evaluateSize() == 5
    assert dataNode.evaluateSize() == listNode.evaluateSize()


def test_copyPasteRoundTrip(nodes):
    _, dataNode = nodes
    graph = dataNode.graph
    dataNode.viewpoints.value = copy.deepcopy(ROWS)
    # Same path as the copy/paste of the UI: partial serialization, then import in a graph
    pasted = Graph("")
    pasted._deserialize(graph.serializePartial([dataNode]))
    newNode = pasted.node(dataNode.name)
    assert newNode.viewpoints.getSerializedValue() == dataNode.viewpoints.getSerializedValue()
    assert newNode.viewpoints.uid() == dataNode.viewpoints.uid()
    # Duplication inside the graph
    duplicated = graph.duplicateNodes([dataNode])[dataNode]
    assert duplicated[0].viewpoints.getSerializedValue() == dataNode.viewpoints.getSerializedValue()
    assert duplicated[0].viewpoints.uid() == dataNode.viewpoints.uid()


def test_partialSerializationDropsLinkToExcludedNode(nodes):
    _, dataNode = nodes
    graph = dataNode.graph
    other = graph.addNewNode("NodeWithViewpointsData")
    graph.addEdge(other.viewpoints, dataNode.viewpoints)
    pasted = Graph("")
    pasted._deserialize(graph.serializePartial([dataNode]))
    newNode = pasted.node(dataNode.name)
    assert not newNode.viewpoints.isLink
    assert len(newNode.viewpoints) == 0


def test_wholeAttributeLink(nodes):
    _, dataNodeA = nodes
    graph = dataNodeA.graph
    dataNodeB = graph.addNewNode("NodeWithViewpointsData")
    dataNodeA.viewpoints.value = copy.deepcopy(ROWS)
    graph.addEdge(dataNodeA.viewpoints, dataNodeB.viewpoints)
    assert dataNodeB.viewpoints.uid() == dataNodeA.viewpoints.uid()
    with pytest.raises(RuntimeError):
        dataNodeB.viewpoints.remove(0)


def test_elementPathRefused(nodes):
    # Pinning test: getAnyAttribute already refuses an index into a non-ListAttribute
    _, dataNode = nodes
    dataNode.viewpoints.value = copy.deepcopy(ROWS)
    with pytest.raises(ValueError):
        dataNode.graph.attribute(f"{dataNode.name}.viewpoints[0].path")


def test_anySetRefusesDataList():
    dataListDesc = makeDesc()
    with registeredNodeTypes([GraphInput]):
        node = Graph().addNewNode("GraphInput")
        with pytest.raises(ValueError, match="viewpoints"):
            node.ins.insertAttribute(dataListDesc.asDict(), 0)
        with pytest.raises(ValueError, match="viewpoints"):
            node.ins.duplicateAttribute(DataListAttribute(node, dataListDesc, False))
        # Nested in a group child
        groupDesc = desc.GroupAttribute(name="grp", label="", description="", items=[makeDesc()])
        with pytest.raises(ValueError, match="viewpoints"):
            node.ins.insertAttribute(groupDesc.asDict(), 0)
        assert len(node.ins.value) == 0


def test_getValueStr(nodes):
    listNode, dataNode = nodes
    other = dataNode.graph.addNewNode("NodeWithViewpointsData")
    setBoth([dataNode, other], ROWS)
    assert dataNode.viewpoints.getValueStr() == other.viewpoints.getValueStr()
    assert "object at" not in dataNode.viewpoints.getValueStr()
    assert dataNode.viewpoints.getValueStr().startswith('"') and dataNode.viewpoints.getValueStr().endswith('"')
    assert not dataNode.viewpoints.getValueStr(withQuotes=False).startswith('"')


def test_descRejectsEmptyItems():
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[])


def test_anySetLoadSkipsDataListChildren(caplog):
    dataListData = makeDesc().asDict()
    groupData = desc.GroupAttribute(name="grp", label="", description="", items=[makeDesc()]).asDict()
    okData = {"name": "ok", "label": "", "description": "", "type": "IntParam", "value": 3, "range": [0, 10, 1]}
    with registeredNodeTypes([GraphInput]):
        node = Graph().addNewNode("GraphInput")
        with caplog.at_level("ERROR"):
            node.ins._setChildrenValues({"children": [dataListData, okData, groupData]})
        assert [child.name for child in node.ins.value] == ["ok"]
        assert "viewpoints" in caplog.text
        assert "grp" in caplog.text
