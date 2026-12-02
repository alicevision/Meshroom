import json
import os

import pytest

# projectInfo imports PySide6 (Qt model): skip when it is not available
projectInfo = pytest.importorskip("meshroom.ui.projectInfo", exc_type=ImportError)
FileStatus = projectInfo.FileStatus


def writeProject(folder, graph, header=None, name="project.mg"):
    path = os.path.join(folder, name)
    with open(path, "w") as file:
        json.dump({"header": header or {}, "graph": graph}, file)
    return path


GRAPH = {
    "CameraInit_1": {"nodeType": "CameraInit", "uid": "u1",
                     "inputs": {"viewpoints": [{"path": "/img/a.jpg"}, {"path": "/img/b.jpg"}]}},
    "FeatureExtraction_1": {"nodeType": "FeatureExtraction", "uid": "u2"},
}


def test_readProjectInfo(tmp_path):
    path = writeProject(tmp_path, GRAPH, {"sourceTemplate": {"name": "photogrammetry", "plugin": "AliceVision"}})
    info = projectInfo.readProjectInfo(path)
    assert info["sourceTemplate"] == {"name": "photogrammetry", "plugin": "AliceVision"}
    assert info["imageCount"] == 2
    assert info["thumbnail"] == "/img/a.jpg"
    assert info["modified"] > 0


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
    assert (result["info"]["imageCount"], result["info"]["thumbnail"]) == (1, "")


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
    writeProject(tmp_path, {"CameraInit_1": {"inputs": {"viewpoints": [{"path": "/img/c.jpg"}]}}})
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
