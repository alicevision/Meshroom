""" Recent projects for the UI: the info of each project file shown on the homepage (source template, image count,
thumbnail), read in a thread without building the graph.
"""
import json
import logging
import os
from enum import Enum
from threading import Thread
from typing import Dict, Iterable, List, Optional

from PySide6.QtCore import QObject, Signal, Property

from meshroom.core.graphIO import GraphIO


class FileStatus(Enum):
    MISSING = 0
    EXISTS = 1
    ERROR = 2  # If the file exists but have errors like missing nodes, file content corruption...


def readProjectInfo(filepath: str) -> Optional[Dict]:
    """ Return the summary of the project at `filepath` shown on the homepage, read as JSON without building its graph.

    Returns:
        dict: {"sourceTemplate": {"name", "plugin"} or None, "imageCount": int, "thumbnail": path of the first
               image or "", "modified": modification time in ms since epoch}; None if the file cannot be read.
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
    # Images are listed in the "viewpoints" of the input nodes (CameraInit or alike)
    for node in graph.values():
        inputs = node.get("inputs") if isinstance(node, dict) else None
        viewpoints = inputs.get("viewpoints") if isinstance(inputs, dict) else None
        if not isinstance(viewpoints, list):
            continue
        info["imageCount"] += len(viewpoints)
        firstPath = viewpoints[0].get("path") if viewpoints and isinstance(viewpoints[0], dict) else None
        if isinstance(firstPath, str) and not info["thumbnail"]:
            info["thumbnail"] = firstPath
    return info


def readProjectFile(path: str) -> dict:
    """ Return {"status": the FileStatus value of the project file at `path`, "info": its `readProjectInfo`, empty
    if it cannot be read}. Slow on network storage: called from a thread. """
    if not os.path.isfile(path):
        return {"status": FileStatus.MISSING.value, "info": {}}
    info = readProjectInfo(path)
    if info is None:
        return {"status": FileStatus.ERROR.value, "info": {}}
    return {"status": FileStatus.EXISTS.value, "info": info}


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
        # Id of the last read request of each project file: the result of an older one is dropped
        self._requests = {}
        self._lastRequest = 0
        # Automatic connection: queued to the main thread when emitted from the reading thread
        self._filesRead.connect(self._applyFiles)

    def _entry(self, path: str, file: Optional[dict] = None) -> dict:
        """
        Return the entry of the project file at `path`: {"path", "reading" (True until the file is read), "status"
        (FileStatus value), "thumbnail", "info" (see `readProjectInfo`), "pipeline" (the label of the template it was
        created from, empty if unknown), "pipelineColor" (the color of the template category)}.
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
        }

    def setPaths(self, paths: Iterable[str], readPaths: Optional[Iterable[str]] = None) -> None:
        """ Set the paths of the recent project files, keeping the entries of the known ones.

        Args:
            paths: the paths of the recent project files, most recent first.
            readPaths: the paths to read again in a thread; the new paths if None.
        """
        known = {p["path"]: p for p in self._projects}
        self._projects = [known.get(path) or self._entry(path) for path in paths]
        readPaths = [path for path in paths if path not in known] if readPaths is None else list(readPaths)
        self.projectsChanged.emit()
        if readPaths:
            self._readAsync(readPaths)

    def _readAsync(self, paths: List[str]) -> int:
        """ Read the project files at `paths` in a thread, then update their entries with `_applyFiles`.
        Return the id of the read request. """
        self._lastRequest += 1
        request = self._lastRequest
        for path in paths:
            self._requests[path] = request

        def read():
            files = {}
            for path in paths:
                # An unexpected error must not prevent the other projects from being updated
                try:
                    files[path] = readProjectFile(path)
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
                # Only the changed entries are updated: an update recreates all the project cards of the homepage
                updated = updated or entry != project
                project = entry
            projects.append(project)
        if updated:
            self._projects = projects
            self.projectsChanged.emit()

    projectsChanged = Signal()
    # Emitted from a thread with the id of a read request and the `readProjectFile` of its project files by path
    _filesRead = Signal(int, object)
    projects = Property("QVariantList", lambda self: self._projects, notify=projectsChanged)
