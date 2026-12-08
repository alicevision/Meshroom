"""Compatibility of DataList attributes: loading and upgrading files saved with a ListAttribute of groups,
and attribute types unknown to this version in the node descriptions of a file."""
import json
import os

import pytest

from meshroom.core import desc
from meshroom.core.attribute import attributeDescriptionFactory
from meshroom.core.dataListAttribute import DataListAttribute
from meshroom.core.graph import Graph, loadGraph
from meshroom.core.graphIO import GraphIO
from meshroom.core.node import CompatibilityNode, CompatibilityIssue, Node

from .dataListNodes import VIEWPOINT_ITEMS, NodeWithViewpointsList, NodeWithViewpointsData
from .utils import registeredNodeTypes, overrideNodeTypeVersion, registerNodeDesc, unregisterNodeDesc


ROWS = [{"viewId": 10 + i, "poseId": 10 + i, "path": f"/img/{i}.jpg", "intrinsicId": 1, "metadata": "{}"}
        for i in range(5)]

# Same node type name for the list form and the data form of the node
ViewpointsNodeList = type("ViewpointsNode", (desc.Node,), {
    "__module__": __name__,
    "inputs": [desc.ListAttribute(
        name="viewpoints",
        elementDesc=desc.GroupAttribute(name="viewpoint", label="Viewpoint", description="", items=VIEWPOINT_ITEMS),
        commandLineGroup="")],
})
ViewpointsNodeData = type("ViewpointsNode", (desc.Node,), {
    "__module__": __name__,
    "inputs": [desc.DataList(name="viewpoints", items=VIEWPOINT_ITEMS)],
})

SimpleNode = type("FutureTypeNode", (desc.Node,), {
    "__module__": __name__,
    "inputs": [
        desc.StringParam(name="futureParam", label="", description="", value=""),
        desc.GroupAttribute(name="futureGroup", label="", description="", items=[
            desc.IntParam(name="a", label="", description="", value=0, range=None),
            desc.IntParam(name="b", label="", description="", value=0, range=None),
        ]),
    ],
})


def saveListGraph(tmp_path):
    """ Save a graph holding a list-form ViewpointsNode set with ROWS, and return (file, name, uid, value). """
    registerNodeDesc(ViewpointsNodeList)
    try:
        graph = Graph("")
        node = graph.addNewNode("ViewpointsNode")
        node.viewpoints.value = ROWS
        graphFile = os.path.join(tmp_path, "viewpoints.mg")
        graph.save(graphFile)
        return graphFile, node.name, node._uid, node.viewpoints.getSerializedValue()
    finally:
        unregisterNodeDesc(ViewpointsNodeList)


def test_listFileLoadsWithDataListDesc(tmp_path):
    graphFile, nodeName, uid, value = saveListGraph(tmp_path)

    with registeredNodeTypes([ViewpointsNodeData]):
        graph = loadGraph(graphFile)
        node = graph.node(nodeName)
        assert not isinstance(node, CompatibilityNode)
        assert isinstance(node.viewpoints, DataListAttribute)
        assert node.viewpoints.getSerializedValue() == value
        assert node._uid == uid


def test_versionBumpUpgradesToDataList(tmp_path):
    graphFile, nodeName, uid, value = saveListGraph(tmp_path)

    with registeredNodeTypes([ViewpointsNodeData]):
        with overrideNodeTypeVersion(ViewpointsNodeData, "2.0"):
            graph = loadGraph(graphFile)
            node = graph.node(nodeName)
            assert isinstance(node, CompatibilityNode)
            assert node.issue == CompatibilityIssue.VersionConflict
            assert node.canUpgrade

            upgradedNode = graph.upgradeNode(nodeName)
            assert not isinstance(upgradedNode, CompatibilityNode)
            assert isinstance(upgradedNode.viewpoints, DataListAttribute)
            assert upgradedNode.viewpoints.getSerializedValue() == value
            assert upgradedNode._uid == uid


def test_upgradeValueAcceptsPositionalRows():
    """ Rows given as lists (values in item order) upgrade as in a ListAttribute of groups. """
    positionalRows = [[row.get(item.name, item.value) for item in VIEWPOINT_ITEMS] for row in ROWS]
    with registeredNodeTypes([NodeWithViewpointsList, NodeWithViewpointsData]):
        listNode = Node("NodeWithViewpointsList")
        dataNode = Node("NodeWithViewpointsData")
        listNode.viewpoints.upgradeValue(positionalRows)
        dataNode.viewpoints.upgradeValue([tuple(row) for row in positionalRows])
        assert dataNode.viewpoints.getSerializedValue() == listNode.viewpoints.getSerializedValue()
        assert dataNode.viewpoints.uid() == listNode.viewpoints.uid()

        # Same as in object mode: a row with a wrong number of values is refused with a ValueError,
        # which Node.upgradeAttributeValues ignores
        for node in (listNode, dataNode):
            with pytest.raises(ValueError):
                node.viewpoints.upgradeValue([positionalRows[0][:-1]])


def test_attributeDescriptionFactoryUnknownType():
    assert attributeDescriptionFactory({"name": "x", "type": "FutureType"}) is None
    assert attributeDescriptionFactory({"name": "x"}) is None
    # Not an attribute description
    assert attributeDescriptionFactory({"name": "x", "type": "Node"}) is None
    # An unknown nested type fails the parent: its value cannot be described
    assert attributeDescriptionFactory({"name": "g", "type": "GroupAttribute", "items": [
        {"name": "a", "type": "IntParam", "value": 0},
        {"name": "b", "type": "FutureType", "value": 0},
    ]}) is None
    assert attributeDescriptionFactory({"name": "l", "type": "ListAttribute",
                                        "elementDesc": {"name": "e", "type": "FutureType"}}) is None


def test_unknownAttributeTypeInHeader(tmp_path):
    registerNodeDesc(SimpleNode)
    try:
        graph = Graph("")
        node = graph.addNewNode("FutureTypeNode")
        node.futureParam.value = "someValue"
        node.futureGroup.value = {"a": 1, "b": 2}
        graphFile = os.path.join(tmp_path, "futureType.mg")
        graph.save(graphFile)
        nodeName = node.name
    finally:
        unregisterNodeDesc(SimpleNode)

    with open(graphFile) as f:
        graphData = json.load(f)
    # The node descriptions are stored per node type, then per version
    (nodeDesc,) = graphData[GraphIO.Keys.NodeDescriptions]["FutureTypeNode"].values()
    nodeDesc["inputs"]["futureParam"]["type"] = "FutureType"
    nodeDesc["inputs"]["futureGroup"]["items"]["b"]["type"] = "FutureType"
    with open(graphFile, "w") as f:
        json.dump(graphData, f)

    graph = loadGraph(graphFile)
    node = graph.node(nodeName)
    assert isinstance(node, CompatibilityNode)
    assert node.issue == CompatibilityIssue.DescOnlyNodeType
    # The descriptions are built from the values
    assert node.futureParam.value == "someValue"
    assert node.futureGroup.getSerializedValue() == {"a": 1, "b": 2}


def test_anySetSkipsChildWithUnknownNestedType():
    """ A serialized AnySet child whose nested description has an unknown type is skipped, the others are kept. """
    graph = Graph("")
    node = graph.addNewNode("DynamicNode")
    unknownGroup = {"name": "grp", "type": "GroupAttribute", "items": [{"name": "b", "type": "FutureType", "value": 0}]}
    node.ins._setChildrenValues([unknownGroup, {"name": "text", "type": "StringParam", "value": "x"}])
    assert [child.name for child in node.ins.value] == ["text"]
    # Restoring it explicitly (e.g. when editing the AnySet) fails without adding anything
    with pytest.raises(AttributeError):
        node.ins.insertAttribute(unknownGroup, 0)
    assert [child.name for child in node.ins.value] == ["text"]
