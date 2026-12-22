"""Tests for the undo and redo of RemoveSelectedImagesCommand."""

import pytest

pytest.importorskip("PySide6.QtGui", exc_type=ImportError)

from meshroom.core import desc
from meshroom.core.graph import Graph
from meshroom.ui import commands

from .utils import registerNodeDesc, unregisterNodeDesc


class NodeWithImages(desc.Node):
    """ Node with the viewpoints and intrinsics lists of a CameraInit node, reduced to their ids. """
    inputs = [
        desc.ListAttribute(
            name="viewpoints",
            label="Viewpoints",
            description="",
            elementDesc=desc.GroupAttribute(
                name="viewpoint",
                label="Viewpoint",
                description="",
                items=[
                    desc.IntParam(name="viewId", label="View ID", description="", value=-1, range=None),
                    desc.IntParam(name="intrinsicId", label="Intrinsic ID", description="", value=-1, range=None),
                ],
            ),
        ),
        desc.ListAttribute(
            name="intrinsics",
            label="Intrinsics",
            description="",
            elementDesc=desc.GroupAttribute(
                name="intrinsic",
                label="Intrinsic",
                description="",
                items=[
                    desc.IntParam(name="intrinsicId", label="Intrinsic ID", description="", value=-1, range=None),
                ],
            ),
        ),
    ]


@pytest.fixture
def node():
    registerNodeDesc(NodeWithImages)
    graph = Graph("test")
    node = graph.addNewNode(NodeWithImages.__name__)
    # Views 1, 2 use intrinsic 10; views 3, 4, 5 use intrinsics 20, 30, 20
    node.viewpoints.value = [{"viewId": 1, "intrinsicId": 10}, {"viewId": 2, "intrinsicId": 10},
                             {"viewId": 3, "intrinsicId": 20}, {"viewId": 4, "intrinsicId": 30},
                             {"viewId": 5, "intrinsicId": 20}]
    node.intrinsics.value = [{"intrinsicId": 10}, {"intrinsicId": 20}, {"intrinsicId": 30}]
    yield node
    unregisterNodeDesc(NodeWithImages)


def test_removeSelectedImages_undo_redo(node):
    viewpoints = node.viewpoints.getSerializedValue()
    intrinsics = node.intrinsics.getSerializedValue()
    undoStack = commands.UndoStack()

    # Remove views 1, 3 and 4: intrinsic 10 is still used by view 2, intrinsic 20 by view 5, intrinsic 30 is no longer used
    images = [node.viewpoints.at(0), node.viewpoints.at(2), node.viewpoints.at(3)]
    undoStack.tryAndPush(commands.RemoveSelectedImagesCommand(node.graph, node, images))
    assert [vp["viewId"] for vp in node.viewpoints.getSerializedValue()] == [2, 5]
    assert [intr["intrinsicId"] for intr in node.intrinsics.getSerializedValue()] == [10, 20]

    undoStack.undo()
    assert node.viewpoints.getSerializedValue() == viewpoints
    assert node.intrinsics.getSerializedValue() == intrinsics

    undoStack.redo()
    assert [vp["viewId"] for vp in node.viewpoints.getSerializedValue()] == [2, 5]
    assert [intr["intrinsicId"] for intr in node.intrinsics.getSerializedValue()] == [10, 20]
