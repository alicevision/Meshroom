"""
Checks of the viewpoints read sites of the UI Scene (meshroom/ui/scene.py), run by tests/test_viewpoints.py
in a subprocess: a Scene needs the PySide backend of meshroom.common, while the test suite runs with the
standalone one (the backend is chosen once, before meshroom.core is imported).

Usage: python tests/viewpointsSceneChecks.py <CameraInitData|CameraInitList>
Exits with a non-zero code (AssertionError traceback) if a check fails.
"""
import os
import sys
import traceback
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from meshroom.common import Backend, init  # noqa: E402
init(Backend.PYSIDE)

from PySide6.QtGui import QGuiApplication  # noqa: E402
from PySide6.QtQml import QQmlComponent, QQmlEngine  # noqa: E402

from meshroom.ui import commands  # noqa: E402
from meshroom.ui.components.filepath import FilepathHelper  # noqa: E402
from meshroom.ui import viewpoints  # noqa: E402
from meshroom.ui.scene import Scene  # noqa: E402

from tests import dataListNodes  # noqa: E402
from tests.dataListNodes import CAMERA_INIT_ROWS, fillCameraInit, registeredCameraInit  # noqa: E402


def buildScene(nodeDesc):
    """ Build a Scene whose graph holds one CameraInit of type 'nodeDesc', filled with CAMERA_INIT_ROWS. """
    with registeredCameraInit(nodeDesc):
        # The task manager is not used by these checks
        scene = Scene(commands.UndoStack(), MagicMock())
        node = scene.graph.addNewNode("CameraInit")
        fillCameraInit(node)
    # Scene listens to the node count of a graph set with setGraph only: update the CameraInits explicitly
    scene.updateCameraInits()
    assert scene.cameraInit is node
    return scene, node


def viewIds(node):
    return [viewpoints.field(vp, "viewId") for vp in node.viewpoints.value]


def isElement(node, viewpoint):
    """ Return whether 'viewpoint' is (by identity) an element of the viewpoints of 'node'. """
    return any(viewpoint is vp for vp in node.viewpoints.value)


def checkReadSites(nodeDesc):
    scene, node = buildScene(nodeDesc)
    assert scene.allImagePaths() == [row["path"] for row in CAMERA_INIT_ROWS]
    assert scene.allViewIds() == [row["viewId"] for row in CAMERA_INIT_ROWS]
    assert scene.viewpointsFieldValues("viewId") == [row["viewId"] for row in CAMERA_INIT_ROWS]
    assert scene.viewpointsFieldValues("path") == [row["path"] for row in CAMERA_INIT_ROWS]
    vp = node.viewpoints.value.at(1)
    assert scene.viewpointField(vp, "path") == CAMERA_INIT_ROWS[1]["path"]
    assert scene.viewpointField(None, "path") is None
    assert scene.hasValidIntrinsic(vp)
    assert scene.getIntrinsic(vp) is node.intrinsics.value.at(1)
    assert not scene.hasMetadata(vp)

    scene.selectedViewId = "12"
    wrapper = scene.selectedViewpoint
    assert wrapper is not None and wrapper.viewpointData is node.viewpoints.value.at(2)
    if nodeDesc is dataListNodes.CameraInitList:
        assert wrapper.attribute is node.viewpoints.value.at(2)
    else:
        assert wrapper.attribute is None

    # The first viewpoint is selected when the CameraInit index is set
    scene.cameraInitIndex = 0
    assert scene.selectedViewId == "10"
    scene.clear()


def checkSelectedViewpointRemoved(nodeDesc):
    scene, node = buildScene(nodeDesc)
    scene.selectedViewId = "12"
    assert scene.viewpointField(scene.selectedViewpoint.viewpointData, "viewId") == 12

    scene.removeImages([node.viewpoints.value.at(2)])
    assert viewIds(node) == [10, 11, 13, 14]
    # The selected viewpoint was removed: the selection does not keep it
    selected = scene.selectedViewpoint
    assert selected is None or isElement(node, selected.viewpointData)

    # After an undo, the selection finds the restored viewpoint again
    scene.undoStack.undo()
    selected = scene.selectedViewpoint
    assert selected is not None and scene.viewpointField(selected.viewpointData, "viewId") == 12
    assert isElement(node, selected.viewpointData)
    scene.clear()


def checkRemoveImage(nodeDesc):
    scene, node = buildScene(nodeDesc)
    # viewId 13 shares intrinsic 2 with viewId 11: the intrinsic is kept
    scene.removeImage(node.viewpoints.value.at(3))
    assert viewIds(node) == [10, 11, 12, 14]
    assert node.intrinsics.getSerializedValue() == [{"intrinsicId": 1}, {"intrinsicId": 2}]
    # viewId 11 was the last one using intrinsic 2: it is removed
    scene.removeImage(node.viewpoints.value.at(1))
    assert viewIds(node) == [10, 12, 14]
    assert node.intrinsics.getSerializedValue() == [{"intrinsicId": 1}]
    scene.undoStack.undo()
    assert viewIds(node) == [10, 11, 12, 14]
    assert len(node.intrinsics.value) == 2
    scene.clear()


def checkRebuildIntrinsicsResetsViewpoints(nodeDesc):
    """ The CameraInit copy used to rebuild the intrinsics gets its intrinsicId/metadata reset. """
    scene, node = buildScene(nodeDesc)
    node.viewpoints.value = [dict(row, metadata='{"a": 1}') for row in CAMERA_INIT_ROWS]
    received = []

    def fakeBuildIntrinsics(self, cameraInit, additionalViews):
        received.append(([viewpoints.toDict(vp) for vp in cameraInit.viewpoints.value],
                         cameraInit.intrinsics.getSerializedValue()))
        return [], []

    with registeredCameraInit(nodeDesc), patch.object(nodeDesc, "buildIntrinsics", fakeBuildIntrinsics, create=True):
        scene.buildIntrinsics(node, (), rebuild=True)
    views, intrinsics = received[0]
    assert views == [dict(row, intrinsicId=-1, metadata="") for row in CAMERA_INIT_ROWS], views
    assert intrinsics == []
    # The node itself is unchanged
    assert node.viewpoints.getSerializedValue()[0]["metadata"] == '{"a": 1}'
    scene.clear()


def checkQmlViewpointField(nodeDesc):
    """ Scene.viewpointField called from QML with a GroupAttribute, a DataList element and a JS object. """
    scene, node = buildScene(nodeDesc)
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("_scene", scene)
    engine.rootContext().setContextProperty("_viewpoints", node.viewpoints.value)
    component = QQmlComponent(engine)
    component.setData(b"""
import QtQml
QtObject {
    property var fromModel: _scene.viewpointField(_viewpoints.at(1), "path")
    property var fromJs: _scene.viewpointField({"viewId": 3, "path": "/js.jpg"}, "path")
    property var fromNull: _scene.viewpointField(null, "path")
    property var reconstructed: _scene.isReconstructed(_viewpoints.at(1))
}
""", "")
    obj = component.create()
    assert obj is not None, component.errors()
    assert obj.property("fromModel") == CAMERA_INIT_ROWS[1]["path"]
    assert obj.property("fromJs") == "/js.jpg"
    assert obj.property("fromNull") is None
    assert obj.property("reconstructed") is False
    scene.clear()


def checkQmlLargeIds(nodeDesc):
    """ Ids >= 2^31 of a DataList row passed back from QML (where they are doubles) keep their integer form. """
    if nodeDesc is not dataListNodes.CameraInitData:
        # A GroupAttribute is passed to QML as a QObject: its values do not go through JS numbers
        return
    scene, node = buildScene(nodeDesc)
    bigId = 3000000000
    node.viewpoints.value = [dict(CAMERA_INIT_ROWS[0], viewId=bigId, poseId=bigId, intrinsicId=bigId)]
    scene._views = {str(bigId): {"poseId": bigId}}
    scene._poses = {bigId: {}}
    scene._solvedIntrinsics = {str(bigId): "solved"}
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("_scene", scene)
    engine.rootContext().setContextProperty("_viewpoints", node.viewpoints.value)
    filepath = FilepathHelper(engine)
    engine.rootContext().setContextProperty("_filepath", filepath)
    component = QQmlComponent(engine)
    component.setData(b"""
import QtQml
QtObject {
    // A copy made in JS, as done by the delegates of the gallery
    property var vp: JSON.parse(JSON.stringify(_viewpoints.at(0)))
    property var inViews: _scene.isInViews(vp)
    property var reconstructed: _scene.isReconstructed(vp)
    property var intrinsics: _scene.getSolvedIntrinsics(vp)
    property var resolved: _filepath.resolve("<VIEW_ID>_<POSE_ID>_<INTRINSIC_ID>", vp)
}
""", "")
    obj = component.create()
    assert obj is not None, component.errors()
    assert obj.property("inViews") is True
    assert obj.property("reconstructed") is True
    assert obj.property("intrinsics") == "solved"
    assert obj.property("resolved") == f"{bigId}_{bigId}_{bigId}", obj.property("resolved")
    scene.clear()


if __name__ == "__main__":
    app = QGuiApplication(sys.argv[:1])
    exitCode = 0
    try:
        nodeDesc = getattr(dataListNodes, sys.argv[1])
        for check in (checkReadSites, checkSelectedViewpointRemoved, checkRemoveImage,
                      checkRebuildIntrinsicsResetsViewpoints, checkQmlViewpointField, checkQmlLargeIds):
            check(nodeDesc)
    except BaseException:
        traceback.print_exc()
        exitCode = 1
    sys.stdout.flush()
    sys.stderr.flush()
    # Exit without the interpreter finalization: the exit code of an uncaught exception has been seen
    # replaced by 0 when Qt objects are destroyed at finalization
    os._exit(exitCode)
