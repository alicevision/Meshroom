import json
import os

import pytest

# projectInfo imports PySide6 (Qt model): skip when it is not available
projectInfo = pytest.importorskip("meshroom.ui.projectInfo", exc_type=ImportError)
from meshroom.core import cacheFolderName, desc  # noqa: E402

FileStatus = projectInfo.FileStatus
ProjectStatus = projectInfo.ProjectStatus


def isComputable(nodeType):
    return nodeType != "Backdrop"


def readProjectInfo(path):
    return projectInfo.readProjectInfo(path, isComputable)


def writeProject(folder, graph, header=None, name="project.mg"):
    path = os.path.join(folder, name)
    with open(path, "w") as file:
        json.dump({"header": header or {}, "graph": graph}, file)
    return path


def writeStatus(folder, nodeType, uid, fileName, status, execMode="LOCAL"):
    nodeFolder = os.path.join(folder, cacheFolderName, nodeType, uid)
    os.makedirs(nodeFolder, exist_ok=True)
    with open(os.path.join(nodeFolder, fileName), "w") as file:
        json.dump({"status": status, "execMode": execMode}, file)


GRAPH = {
    "CameraInit_1": {"nodeType": "CameraInit", "uid": "u1",
                     "inputs": {"viewpoints": [{"path": "/img/a.jpg"}, {"path": "/img/b.jpg"}]}},
    "FeatureExtraction_1": {"nodeType": "FeatureExtraction", "uid": "u2"},
    "Backdrop_1": {"nodeType": "Backdrop", "uid": "u3"},
}


def test_readProjectInfo(tmp_path):
    path = writeProject(tmp_path, GRAPH, {"sourceTemplate": {"name": "photogrammetry", "plugin": "AliceVision"}})
    info = readProjectInfo(path)
    assert info["sourceTemplate"] == {"name": "photogrammetry", "plugin": "AliceVision"}
    assert info["imageCount"] == 2
    assert info["thumbnail"] == "/img/a.jpg"
    assert info["modified"] > 0
    assert info["status"] == ProjectStatus.NOT_COMPUTED
    # The backdrop is not computed
    assert (info["computedNodes"], info["totalNodes"]) == (0, 2)
    assert info["imageNodes"] == [{"name": "CameraInit_1", "label": "CameraInit_1", "images": ["/img/a.jpg", "/img/b.jpg"]}]
    assert info["nodeCount"] == 3
    assert info["graphInputs"] == info["graphOutputs"] == []
    assert (info["cacheDir"], info["explicitCacheDir"]) == (os.path.join(str(tmp_path), cacheFolderName), "")


def test_projectInfoGraphIO(tmp_path):
    graph = dict(GRAPH)
    graph["GraphInput_1"] = {"nodeType": "GraphInput", "inputs": {"ins": {"expanded": True, "children": [
        {"name": "scale", "label": "Scale", "type": "FloatParam", "value": 2.0}, "invalid"]}}}
    graph["GraphOutput_1"] = {"nodeType": "GraphOutput", "inputs": {"outs": {"children": [
        {"name": "output", "type": "File", "value": "{FeatureExtraction_1.output}"}]}}}
    info = readProjectInfo(writeProject(tmp_path, graph))
    assert info["graphInputs"] == [{"name": "scale", "label": "Scale", "type": "FloatParam", "value": 2.0}]
    # The label defaults to the name
    assert info["graphOutputs"] == [{"name": "output", "label": "output", "type": "File",
                                     "value": "{FeatureExtraction_1.output}", "node": "FeatureExtraction_1",
                                     "path": "", "computed": False, "viewer": ""}]


class FakeDescs:
    """ Node descriptions of the output tests. """
    class Mesher(desc.Node):
        inputs = [desc.StringParam(name="format", label="Format", description="", value="obj")]
        outputs = [desc.File(name="mesh", label="Mesh", description="", value="{nodeCacheFolder}/mesh.{formatValue}"),
                   desc.File(name="image", label="Image", description="", value="{nodeCacheFolder}/a.exr",
                             semantic="image"),
                   desc.File(name="log", label="Log", description="", value="{nodeCacheFolder}/log.txt")]

    @classmethod
    def get(cls, nodeType):
        return {"Mesher": cls.Mesher}.get(nodeType)


def test_projectInfoImageNodes(tmp_path):
    graph = {
        "CameraInit_1": {"nodeType": "CameraInit", "internalInputs": {"label": "Shot"},
                         "inputs": {"viewpoints": [{"path": "/img/a.jpg"}]}},
        # Without images, as in a template
        "CameraInit_2": {"nodeType": "CameraInit"},
        # Only the CameraInit nodes hold the input images
        "Other_1": {"nodeType": "Other", "inputs": {"viewpoints": [{"path": "/img/b.jpg"}]}},
    }
    info = readProjectInfo(writeProject(tmp_path, graph))
    assert info["imageNodes"] == [{"name": "CameraInit_1", "label": "Shot", "images": ["/img/a.jpg"]},
                                  {"name": "CameraInit_2", "label": "CameraInit_2", "images": []}]
    assert info["imageCount"] == 1


def test_projectInfoOutputs(tmp_path):
    cacheDir = tmp_path / "cache"
    graph = {
        "Mesher_1": {"nodeType": "Mesher", "uid": "m1", "inputs": {"format": "abc"},
                     "outputs": {"mesh": "{nodeCacheFolder}/mesh.{formatValue}", "image": "{nodeCacheFolder}/a.exr",
                                 "log": "{nodeCacheFolder}/log.txt", "bad": "{unknown}"}},
        "GraphOutput_1": {"nodeType": "GraphOutput", "inputs": {"outs": {"children": [
            {"name": name, "type": "File", "value": "{Mesher_1." + name + "}"} for name in ("mesh", "image", "log", "bad")]}}},
    }
    header = {"cacheDir": {"absoluteCacheDir": str(cacheDir), "relativeCacheDir": "../cache"}}
    os.makedirs(cacheDir / "Mesher" / "m1")
    with open(cacheDir / "Mesher" / "m1" / "0.status", "w") as file:
        json.dump({"status": "SUCCESS"}, file)
    info = projectInfo.readProjectInfo(writeProject(tmp_path, graph, header), isComputable, FakeDescs.get)

    assert info["explicitCacheDir"] == str(cacheDir)
    outputs = {o["name"]: (o["path"], o["computed"], o["viewer"]) for o in info["graphOutputs"]}
    nodeFolder = f"{cacheDir}/Mesher/m1"
    assert outputs == {"mesh": (nodeFolder + "/mesh.abc", True, "3d"), "image": (nodeFolder + "/a.exr", True, "2d"),
                       "log": (nodeFolder + "/log.txt", True, ""), "bad": ("", True, "")}


def test_projectInfoStatuses(tmp_path):
    path = writeProject(tmp_path, GRAPH)
    writeStatus(tmp_path, "CameraInit", "u1", "0.status", "SUCCESS")
    info = readProjectInfo(path)
    assert info["status"] == ProjectStatus.PARTIAL
    assert info["computedNodes"] == 1

    # 1 chunk out of 2 done on the running node
    writeStatus(tmp_path, "FeatureExtraction", "u2", "0.status", "SUCCESS")
    writeStatus(tmp_path, "FeatureExtraction", "u2", "1.status", "RUNNING", "EXTERN")
    info = readProjectInfo(path)
    assert info["status"] == ProjectStatus.RUNNING
    assert info["onFarm"]
    assert info["progress"] == 2 / 3

    writeStatus(tmp_path, "FeatureExtraction", "u2", "1.status", "ERROR")
    info = readProjectInfo(path)
    assert info["status"] == ProjectStatus.FAILED
    assert info["failedNode"] == "FeatureExtraction_1"
    assert info["failedNodes"] == ["FeatureExtraction_1"]

    writeStatus(tmp_path, "FeatureExtraction", "u2", "1.status", "SUCCESS")
    info = readProjectInfo(path)
    assert info["status"] == ProjectStatus.COMPUTED
    assert info["progress"] == 1.0


def test_projectInfoLegacyUids(tmp_path):
    # Files older than version 2.0 store the uid as "uids": {"0": uid}
    path = writeProject(tmp_path, {"CameraInit_1": {"nodeType": "CameraInit", "uids": {"0": "u1"}}})
    writeStatus(tmp_path, "CameraInit", "u1", "status", "SUCCESS")
    info = readProjectInfo(path)
    assert info["status"] == ProjectStatus.COMPUTED
    assert (info["computedNodes"], info["totalNodes"]) == (1, 1)


def test_projectInfoSubmittedWithoutChunks(tmp_path):
    # A node submitted to a farm has a node status file but no chunk status file yet
    path = writeProject(tmp_path, GRAPH)
    writeStatus(tmp_path, "CameraInit", "u1", "nodeStatus", "SUBMITTED", "EXTERN")
    info = readProjectInfo(path)
    assert info["status"] == ProjectStatus.SCHEDULED
    assert info["onFarm"]


def test_projectInfoExplicitCacheDir(tmp_path):
    cacheDir = tmp_path / "otherCache"
    path = writeProject(tmp_path, GRAPH, {"cacheDir": {"absoluteCacheDir": str(cacheDir), "relativeCacheDir": "otherCache"}})
    for nodeType, uid in (("CameraInit", "u1"), ("FeatureExtraction", "u2")):
        os.makedirs(cacheDir / nodeType / uid)
        with open(cacheDir / nodeType / uid / "status", "w") as file:
            json.dump({"status": "SUCCESS"}, file)
    assert readProjectInfo(path)["status"] == ProjectStatus.COMPUTED


def test_projectInfoRunningChunkOutranksStoppedChunk(tmp_path):
    path = writeProject(tmp_path, GRAPH)
    writeStatus(tmp_path, "FeatureExtraction", "u2", "0.status", "STOPPED")
    writeStatus(tmp_path, "FeatureExtraction", "u2", "1.status", "RUNNING")
    assert readProjectInfo(path)["status"] == ProjectStatus.RUNNING


def test_projectInfoPrefixedStatusOutranksLegacyStatus(tmp_path):
    path = writeProject(tmp_path, GRAPH)
    writeStatus(tmp_path, "CameraInit", "u1", "0.status", "SUCCESS")
    writeStatus(tmp_path, "FeatureExtraction", "u2", "status", "ERROR")
    writeStatus(tmp_path, "FeatureExtraction", "u2", "0.status", "SUCCESS")
    assert readProjectInfo(path)["status"] == ProjectStatus.COMPUTED


def test_projectInfoUnexpectedStatusContent(tmp_path):
    # Nodes and status files of unexpected types are skipped
    graph = {
        "Broken_2": {"nodeType": 3, "uid": ["u"], "inputs": "x"},
        "Images_1": {"nodeType": "OtherInit", "uid": "u1"},
    }
    path = writeProject(tmp_path, graph)
    nodeFolder = tmp_path / cacheFolderName / "OtherInit" / "u1"
    os.makedirs(nodeFolder)
    (nodeFolder / "0.status").write_text("[]")
    info = readProjectInfo(path)
    assert (info["status"], info["totalNodes"]) == (ProjectStatus.NOT_COMPUTED, 1)


def test_readProjectFileStatuses(tmp_path):
    assert projectInfo.readProjectFile(str(tmp_path / "missing.mg")) == {"status": FileStatus.MISSING.value, "info": {}}
    # Not JSON, or JSON that is not a project
    for content in ("{", "[1, 2]", '{"graph": []}'):
        path = tmp_path / "invalid.mg"
        path.write_text(content)
        assert projectInfo.readProjectFile(str(path)) == {"status": FileStatus.ERROR.value, "info": {}}
    # Hand-edited nodes that are not objects are ignored
    path = writeProject(tmp_path, {"A": 3, "B": {"inputs": {"viewpoints": [3]}}})
    result = projectInfo.readProjectFile(path)
    assert result["status"] == FileStatus.EXISTS.value
    # A viewpoint without path is not an image
    assert (result["info"]["imageCount"], result["info"]["thumbnail"]) == (0, "")


def test_unknownNodeTypesAreComputable():
    # A node type of a missing plugin may be computed: it is counted
    assert projectInfo.isComputableNodeType("UnknownNodeTypeOfAMissingPlugin")


class DeferredThread:
    """ Replaces threading.Thread: the reads run when the test calls them, in the order it chooses. """
    started = []

    def __init__(self, target, daemon=False):
        self.target = target

    def start(self):
        DeferredThread.started.append(self.target)


class Templates:
    """ Stub of templateInfo.PipelineTemplates. """
    def template(self, key):
        return {"label": "Photogrammetry", "color": "#45BCF0"} if key == "photogrammetry" else None


@pytest.fixture
def recentProjects(monkeypatch):
    DeferredThread.started = []
    monkeypatch.setattr(projectInfo, "Thread", DeferredThread)
    return projectInfo.RecentProjects(Templates())


def test_recentProjectsReadInAThread(tmp_path, recentProjects):
    path = writeProject(tmp_path, GRAPH, {"sourceTemplate": {"name": "photogrammetry"}})
    missing = str(tmp_path / "missing.mg")
    recentProjects.setPaths([path, missing])
    # Not read yet: assumed to exist
    assert [(p["reading"], p["status"]) for p in recentProjects.projects] == [(True, 1), (True, 1)]

    DeferredThread.started.pop()()
    project, missingProject = recentProjects.projects
    assert not project["reading"] and project["status"] == FileStatus.EXISTS.value
    assert (project["pipeline"], project["pipelineColor"], project["thumbnail"]) == ("Photogrammetry", "#45BCF0", "/img/a.jpg")
    assert project["info"]["imageCount"] == 2
    assert missingProject["status"] == FileStatus.MISSING.value and missingProject["pipeline"] == ""


def test_recentProjectsDropStaleReads(tmp_path, recentProjects):
    path = writeProject(tmp_path, GRAPH)
    other = writeProject(tmp_path, {}, name="other.mg")
    recentProjects.setPaths([path, other])
    firstRead = DeferredThread.started.pop()
    # The project is added again (e.g. saved with more images) while the first read is still running
    writeProject(tmp_path, {"CameraInit_1": {"nodeType": "CameraInit", "inputs": {"viewpoints": [{"path": "/img/c.jpg"}]}}})
    recentProjects.setPaths([path, other], [path])
    DeferredThread.started.pop()()
    firstRead()
    project, otherProject = recentProjects.projects
    # The older read only updates the project that was not read again since
    assert project["info"]["imageCount"] == 1
    assert not otherProject["reading"]


def test_recentProjectsKeepTheKnownEntries(tmp_path, recentProjects):
    path = writeProject(tmp_path, GRAPH)
    recentProjects.setPaths([path])
    DeferredThread.started.pop()()
    changes = []
    recentProjects.projectsChanged.connect(lambda: changes.append(True))

    # Moving an entry keeps its info, and only the new paths are read
    newPath = writeProject(tmp_path, {}, name="new.mg")
    recentProjects.setPaths([newPath, path])
    assert recentProjects.projects[1]["info"]["imageCount"] == 2
    assert len(DeferredThread.started) == 1 and changes == [True]
    DeferredThread.started.pop()()
    assert changes == [True, True]

    # A read that changes nothing does not update the list
    recentProjects.setPaths([newPath, path], [path])
    DeferredThread.started.pop()()
    assert changes == [True, True, True]


def test_recentProjectsRefresh(tmp_path, recentProjects, monkeypatch):
    # Without the backdrop: the node types are not registered in the tests, so they are all computed
    graph = {name: data for name, data in GRAPH.items() if data["nodeType"] != "Backdrop"}
    computedPath = writeProject(tmp_path, graph, name="computed.mg")
    for nodeType, uid in (("CameraInit", "u1"), ("FeatureExtraction", "u2")):
        writeStatus(tmp_path, nodeType, uid, "0.status", "SUCCESS")
    otherPath = writeProject(tmp_path, {"Node_1": {"nodeType": "Other", "uid": "u9"}}, name="other.mg")
    recentProjects.setPaths([computedPath, otherPath])
    # Ignored while the files are being read
    recentProjects.refresh()
    assert len(DeferredThread.started) == 1
    DeferredThread.started.pop()()
    assert recentProjects.projects[0]["info"]["status"] == ProjectStatus.COMPUTED

    reads = []
    readProjectFile = projectInfo.readProjectFile
    monkeypatch.setattr(projectInfo, "readProjectFile", lambda path: reads.append(path) or readProjectFile(path))
    # A computed project is not read again until its file is modified, the other ones always are
    recentProjects.refresh()
    DeferredThread.started.pop()()
    assert reads == [otherPath]
    os.utime(computedPath, (0, 0))
    recentProjects.refresh()
    DeferredThread.started.pop()()
    assert reads == [otherPath, computedPath, otherPath]


def test_recentProjectsModel(tmp_path, recentProjects):
    # Without the backdrop: the node types are not registered in the tests, so they are all computable
    path = writeProject(tmp_path, {name: data for name, data in GRAPH.items() if data["nodeType"] != "Backdrop"})
    otherPath = writeProject(tmp_path, {}, name="other.mg")
    recentProjects.setPaths([path, otherPath])
    model = recentProjects.filteredProjects
    events = []
    model.modelReset.connect(lambda: events.append("reset"))
    model.dataChanged.connect(lambda first, last, roles: events.append(("changed", first.row())))
    model.rowsRemoved.connect(lambda parent, first, last: events.append(("removed", first)))

    def paths():
        return [model.data(model.index(row, 0), projectInfo.ProjectsModel.ProjectRole)["path"] for row in range(model.rowCount())]

    # A read updates the changed rows only: the views keep their delegates
    DeferredThread.started.pop()()
    assert events == [("changed", 0), ("changed", 1)]
    assert paths() == [path, otherPath]

    # Filtered by status, updated when the status changes
    model.statuses = [ProjectStatus.NOT_COMPUTED]
    assert paths() == [path, otherPath]
    events.clear()
    for nodeType, uid in (("CameraInit", "u1"), ("FeatureExtraction", "u2")):
        writeStatus(tmp_path, nodeType, uid, "0.status", "SUCCESS")
    recentProjects.refresh()
    DeferredThread.started.pop()()
    assert paths() == [otherPath]
    assert events == [("removed", 0)]

    # The model is reset when the paths change
    events.clear()
    recentProjects.setPaths([otherPath])
    assert events == ["reset"]


def test_isTemporaryProject(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHROOM_TEMP_PATH", str(tmp_path))
    assert projectInfo.isTemporaryProject(os.path.join(tmp_path, "project.mg"))
    assert not projectInfo.isTemporaryProject(os.path.join(tmp_path, "sub", "project.mg"))
