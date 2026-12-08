"""Node descriptions shared by the DataList tests (outside tests/nodes/test so they are not auto-registered)."""
import copy
from unittest.mock import patch

from meshroom.core import desc, pluginManager
from meshroom.core.plugins.base import NodeDescProvider

VIEWPOINT_ITEMS = [  # mirror of the plugin's Viewpoint schema
    desc.IntParam(name="viewId", label="ID", description="", value=-1, range=None),
    desc.IntParam(name="poseId", label="Pose ID", description="", value=-1, range=None),
    desc.File(name="path", label="Path", description="", value=""),
    desc.IntParam(name="intrinsicId", label="Intrinsic", description="", value=-1, range=None),
    desc.IntParam(name="rigId", label="Rig", description="", value=-1, range=None),
    desc.IntParam(name="subPoseId", label="Rig Sub-Pose", description="", value=-1, range=None),
    desc.StringParam(name="metadata", label="Image Metadata", description="", value="", invalidate=False),
]


class NodeWithViewpointsList(desc.Node):
    size = desc.DynamicNodeSize("viewpoints")
    inputs = [
        desc.ListAttribute(
            name="viewpoints",
            elementDesc=desc.GroupAttribute(name="viewpoint", label="Viewpoint", description="", items=VIEWPOINT_ITEMS),
            commandLineGroup="",
        )
    ]


class NodeWithViewpointsData(desc.Node):
    size = desc.DynamicNodeSize("viewpoints")
    inputs = [
        desc.DataList(name="viewpoints", items=VIEWPOINT_ITEMS)
    ]


class NodeWithDataListOutput(desc.Node):
    outputs = [
        desc.DataList(
            name="rows",
            items=[
                desc.IntParam(name="a", label="A", description="", value=7, range=None),
                desc.StringParam(name="b", label="B", description="", value="dflt"),
            ],
            value=None,
        )
    ]

    def processChunk(self, chunk):
        chunk.node.rows.value = [{"a": 1, "b": "x"}, {"a": 2}]


# CameraInit stand-ins (the real CameraInit lives in the AliceVision plugin): register one as "CameraInit"
# with registeredCameraInit
CAMERA_INIT_INTRINSICS = desc.ListAttribute(
    name="intrinsics",
    elementDesc=desc.GroupAttribute(name="intrinsic", label="Intrinsic", description="", items=[
        desc.IntParam(name="intrinsicId", label="ID", description="", value=-1, range=None),
    ]),
    commandLineGroup="",
)


class CameraInitData(desc.Node):
    inputs = [desc.DataList(name="viewpoints", items=VIEWPOINT_ITEMS), CAMERA_INIT_INTRINSICS]


class CameraInitList(desc.Node):
    inputs = [
        desc.ListAttribute(
            name="viewpoints",
            elementDesc=desc.GroupAttribute(name="viewpoint", label="Viewpoint", description="", items=VIEWPOINT_ITEMS),
            commandLineGroup="",
        ),
        CAMERA_INIT_INTRINSICS,
    ]


# Viewpoints of the CameraInit stand-ins: intrinsic 1 for even viewIds, 2 for odd ones
CAMERA_INIT_ROWS = [{"viewId": 10 + i, "poseId": 10 + i, "path": f"/img/frame_{i}.jpg", "intrinsicId": 1 + i % 2,
                     "rigId": -1, "subPoseId": -1, "metadata": "{}"}
                    for i in range(5)]


def registeredCameraInit(nodeDesc):
    """ Context manager registering 'nodeDesc' as the "CameraInit" node type. """
    return patch.dict(pluginManager._nodeDescProviders, {"CameraInit": NodeDescProvider(nodeDesc)})


def fillCameraInit(node):
    """ Set the viewpoints (CAMERA_INIT_ROWS) and their two intrinsics on a CameraInit stand-in. """
    node.viewpoints.value = copy.deepcopy(CAMERA_INIT_ROWS)
    node.intrinsics.value = [{"intrinsicId": 1}, {"intrinsicId": 2}]
