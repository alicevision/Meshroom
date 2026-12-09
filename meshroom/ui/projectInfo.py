""" Recent projects for the UI: the info of each project file shown on the homepage (source template, image count,
thumbnail, computation status), read in a thread without building the graph: the project file is read as JSON and
the status files of its nodes are read from the cache folder.
"""
import json
import logging
import os
from enum import Enum
from threading import Thread
from typing import Callable, Dict, Iterable, List, Optional

from PySide6.QtCore import QAbstractListModel, QModelIndex, QObject, QSortFilterProxyModel, Qt, Signal, Slot, Property

from meshroom.core import cacheFolderName, pluginManager
from meshroom.core.desc import MrNodeType
from meshroom.core.graphIO import GraphIO
from meshroom.env import EnvVar


class FileStatus(Enum):
    MISSING = 0
    EXISTS = 1
    ERROR = 2  # If the file exists but have errors like missing nodes, file content corruption...


class ProjectStatus:
    """ Computation status of a project, from the status of its computable nodes. """
    NOT_COMPUTED = "notComputed"
    PARTIAL = "partial"
    COMPUTED = "computed"
    SCHEDULED = "scheduled"
    RUNNING = "running"
    FAILED = "failed"


# Chunk statuses that set the status of a whole node, by priority: a node with a chunk still running is running
_NODE_STATUS_PRIORITY = ("ERROR", "RUNNING", "SUBMITTED", "STOPPED", "KILLED")


def isComputableNodeType(nodeType: str) -> bool:
    """ Return whether nodes of type `nodeType` are computed. Unknown types (missing plugin) are counted. """
    provider = pluginManager.getNodeDescProviders().get(nodeType)
    if provider is None:
        return True
    # Same rule as BaseNode._isComputableType
    return provider.nodeDescClass._mrNodeType not in (MrNodeType.INIT, MrNodeType.BACKDROP, MrNodeType.INLINE)


def cacheDirectory(filepath: str, header: dict) -> str:
    """ Return the cache folder of the project at `filepath`: the explicit one stored in its `header` if it exists,
    otherwise the default one next to the project file (same resolution as when the graph is loaded).
    """
    projectFolder = os.path.dirname(os.path.abspath(filepath))
    explicit = header.get(GraphIO.Keys.CacheDir)
    if isinstance(explicit, dict):
        absolute = explicit.get("absoluteCacheDir")
        relative = explicit.get("relativeCacheDir")
        if absolute and os.path.isdir(absolute):
            return absolute
        if relative and os.path.isdir(os.path.join(projectFolder, relative)):
            return os.path.join(projectFolder, relative)
    return os.path.join(projectFolder, cacheFolderName)


def _readStatus(path: str) -> Optional[dict]:
    """ Return the content of the status file at `path`, None if it cannot be read or is not a JSON object. """
    try:
        with open(path) as file:
            data = json.load(file)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def nodeStatus(nodeFolder: str) -> dict:
    """ Return the status of a node from the status files in its cache folder.

    Returns:
        dict: {"status": the Status name ("NONE" if never computed), "execMode": the ExecMode name,
               "chunks": number of chunks, "doneChunks": number of chunks computed successfully}
    """
    try:
        files = os.listdir(nodeFolder)
    except OSError:
        return {"status": "NONE", "execMode": "NONE", "chunks": 1, "doneChunks": 0}
    # Chunk status files are "<chunk>.status", or "status" for files computed before chunks were prefixed:
    # like NodeChunk._getFile, the prefixed files win when both exist
    statusFiles = [f for f in files if f.endswith(".status")] or [f for f in files if f == "status"]
    chunks = [s for s in (_readStatus(os.path.join(nodeFolder, f)) for f in statusFiles) if s]
    if not chunks:
        # No chunk yet (e.g. submitted to a farm): the node status file holds the status
        statusData = _readStatus(os.path.join(nodeFolder, "nodeStatus")) or {}
        status = statusData.get("status", "NONE")
        return {"status": status, "execMode": statusData.get("execMode", "NONE"),
                "chunks": 1, "doneChunks": int(status == "SUCCESS")}
    statuses = [c.get("status", "NONE") for c in chunks]
    doneChunks = statuses.count("SUCCESS")
    status = next((s for s in _NODE_STATUS_PRIORITY if s in statuses), None)
    if status is None:
        status = "SUCCESS" if doneChunks == len(statuses) else "NONE"
    execMode = next((c.get("execMode", "NONE") for c in chunks if c.get("status") == status), "NONE")
    return {"status": status, "execMode": execMode, "chunks": len(chunks), "doneChunks": doneChunks}


def projectStatus(filepath: str, header: dict, graph: dict, isComputable: Callable[[str], bool]) -> dict:
    """ Return the computation status of a project from the status files of its computable nodes.

    Args:
        filepath: the project file.
        header: the header of the project file.
        graph: the graph of the project file ({node name: node data dict}).
        isComputable: returns whether a node type is computed (False for backdrops, init nodes...).

    Returns:
        dict: {"status": a ProjectStatus, "onFarm": bool, "computedNodes": int, "totalNodes": int,
               "progress": computed chunks / total chunks (0 to 1), "failedNode": name of a failed node or ""}
    """
    cacheDir = cacheDirectory(filepath, header)
    nodes = {}
    for name, data in graph.items():
        nodeType, uid = data.get("nodeType"), data.get("uid")
        # Files older than version 2.0 store the uid as "uids": {"0": uid} (see Graph._normalizeGraphContent)
        uids = data.get("uids")
        if uid is None and isinstance(uids, dict):
            uid = uids.get("0")
        if not isinstance(nodeType, str) or not isinstance(uid, str) or not uid or not isComputable(nodeType):
            continue
        nodes[name] = nodeStatus(os.path.join(cacheDir, nodeType, uid))

    statuses = [n["status"] for n in nodes.values()]
    computedNodes = statuses.count("SUCCESS")
    chunks = sum(n["chunks"] for n in nodes.values())
    failedNode = next((name for name, n in nodes.items() if n["status"] == "ERROR"), "")
    if failedNode:
        status = ProjectStatus.FAILED
    elif "RUNNING" in statuses:
        status = ProjectStatus.RUNNING
    elif "SUBMITTED" in statuses:
        status = ProjectStatus.SCHEDULED
    elif nodes and computedNodes == len(nodes):
        status = ProjectStatus.COMPUTED
    elif computedNodes:
        status = ProjectStatus.PARTIAL
    else:
        status = ProjectStatus.NOT_COMPUTED
    return {
        "status": status,
        "onFarm": any(n["execMode"] == "EXTERN" and n["status"] in ("RUNNING", "SUBMITTED") for n in nodes.values()),
        "computedNodes": computedNodes,
        "totalNodes": len(nodes),
        "progress": sum(n["doneChunks"] for n in nodes.values()) / chunks if chunks else 0.0,
        "failedNode": failedNode,
    }


def graphIOAttributes(graph: dict, nodeType: str, anySetName: str) -> List[dict]:
    """ Return the attributes exposed by the first node of type `nodeType` (GraphInput or GraphOutput) in `graph`,
    as serialized in the children of its `anySetName` AnySet: [{"name", "label", "type", "value"}].
    The value of a connected attribute is its link (e.g. "{Meshing_1.output}").
    """
    for node in graph.values():
        if node.get("nodeType") != nodeType or not isinstance(node.get("inputs"), dict):
            continue
        anySet = node["inputs"].get(anySetName)
        children = anySet.get("children") if isinstance(anySet, dict) else None
        if not isinstance(children, list):
            return []
        return [{"name": c.get("name", ""), "label": c.get("label") or c.get("name", ""), "type": c.get("type", ""),
                 "value": c.get("value")} for c in children if isinstance(c, dict)]
    return []


def readProjectInfo(filepath: str, isComputable: Callable[[str], bool] = isComputableNodeType) -> Optional[Dict]:
    """ Return the summary of the project at `filepath` shown on the homepage, read as JSON without building its graph.

    Args:
        filepath: the project file.
        isComputable: returns whether a node type is computed (see `projectStatus`).

    Returns:
        dict: {"sourceTemplate": {"name", "plugin"} or None, "imageCount": int, "imageFolders": [{"path", "count"}]
               the folders of the images in order of appearance, "thumbnail": path of the first image or "",
               "modified": modification time in ms since epoch, "graphInputs" / "graphOutputs": the
               `graphIOAttributes` of the GraphInput / GraphOutput node} and the `projectStatus` keys;
               None if the file cannot be read.
    """
    try:
        modified = int(os.path.getmtime(filepath) * 1000)
        with open(filepath) as file:
            fileData = json.load(file)
    except (OSError, ValueError) as e:
        logging.info(f"Could not read the project file {filepath}: {e}")
        return None
    # The file may be valid JSON without being a project
    if not isinstance(fileData, dict):
        return None
    header = fileData.get(GraphIO.Keys.Header, {})
    graph = fileData.get(GraphIO.Keys.Graph, {})
    if not isinstance(header, dict) or not isinstance(graph, dict):
        return None

    info = {"sourceTemplate": None, "imageCount": 0, "thumbnail": "", "modified": modified}
    sourceTemplate = header.get(GraphIO.Keys.SourceTemplate)
    if isinstance(sourceTemplate, dict) and isinstance(sourceTemplate.get("name"), str) and sourceTemplate["name"]:
        info["sourceTemplate"] = sourceTemplate
    graph = {name: data for name, data in graph.items() if isinstance(data, dict)}
    # Number of images by folder, in order of appearance
    folders = {}
    # Images are listed in the "viewpoints" of the input nodes (CameraInit or alike)
    for node in graph.values():
        inputs = node.get("inputs")
        viewpoints = inputs.get("viewpoints") if isinstance(inputs, dict) else None
        if not isinstance(viewpoints, list):
            continue
        info["imageCount"] += len(viewpoints)
        for viewpoint in viewpoints:
            path = viewpoint.get("path") if isinstance(viewpoint, dict) else None
            if isinstance(path, str) and path:
                folder = os.path.dirname(path)
                folders[folder] = folders.get(folder, 0) + 1
                if not info["thumbnail"]:
                    info["thumbnail"] = path
    info["imageFolders"] = [{"path": path, "count": count} for path, count in folders.items()]
    info["graphInputs"] = graphIOAttributes(graph, "GraphInput", "ins")
    info["graphOutputs"] = graphIOAttributes(graph, "GraphOutput", "outs")
    info.update(projectStatus(filepath, header, graph, isComputable))
    return info


def isTemporaryProject(path: str) -> bool:
    """ Return whether the project at `path` is in the temporary folder (MESHROOM_TEMP_PATH): computed before being
    saved by the user (see UIGraph.saveAsTemp). """
    return os.path.dirname(os.path.abspath(path)) == os.path.abspath(EnvVar.get(EnvVar.MESHROOM_TEMP_PATH))


def readProjectFile(path: str) -> dict:
    """ Return {"status": the FileStatus value of the project file at `path`, "info": its `readProjectInfo`, empty
    if it cannot be read}. Slow on network storage: called from a thread. """
    if not os.path.isfile(path):
        return {"status": FileStatus.MISSING.value, "info": {}}
    info = readProjectInfo(path)
    if info is None:
        return {"status": FileStatus.ERROR.value, "info": {}}
    return {"status": FileStatus.EXISTS.value, "info": info}


class ProjectsModel(QAbstractListModel):
    """ The entries of the recent projects (see `RecentProjects._entry`) in the "project" role.

    A changed entry is updated in its row, so that the views keep their delegates (no reloaded thumbnails); the
    model is reset only when the paths change.
    """

    ProjectRole = Qt.UserRole + 1

    def __init__(self, parent=None):
        super().__init__(parent)
        self._projects = []

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._projects)

    def data(self, index, role=Qt.DisplayRole):
        if role == self.ProjectRole and index.isValid():
            return self._projects[index.row()]
        return None

    def roleNames(self):
        return {self.ProjectRole: b"project"}

    def project(self, row: int) -> dict:
        return self._projects[row]

    def setProjects(self, projects: List[dict]) -> None:
        if [p["path"] for p in projects] != [p["path"] for p in self._projects]:
            self.beginResetModel()
            self._projects = list(projects)
            self.endResetModel()
            return
        for row, project in enumerate(projects):
            if project != self._projects[row]:
                self._projects[row] = project
                self.dataChanged.emit(self.index(row), self.index(row), [self.ProjectRole])


class ProjectsFilterModel(QSortFilterProxyModel):
    """ The recent projects whose computation status is in `statuses` (all of them if empty), updated with them. """

    def __init__(self, sourceModel: ProjectsModel, parent=None):
        super().__init__(parent)
        self._statuses = []
        self.setSourceModel(sourceModel)

    def filterAcceptsRow(self, sourceRow, sourceParent):
        return not self._statuses or self.sourceModel().project(sourceRow)["info"].get("status") in self._statuses

    def _setStatuses(self, statuses):
        statuses = list(statuses)
        if statuses == self._statuses:
            return
        # beginFilterChange replaces invalidateFilter, deprecated since Qt 6.9 (PySide6 6.5 for Python 3.9)
        if hasattr(self, "beginFilterChange"):
            self.beginFilterChange()
            self._statuses = statuses
            self.endFilterChange()
        else:
            self._statuses = statuses
            self.invalidateFilter()
        self.statusesChanged.emit()

    statusesChanged = Signal()
    statuses = Property("QVariantList", lambda self: self._statuses, _setStatuses, notify=statusesChanged)


class RecentProjects(QObject):
    """ The recent project files with their info, exposed to QML.

    The list of paths is set from the main thread without reading the files: they are read in a thread, and each
    entry is updated when its file has been read.
    """

    def __init__(self, pipelineTemplates, parent=None):
        """
        Args:
            pipelineTemplates: the templateInfo.PipelineTemplates giving the label and color of the source template.
            parent: the parent QObject.
        """
        super().__init__(parent)
        self._pipelineTemplates = pipelineTemplates
        self._projects = []
        self._model = ProjectsModel(parent=self)
        self._filteredModel = ProjectsFilterModel(self._model, parent=self)
        # Id of the last read request of each project file: the result of an older one is dropped
        self._requests = {}
        self._lastRequest = 0
        # Automatic connection: queued to the main thread when emitted from the reading thread
        self._filesRead.connect(self._applyFiles)

    def _entry(self, path: str, file: Optional[dict] = None) -> dict:
        """
        Return the entry of the project file at `path`: {"path", "reading" (True until the file is read), "status"
        (FileStatus value), "thumbnail", "info" (see `readProjectInfo`), "pipeline" (the label of the template it was
        created from, empty if unknown), "pipelineColor" (the color of the template category), "temporary" (whether
        it is in the temporary folder, see `isTemporaryProject`)}.
        `file` is the result of `readProjectFile`, None if the file is not read yet: it is assumed to exist until then.
        The template is matched by its key only: templates of different plugins sharing a key are not told apart.
        """
        info = file["info"] if file else {}
        source = info.get("sourceTemplate") or {}
        template = self._pipelineTemplates.template(source.get("name", ""))
        return {
            "path": path,
            "reading": file is None,
            "status": file["status"] if file else FileStatus.EXISTS.value,
            "thumbnail": info.get("thumbnail", ""),
            "info": info,
            "pipeline": template["label"] if template else "",
            "pipelineColor": template["color"] if template else "",
            "temporary": isTemporaryProject(path),
        }

    def setPaths(self, paths: Iterable[str], readPaths: Optional[Iterable[str]] = None) -> None:
        """ Set the paths of the recent project files, keeping the entries of the known ones.

        Args:
            paths: the paths of the recent project files, most recent first.
            readPaths: the paths to read again in a thread; the new paths if None.
        """
        known = {p["path"]: p for p in self._projects}
        self._setProjects([known.get(path) or self._entry(path) for path in paths])
        readPaths = [path for path in paths if path not in known] if readPaths is None else list(readPaths)
        if readPaths:
            self._readAsync(readPaths)

    @Slot()
    def refresh(self) -> None:
        """ Read the recent project files again in a thread to update their computation status, thumbnail and info.

        A computed project is read again only if it was modified since its last read: computing does not modify the
        project file, so the other ones are always read again. Ignored while project files are being read.
        """
        if not self._requests:
            self._readAsync([p["path"] for p in self._projects], skipComputed=True)

    def _readAsync(self, paths: List[str], skipComputed: bool = False) -> int:
        """ Read the project files at `paths` in a thread, then update their entries with `_applyFiles`.

        Args:
            paths: the project files to read.
            skipComputed: whether to keep the info of the computed projects whose file was not modified since.

        Returns:
            int: the id of the read request.
        """
        self._lastRequest += 1
        request = self._lastRequest
        for path in paths:
            self._requests[path] = request
        computed = {p["path"]: {"status": p["status"], "info": p["info"]} for p in self._projects
                    if skipComputed and p["info"].get("status") == ProjectStatus.COMPUTED}

        def read():
            files = {}
            for path in paths:
                known = computed.get(path)
                try:
                    unchanged = known and int(os.path.getmtime(path) * 1000) == known["info"]["modified"]
                except OSError:
                    unchanged = False  # removed since its last read
                # An unexpected error must not prevent the other projects from being updated
                try:
                    files[path] = known if unchanged else readProjectFile(path)
                except Exception:
                    logging.exception(f"Could not read the project file {path}")
                    files[path] = {"status": FileStatus.ERROR.value, "info": {}}
            self._filesRead.emit(request, files)

        # Daemon: a read still running on network storage must not prevent Meshroom from closing
        Thread(target=read, daemon=True).start()
        return request

    def _applyFiles(self, request: int, files: dict) -> None:
        """ Update the entries of the project files read by `request`, except the ones read again since. """
        paths = {path for path, r in self._requests.items() if r == request and path in files}
        for path in paths:
            del self._requests[path]
        updated = False
        projects = []
        for project in self._projects:
            if project["path"] in paths:
                entry = self._entry(project["path"], files[project["path"]])
                updated = updated or entry != project
                project = entry
            projects.append(project)
        if updated:
            self._setProjects(projects)

    def _setProjects(self, projects: List[dict]) -> None:
        self._projects = projects
        self._model.setProjects(projects)
        self.projectsChanged.emit()

    projectsChanged = Signal()
    # Emitted from a thread with the id of a read request and the `readProjectFile` of its project files by path
    _filesRead = Signal(int, object)
    projects = Property("QVariantList", lambda self: self._projects, notify=projectsChanged)
    # The projects as a model filtered by status, for the views: its rows are updated in place
    filteredProjects = Property(QObject, lambda self: self._filteredModel, constant=True)
