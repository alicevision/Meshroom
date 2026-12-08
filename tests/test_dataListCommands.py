"""Tests for the undo and redo of the DataList commands."""
import copy

import pytest

pytest.importorskip("PySide6.QtGui", exc_type=ImportError)

from meshroom.core.graph import Graph
from meshroom.ui import commands

from .dataListNodes import NodeWithViewpointsData
from .test_dataListAttribute import ROWS
from .utils import registeredNodeTypes


@pytest.fixture
def graph():
    with registeredNodeTypes([NodeWithViewpointsData]):
        yield Graph("test")


@pytest.fixture
def undoStack():
    return commands.UndoStack()


@pytest.fixture
def attribute(graph):
    node = graph.addNewNode("NodeWithViewpointsData")
    node.viewpoints.value = copy.deepcopy(ROWS)
    return node.viewpoints


def rows(attribute):
    """ The serialized rows (the item defaults are filled in by the attribute). """
    return attribute.getSerializedValue()


def test_removeUndoRedo(graph, undoStack, attribute):
    node = attribute.node
    original = copy.deepcopy(rows(attribute))
    uid = node._uid

    assert undoStack.tryAndPush(commands.DataListRemoveCommand(graph, attribute, 2)) is not False
    assert len(attribute) == 4
    assert rows(attribute) == original[:2] + original[3:]

    undoStack.undo()
    assert rows(attribute) == original
    assert node._uid == uid

    undoStack.redo()
    assert len(attribute) == 4


def test_removeSeveralUndo(graph, undoStack, attribute):
    original = copy.deepcopy(rows(attribute))
    undoStack.tryAndPush(commands.DataListRemoveCommand(graph, attribute, 1, 3))
    assert rows(attribute) == [original[0], original[4]]
    undoStack.undo()
    assert rows(attribute) == original


def test_removeOutOfRangeLeavesNoEntry(graph, undoStack, attribute):
    # tryAndPush catches the IndexError raised by redoImpl and does not push the command
    original = copy.deepcopy(rows(attribute))
    assert undoStack.tryAndPush(commands.DataListRemoveCommand(graph, attribute, 10)) is False
    assert undoStack.count() == 0
    assert rows(attribute) == original
