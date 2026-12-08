"""Tests for the viewpoint accessor (meshroom.ui.viewpoints) and its read sites, on both viewpoints forms."""
import copy
import os
import subprocess
import sys

import pytest

from meshroom.core import fileUtils
from meshroom.core.graph import Graph
from meshroom.ui import viewpoints
from meshroom.ui.viewpointLookup import ViewpointLookup

from .dataListNodes import (VIEWPOINT_ITEMS, CAMERA_INIT_ROWS as ROWS, CameraInitData, CameraInitList,
                            NodeWithViewpointsData, NodeWithViewpointsList, fillCameraInit, registeredCameraInit)
from .utils import registeredNodeTypes


@pytest.fixture
def nodes():
    """ Yield a (listNode, dataNode) pair holding the same viewpoints as a ListAttribute and as a DataList. """
    with registeredNodeTypes([NodeWithViewpointsList, NodeWithViewpointsData]):
        graph = Graph()
        listNode = graph.addNewNode("NodeWithViewpointsList")
        dataNode = graph.addNewNode("NodeWithViewpointsData")
        listNode.viewpoints.value = copy.deepcopy(ROWS)
        dataNode.viewpoints.value = copy.deepcopy(ROWS)
        yield listNode, dataNode


def test_fieldOnBothForms(nodes):
    listNode, dataNode = nodes
    listVp = listNode.viewpoints.value.at(0)
    dataVp = dataNode.viewpoints.value.at(0)
    for item in VIEWPOINT_ITEMS:
        assert viewpoints.field(listVp, item.name) == viewpoints.field(dataVp, item.name) == ROWS[0][item.name]
    assert viewpoints.toDict(listVp) == viewpoints.toDict(dataVp) == ROWS[0]
    # toDict returns a copy: editing it does not change the stored element
    viewpoints.toDict(dataVp)["path"] = "changed"
    assert dataVp["path"] == ROWS[0]["path"]


def test_isDataList(nodes):
    listNode, dataNode = nodes
    assert viewpoints.isDataList(dataNode.viewpoints.value)
    assert not viewpoints.isDataList(listNode.viewpoints.value)
    assert not viewpoints.isDataList(None)


def test_getViewElementsBothForms(nodes):
    listNode, dataNode = nodes
    pattern = "<VIEW_ID>_<FILESTEM>_<INTRINSIC_ID>_<POSE_ID>"
    for i in range(len(ROWS)):
        resolved = fileUtils.resolvePath(dataNode.viewpoints.value.at(i), pattern)
        assert resolved == fileUtils.resolvePath(listNode.viewpoints.value.at(i), pattern)
        assert resolved == f"{10 + i}_frame_{i}_{1 + i % 2}_{10 + i}"


def test_integralFloatIdsRestored():
    """ A row passed through QML (JS object) holds its numbers as doubles: integral ones are read back as ints. """
    row = dict(ROWS[0], viewId=3000000000.0, poseId=4000000000.0, intrinsicId=3500000000.0)
    assert viewpoints.field(row, "viewId") == 3000000000
    assert isinstance(viewpoints.field(row, "viewId"), int)
    assert str(viewpoints.field(row, "poseId")) == "4000000000"
    assert viewpoints.field(dict(row, viewId=1.5), "viewId") == 1.5
    assert fileUtils.resolvePath(row, "<VIEW_ID>_<POSE_ID>_<INTRINSIC_ID>") == "3000000000_4000000000_3500000000"


def test_viewpointLookupDataList(nodes):
    _, dataNode = nodes
    lookup = ViewpointLookup()
    model = dataNode.viewpoints.value
    vp = lookup.get(model, "12")
    assert vp is model.at(2) and vp["viewId"] == 12
    dataNode.viewpoints.remove(2)
    assert lookup.get(model, "12") is None
    assert lookup.get(model, "13")["viewId"] == 13
    # A replaced row is found (the table is rebuilt on the model's revision)
    model.setRow(0, dict(model.at(0), viewId=42))
    assert lookup.get(model, "42") is model.at(0)
    assert lookup.get(model, "10") is None


def test_viewpointLookupListAttribute(nodes):
    listNode, _ = nodes
    lookup = ViewpointLookup()
    model = listNode.viewpoints.value
    assert lookup.get(model, "12") is model.at(2)
    listNode.viewpoints.remove(2)
    assert lookup.get(model, "12") is None


@pytest.mark.parametrize("nodeDesc", [CameraInitData, CameraInitList])
def test_removeSelectedImages(nodeDesc):
    pytest.importorskip("PySide6.QtGui", exc_type=ImportError)
    from meshroom.ui import commands

    with registeredCameraInit(nodeDesc):
        graph = Graph("test")
        node = graph.addNewNode("CameraInit")
        fillCameraInit(node)
    oldViewpoints = copy.deepcopy(node.viewpoints.getSerializedValue())
    oldIntrinsics = copy.deepcopy(node.intrinsics.getSerializedValue())
    undoStack = commands.UndoStack()

    # Remove every viewpoint using intrinsic 2 (viewIds 11 and 13): this intrinsic is orphaned
    images = [node.viewpoints.value.at(1), node.viewpoints.value.at(3)]
    assert undoStack.tryAndPush(commands.RemoveSelectedImagesCommand(graph, node, images)) is not False
    assert [viewpoints.field(vp, "viewId") for vp in node.viewpoints.value] == [10, 12, 14]
    assert node.intrinsics.getSerializedValue() == [{"intrinsicId": 1}]

    undoStack.undo()
    assert node.viewpoints.getSerializedValue() == oldViewpoints
    assert node.intrinsics.getSerializedValue() == oldIntrinsics

    undoStack.redo()
    assert len(node.viewpoints.value) == 3


def test_removeSelectedImagesOnDataList():
    """ The images to remove are passed as dicts equal to (not the same as) the DataList elements, as from QML. """
    pytest.importorskip("PySide6.QtGui", exc_type=ImportError)
    from meshroom.ui import commands

    with registeredCameraInit(CameraInitData):
        graph = Graph("test")
        node = graph.addNewNode("CameraInit")
        fillCameraInit(node)
    oldViewpoints = copy.deepcopy(node.viewpoints.getSerializedValue())
    oldIntrinsics = copy.deepcopy(node.intrinsics.getSerializedValue())
    undoStack = commands.UndoStack()

    images = [dict(node.viewpoints.value.at(1)), dict(node.viewpoints.value.at(3))]
    undoStack.tryAndPush(commands.RemoveSelectedImagesCommand(graph, node, images))
    assert [vp["viewId"] for vp in node.viewpoints.value] == [10, 12, 14]
    assert node.intrinsics.getSerializedValue() == [{"intrinsicId": 1}]

    undoStack.undo()
    assert node.viewpoints.getSerializedValue() == oldViewpoints
    assert node.intrinsics.getSerializedValue() == oldIntrinsics


@pytest.mark.parametrize("nodeDescName", ["CameraInitData", "CameraInitList"])
def test_sceneViewpoints(nodeDescName):
    """
    The Scene read sites, the selected viewpoint after its removal (and undo), removeImage, the reset of the
    viewpoints when rebuilding the intrinsics, and Scene.viewpointField called from QML.
    Run in a subprocess, as a Scene needs the PySide backend of meshroom.common (see tests/viewpointsSceneChecks.py).
    """
    pytest.importorskip("PySide6.QtQml", exc_type=ImportError)
    script = os.path.join(os.path.dirname(__file__), "viewpointsSceneChecks.py")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    result = subprocess.run([sys.executable, script, nodeDescName], capture_output=True, text=True, env=env, timeout=120)
    assert result.returncode == 0, result.stdout + result.stderr
