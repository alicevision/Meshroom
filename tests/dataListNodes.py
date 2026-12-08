"""Node descriptions shared by the DataList tests (outside tests/nodes/test so they are not auto-registered)."""
from meshroom.core import desc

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
