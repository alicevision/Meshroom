#!/usr/bin/env python
from collections.abc import Iterable
import logging
import os
import re
import json
from enum import Enum
from threading import Thread, Event, Lock
from multiprocessing.pool import ThreadPool
from typing import Optional, Union
from collections.abc import Iterator
from collections import OrderedDict

from PySide6.QtCore import (
    Qt,
    Slot,
    QJsonValue,
    QObject,
    QUrl,
    Property,
    Signal,
    QPoint,
    QItemSelectionModel,
    QItemSelection,
)

from meshroom.core import sessionUid
from meshroom.common import deprecated
from meshroom.common.qt import QObjectListModel
from meshroom.core.attribute import Attribute, AnySet, ListAttribute, ShapeAttribute, attributeFactory
from meshroom.core.files import MESHROOM_PROJECT_EXTENSION, MESHROOM_TEMPLATE_EXTENSION, withExtension
from meshroom.core.graph import Graph, Edge, generateTempProjectFilepath
from meshroom.core.graphIO import GraphIO

from meshroom.core.taskManager import TaskManager
from meshroom.core.submitter import jobManager

from meshroom.core.node import NodeChunk, Node, Status, ExecMode, CompatibilityNode, BackdropNode, Position
from meshroom.core import submitters, MrNodeType
from meshroom.ui import commands
from meshroom.ui.templateInfo import updatedTemplateInfo
from meshroom.ui.utils import makeProperty


class PollerRefreshStatus(Enum):
    AUTO_ENABLED = 0  # The file watcher polls every single status file periodically
    DISABLED = 1  # The file watcher is disabled and never polls any file
    MINIMAL_ENABLED = 2  # The file watcher only polls status files for chunks that are either submitted or running externally


class WatchedFile:
    def __init__(self, obj):
        self.isChunk = isinstance(obj, NodeChunk)
        self.chunk: Optional[NodeChunk] = obj if self.isChunk else None
        self.node: Node = obj.node if self.isChunk else obj

    @property
    def monitoredObject(self):
        return self.chunk if self.isChunk else self.node

    @property
    def monitoredObjectName(self):
        if self.isChunk:
            return self.chunk.getChunkIndexName()
        return self.node.name

    @property
    def path(self):
        if self.isChunk:
            return self.chunk.getStatusFile()
        return self.node.nodeStatusFile

    @property
    def lastModTime(self):
        if self.isChunk:
            return self.chunk.statusFileLastModTime
        return self.node.nodeStatusFileLastModTime

    def shouldMonitorChanges(self):
        return self.monitoredObject.shouldMonitorChanges()

    def updateStatusFromCache(self):
        """
        Update status from cache and return the node if it should load output attributes,
        or None otherwise.
        """
        self.monitoredObject.updateStatusFromCache()
        if self.isChunk:
            if self.chunk._status.status == Status.SUCCESS:
                return True
        else:
            if self.node.getGlobalStatus() == Status.SUCCESS:
                return True
        return False


class FilesModTimePollerThread(QObject):
    """
    Thread responsible for non-blocking polling of last modification times of a list of files.
    Uses a Python ThreadPool internally to split tasks on multiple threads.
    """
    timesAvailable = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._thread = None
        self._mutex = Lock()
        self._threadPool = ThreadPool(4)
        self._stopFlag = Event()
        self._refreshInterval = 5  # refresh interval in seconds
        self._files = []
        if submitters:
            self._filePollerRefresh = PollerRefreshStatus.MINIMAL_ENABLED
        else:
            self._filePollerRefresh = PollerRefreshStatus.DISABLED

    def __del__(self):
        self._threadPool.terminate()
        self._threadPool.join()

    def start(self, files=None):
        """
        Start polling thread.

        Args:
            files: the list of files to monitor
        """
        if self._filePollerRefresh is PollerRefreshStatus.DISABLED:
            return
        if self._thread:
            # thread already running, return
            return
        self._stopFlag.clear()
        self._files = files or []
        self._thread = Thread(target=self.run)
        self._thread.start()

    def setFiles(self, files):
        """
        Set the list of files to monitor.

        Args:
            files: the list of files to monitor
        """
        logging.debug(f"FilesModTimePollerThread: Watch files {files}")
        with self._mutex:
            self._files = files

    def stop(self):
        """ Request polling thread to stop. """
        if not self._thread:
            return
        self._stopFlag.set()
        self._thread.join()
        self._thread = None

    @staticmethod
    def getFileLastModTime(f):
        """ Return 'mtime' of the file if it exists, -1 otherwise. """
        try:
            return os.path.getmtime(f)
        except OSError:
            return -1

    def run(self):
        """ Poll watched files for last modification time. """
        while not self._stopFlag.wait(self._refreshInterval):
            with self._mutex:
                files = list(self._files)
            times = self._threadPool.map(FilesModTimePollerThread.getFileLastModTime, files)
            with self._mutex:
                if files == self._files:
                    self.timesAvailable.emit(times)

    def onFilePollerRefreshChanged(self, value):
        """ Stop or start the file poller depending on the new refresh status. """
        self._filePollerRefresh = PollerRefreshStatus(value)
        if self._filePollerRefresh is PollerRefreshStatus.DISABLED:
            self.stop()
        else:
            self.start()
        self.filePollerRefreshReady.emit()

    filePollerRefresh = Property(int, lambda self: self._filePollerRefresh.value, constant=True)
    filePollerRefreshReady = Signal()  # The refresh status has been updated and is ready to be used


class NodeStatusMonitor(QObject):
    """
    NodeStatusMonitor regularly check status files for modification and trigger their update on change.

    When working locally, status changes are reflected through the emission of 'statusChanged' signals.
    But when a graph is being computed externally - either via a Submitter or on another machine,
    Status files are modified by another instance, potentially outside this machine file system scope.
    Same goes when status files are deleted/modified manually.
    Thus, for genericity, monitoring is based on regular polling and not file system watching.
    """
    def __init__(self, parent=None):
        super().__init__(parent)
        self.monitorableNodes = []
        self.monitoredItems: OrderedDict[str, WatchedFile] = {}  # Dict {filepath: WatchedFile}
        self._filesTimePoller = FilesModTimePollerThread(parent=self)
        self._filesTimePoller.timesAvailable.connect(self.compareFilesTimes, Qt.QueuedConnection)
        self._filesTimePoller.start()
        self.setMonitored([])
        self.filePollerRefreshChanged.connect(self._filesTimePoller.onFilePollerRefreshChanged)
        self._filesTimePoller.filePollerRefreshReady.connect(self.onFilePollerRefreshUpdated)

    def setWatchedFiles(self):
        self.monitoredItems = self.getMonitoredFiles()
        self._filesTimePoller.setFiles(list(self.monitoredItems.keys()))

    def setMonitored(self, nodes):
        self.monitorableNodes = nodes
        self.setWatchedFiles()

    def stop(self):
        """ Stop the status files monitoring. """
        self._filesTimePoller.stop()

    def getMonitoredFiles(self) -> OrderedDict:
        """ Get files to monitor. """
        monitoredItems = OrderedDict()
        for node in self.monitorableNodes:
            # Gather all potential files
            if node._chunksCreated:
                watchedFiles = [WatchedFile(c) for c in node.getAllChunks()]
            else:
                watchedFiles = [WatchedFile(node)]
                if node.hasPreprocessChunk:
                    watchedFiles.append(WatchedFile(node._preprocessChunk))
                if node.hasPostprocessChunk:
                    watchedFiles.append(WatchedFile(node._postprocessChunk))
            # Filter depending on PollerRefreshStatus
            for wf in watchedFiles:
                if self.filePollerRefresh == PollerRefreshStatus.AUTO_ENABLED.value:
                    monitoredItems[wf.path] = wf
                # Minimal mode will not watch nodes that have succeeded for example
                elif self.filePollerRefresh == PollerRefreshStatus.MINIMAL_ENABLED.value:
                    if wf.shouldMonitorChanges():
                        monitoredItems[wf.path] = wf
        return monitoredItems

    def compareFilesTimes(self, times):
        """
        Compare previous file modification times with results from last poll.
        Trigger chunk status update if file was modified since.

        Args:
            times: the last modification times for currently monitored files.
        """
        nodesToUpdate = set()
        needsRebuild = False
        for wf, fileModTime in zip(self.monitoredItems.values(), times):
            # File has not changed : nothing to do
            if fileModTime == wf.lastModTime:
                continue
            success = wf.updateStatusFromCache()
            if success:
                needsRebuild = True  # There are files to stop watching
                nodesToUpdate.add(wf.node)
            # Chunks have been created, rebuild the watch list
            if not wf.isChunk and wf.node._chunksCreated:
                needsRebuild = True

        for node in nodesToUpdate:
            node.loadOutputAttr()

        if needsRebuild:
            self.setWatchedFiles()

    def onFilePollerRefreshUpdated(self):
        """
        Upon an update of the file poller status, retrigger the generation of the list of status files for
        the chunks that are to be watched.
        In auto-refresh mode, this includes all the chunks' status files.
        In minimal auto-refresh mode, this includes only the chunks that are submitted or running.
        """
        if self.filePollerRefresh is not PollerRefreshStatus.DISABLED.value:
            self.setWatchedFiles()

    def onComputeStatusChanged(self):
        """
        When a chunk's status is updated, update the list of watched files with submitted and running chunks if the
        file poller status is minimal auto-refresh.
        """
        if self.filePollerRefresh is PollerRefreshStatus.MINIMAL_ENABLED.value:
            self.setWatchedFiles()

    filePollerRefreshChanged = Signal(int)
    filePollerRefresh = Property(int, lambda self: self._filesTimePoller.filePollerRefresh, notify=filePollerRefreshChanged)


class GraphLayout(QObject):
    """
    GraphLayout provides auto-layout features to a UIGraph.
    """

    class DepthMode(Enum):
        """ Defines available node depth mode to layout the graph automatically. """
        MinDepth = 0  # use node minimal depth
        MaxDepth = 1  # use node maximal depth

    # map between DepthMode and corresponding node depth attribute name
    _depthAttribute = {
        DepthMode.MinDepth: 'minDepth',
        DepthMode.MaxDepth: 'depth'
    }

    def __init__(self, graph):
        super().__init__(graph)
        self.graph = graph
        self._depthMode = GraphLayout.DepthMode.MaxDepth
        self._nodeWidth = 160  # implicit node width
        self._nodeHeight = 120   # implicit node height
        self._gridSpacing = 40  # column/line spacing between nodes

    @Slot(Node, Node, int, int)
    def autoLayout(self, fromNode=None, toNode=None, startX=0, startY=0):
        """
        Perform auto-layout from 'fromNode' to 'toNode', starting from (startX, startY) position.

        Args:
            fromNode (BaseNode): where to start the auto layout from
            toNode (BaseNode): up to where to perform the layout
            startX (int): start position x coordinate
            startY (int): start position y coordinate
        """
        if not self.graph.nodes:
            return
        fromIndex = self.graph.nodes.indexOf(fromNode) if fromNode else 0
        toIndex = self.graph.nodes.indexOf(toNode) if toNode else self.graph.nodes.count - 1

        def getDepth(n):
            return getattr(n, self._depthAttribute[self._depthMode])

        maxDepth = max([getDepth(n) for n in self.graph.nodes.values()])
        grid = [[] for _ in range(maxDepth + 1)]

        # Retrieve reference depth from start node
        zeroDepth = getDepth(self.graph.nodes.at(fromIndex)) if fromIndex > 0 else 0
        for i in range(fromIndex, toIndex + 1):
            n = self.graph.nodes.at(i)
            if n.isConversionNode:
                # Conversion nodes are not displayed: their edges go to the converted attributes
                continue
            grid[getDepth(n) - zeroDepth].append(n)

        with self.graph.groupedGraphModification("Graph Auto-Layout"):
            for x, line in enumerate(grid):
                for y, node in enumerate(line):
                    px = startX + x * (self._nodeWidth + self._gridSpacing)
                    py = startY + y * (self._nodeHeight + self._gridSpacing)
                    self.graph.moveNode(node, Position(px, py))

    @Slot()
    def reset(self):
        """ Perform auto-layout on the whole graph. """
        self.autoLayout()

    def positionBoundingBox(self, nodes=None):
        """
        Return bounding box for a set of nodes as (x, y, width, height).

        Args:
            nodes (list of Node): the list of nodes or the whole graph if None

        Returns:
            list of int: the resulting bounding box (x, y, width, height)
        """
        if nodes is None:
            nodes = self.graph.nodes.values()
        if not nodes:
            return [0, 0, 0, 0]
        first = nodes[0]
        bbox = [first.x, first.y, first.x, first.y]
        for n in nodes:
            bbox[0] = min(bbox[0], n.x)
            bbox[1] = min(bbox[1], n.y)
            bbox[2] = max(bbox[2], n.x)
            bbox[3] = max(bbox[3], n.y)

        bbox[2] -= bbox[0]
        bbox[3] -= bbox[1]
        return bbox

    def boundingBox(self, nodes=None):
        """
        Return bounding box for a set of nodes as (x, y, width, height).

        Args:
            nodes (list of Node): the list of nodes or the whole graph if None

        Returns:
            list of int: the resulting bounding box (x, y, width, height)
        """
        bbox = self.positionBoundingBox(nodes)
        bbox[2] += self._nodeWidth
        bbox[3] += self._nodeHeight
        return bbox

    def setDepthMode(self, mode):
        """ Set node depth mode to use. """
        if isinstance(mode, int):
            mode = GraphLayout.DepthMode(mode)
        if self._depthMode.value == mode.value:
            return
        self._depthMode = mode

    depthModeChanged = Signal()
    depthMode = Property(int, lambda self: self._depthMode.value, setDepthMode, notify=depthModeChanged)
    nodeHeightChanged = Signal()
    nodeHeight = makeProperty(int, "_nodeHeight", notify=nodeHeightChanged)
    nodeWidthChanged = Signal()
    nodeWidth = makeProperty(int, "_nodeWidth", notify=nodeWidthChanged)
    gridSpacingChanged = Signal()
    gridSpacing = makeProperty(int, "_gridSpacing", notify=gridSpacingChanged)


class UIGraph(QObject):
    """
    High level wrapper over core.Graph, with additional features dedicated to UI integration.

    UIGraph exposes undoable methods on its graph and computation in a separate thread.
    It also provides a monitoring of all its computation units (NodeChunks).
    """
    def __init__(self, undoStack: commands.UndoStack, taskManager: TaskManager, parent: QObject = None):
        super().__init__(parent)
        self._undoStack = undoStack
        self._taskManager = taskManager
        self._graph: Graph = Graph('', self)

        self._modificationCount = 0
        self._chunksMonitor: NodeStatusMonitor = NodeStatusMonitor(parent=self)
        self._computeThread: Thread = Thread()
        self._computingLocally = self._submitted = False
        self._sortedDFSChunks: QObjectListModel = QObjectListModel(parent=self)
        self._layout: GraphLayout = GraphLayout(self)
        self._selectedNode = None
        self._selectedChunk = None
        self._nodeSelection: QItemSelectionModel = QItemSelectionModel(self._graph.nodes, parent=self)
        self._hoveredNode = None
        # Last command that added an AnySet child, discarded if the creation of this child is canceled
        self._addAnySetAttributeCommand = None

        self.submitLabel = "{projectName}"
        self.computeStatusChanged.connect(self.updateLockedUndoStack)
        self.filePollerRefreshChanged.connect(self._chunksMonitor.filePollerRefreshChanged)

    def setGraph(self, g):
        """ Set the internal graph. """
        if self._graph:
            self.stopExecution()
            # Clear all the locally submitted nodes at once before the graph gets changed, as it will not receive further updates
            if self._computingLocally:
                self._graph.clearLocallySubmittedNodes()
            self.clear()
        oldGraph = self._graph
        self._graph = g
        if oldGraph:
            oldGraph.deleteLater()

        self._graph.updated.connect(self.onGraphUpdated)
        self._graph.statusUpdated.connect(self.updateChunkMonitor)
        self._taskManager.update(self._graph)

        # Update and connect chunks when the graph is set for the first time
        self.updateChunks()
        self._graph.evaluateInlineNodes()

        # Perform auto-layout if graph does not provide nodes positions
        if GraphIO.Features.NodesPositions not in self._graph.fileFeatures:
            self._layout.reset()
            # Clear undo-stack after layout
            self._undoStack.clear()
        else:
            bbox = self._layout.positionBoundingBox()
            if bbox[2] == 0 and bbox[3] == 0:
                self._layout.reset()
                # Clear undo-stack after layout
                self._undoStack.clear()

        self._nodeSelection.setModel(self._graph.nodes)
        self.graphChanged.emit()

    def onGraphUpdated(self):
        """ Callback to any kind of attribute modification. """
        # TODO: handle this with a better granularity
        self.updateChunks()
        # Inline nodes are not computed: evaluate the ones whose inputs have changed or can now be read
        self._graph.evaluateInlineNodes()

    def updateChunks(self):
        dfsNodes: list[Node] = self._graph.dfsOnFinish(None)[0]
        chunks = []
        for node in dfsNodes:
            if node._preprocessChunk:
                chunks.append(node._preprocessChunk)
            if node._chunksCreated:
                nodechunks = node.getChunks()
                chunks.extend(nodechunks)
            else:
                chunks.extend(node.chunkPlaceholder)
            if node._postprocessChunk:
                chunks.append(node._postprocessChunk)
        if self._sortedDFSChunks.objectList() == chunks:
            # Nothing has changed, return
            return
        for chunk in self._sortedDFSChunks:
            if chunk not in chunks:
                # Chunk have been already deleted
                continue
            chunk.statusChanged.disconnect(self.updateGraphComputingStatus)
            chunk.statusChanged.disconnect(self._chunksMonitor.onComputeStatusChanged)
        self._sortedDFSChunks.setObjectList(chunks)
        for chunk in self._sortedDFSChunks:
            chunk.statusChanged.connect(self.updateGraphComputingStatus)
            chunk.statusChanged.connect(self._chunksMonitor.onComputeStatusChanged)
        # provide ChunkMonitor with the update list of chunks
        self.updateChunkMonitor()
        # update graph computing status based on the new list of NodeChunks
        self.updateGraphComputingStatus()

    def updateChunkMonitor(self):
        """ Update the list of chunks for status files monitoring. """
        nodes = set()
        for node in self._graph.dfsOnFinish(None)[0]:
            if not node._chunksCreated:
                nodes.add(node)
        for chunk in self._sortedDFSChunks:
            nodes.add(chunk.node)
        self._chunksMonitor.setMonitored(list(nodes))

    def clear(self):
        if self._graph:
            self.clearNodeHover()
            self.clearNodeSelection()
            self._taskManager.clear()
            self._graph.clear()
        self._sortedDFSChunks.clear()
        self._undoStack.clear()

    def stopChildThreads(self):
        """ Stop all child threads. """
        self.stopExecution()
        self._chunksMonitor.stop()

    @Slot(str)
    def loadGraph(self, filepath):
        g = Graph("")
        if filepath:
            g.load(filepath)
            if not os.path.exists(g.cacheDir):
                os.mkdir(g.cacheDir)
        self.setGraph(g)

    @Slot(str)
    @Slot(str, bool)
    @deprecated.depreciateParam(
        "copyOutputs",
        "UIGraph.initFromTemplate 'copyOutputs' parameter is deprecated. Please use 'keepOutputNodes' instead."
    )
    def initFromTemplate(self, filepath: str, keepOutputNodes: bool = False, copyOutputs: Optional[bool] = None) -> None:
        if copyOutputs is not None:
            keepOutputNodes = copyOutputs

        graph = Graph("")
        if filepath:
            graph.initFromTemplate(filepath, keepOutputNodes=keepOutputNodes)
        self.setGraph(graph)

    @Slot(QUrl, result="QVariantList")
    @Slot(QUrl, QPoint, result="QVariantList")
    def importProject(self, filepath, position=None):
        if isinstance(filepath, (QUrl)):
            # depending how the QUrl has been initialized,
            # toLocalFile() may return the local path or an empty string
            localFile = filepath.toLocalFile()
            if not localFile:
                localFile = filepath.toString()
        else:
            localFile = filepath
        if isinstance(position, QPoint):
                position = Position(position.x(), position.y())
        yOffset = self.layout.gridSpacing + self.layout.nodeHeight
        return self.push(commands.ImportProjectCommand(self._graph, localFile, position=position, yOffset=yOffset))

    @Slot(QUrl)
    def saveAs(self, url):
        self._saveAs(url, extension=MESHROOM_PROJECT_EXTENSION)
        self._undoStack.setClean()

    @Slot(QUrl)
    @Slot(QUrl, "QVariantMap")
    def saveAsTemplate(self, url, info=None):
        """ Save the graph as a template at `url`.

        Args:
            url: the template file; the template extension is added if missing.
            info: (optional) the edited template metadata ("label", "category", "icon", "description"),
                  empty fields are removed. If None, the current metadata is saved unchanged.
        """
        infoError = ""
        if info is not None:
            try:
                self._graph.setTemplateInfo(updatedTemplateInfo(self._graph.templateInfo, info))
            except ValueError as e:
                # The invalid metadata is saved unchanged, for the user to fix it in the file
                infoError = str(e)
        hadTemplateFile = bool(self._graph.templateFilepath)
        savedFile = self._saveAs(url, setupProjectFile=False, template=True, extension=MESHROOM_TEMPLATE_EXTENSION)
        # An open template now refers to the file just written, so that the next save suggests it.
        # A project saved as a template stays a project (no template badge) with its unsaved changes.
        if hadTemplateFile:
            self._graph.setTemplateFilepath(savedFile)
            self._undoStack.setClean()
        if infoError:
            self.parent().showMessage(f"Template saved without the edited info: {infoError}", "error")
        else:
            self.parent().showMessage(f"Template saved: {savedFile}")

    @Slot(result="QVariantMap")
    def templateInfo(self) -> dict:
        """ Return the template metadata of the graph, from the template it was loaded from or last saved as.

        Invalid metadata is reported in the status bar and gives an empty metadata.
        """
        try:
            return self._graph.templateInfo
        except ValueError as e:
            self.parent().showMessage(str(e), "error")
            return {}

    def _saveAs(self, url, setupProjectFile=True, template=False, extension=MESHROOM_PROJECT_EXTENSION) -> str:
        """ Helper function for 'save as' features. Return the path of the saved file. """
        if isinstance(url, (str)):
            localFile = url
        else:
            localFile = url.toLocalFile()
        localFile = withExtension(localFile, extension)
        self._graph.save(localFile, setupProjectFile=setupProjectFile, template=template)
        # saving file on disk impacts cache folder location
        # => force re-evaluation of monitored status files paths
        self.updateChunkMonitor()
        return localFile

    @Slot()
    def saveAsTemp(self):
        projectPath = generateTempProjectFilepath()
        self._saveAs(projectPath)
        self._undoStack.setClean()

    @Slot()
    def save(self):
        self._graph.save()
        self._undoStack.setClean()

    @Slot()
    def saveAsNewVersion(self):
        self._graph.saveAsNewVersion()
        self._undoStack.setClean()

    @Slot()
    def updateLockedUndoStack(self):
        if self.isComputingLocally():
            self._undoStack.lockAtThisIndex()
        else:
            self._undoStack.unlock()

    @Slot()
    @Slot(Node)
    @Slot(list)
    def execute(self, nodes: Optional[Union[list[Node], Node]] = None):
        nodes = [nodes] if not isinstance(nodes, Iterable) and nodes else nodes
        self.save()  # always save the graph before computing
        self._taskManager.compute(self._graph, nodes)
        self.updateLockedUndoStack()  # explicitly call the update while it is already computing

    @Slot()
    def stopExecution(self):
        self.updateChunks()
        if not self.isComputingLocally():
            return
        self._taskManager.requestBlockRestart()
        self._graph.stopExecution()
        self._taskManager.join()

    @Slot(Node)
    def stopNodeComputation(self, node):
        """ Stop the computation of the node and update all the nodes depending on it. """
        self.updateChunks()
        if not self.isComputingLocally():
            return

        # Stop the node and wait Task Manager
        node.stopComputation()
        self._taskManager.join()

    @Slot(Node)
    def cancelNodeComputation(self, node):
        """ Cancel the computation of the node and all the nodes depending on it. """
        self.updateChunks()
        if node.getGlobalStatus() == Status.SUBMITTED:
            # Status from SUBMITTED to NONE
            # Make sure to remove the nodes from the Task Manager list
            node.clearSubmittedChunks()
            self._taskManager.removeNode(node, displayList=True, processList=True)

            for n in node.getOutputNodes(recursive=True, dependenciesOnly=True):
                n.clearSubmittedChunks()
                self._taskManager.removeNode(n, displayList=True, processList=True)

    def isChunkComputingLocally(self, chunk):
        # Update graph computing status
        computingLocally = chunk._status.execMode == ExecMode.LOCAL and \
                           (sessionUid in (chunk.node._nodeStatus.submitterSessionUid, chunk._status.computeSessionUid)) and \
                           (chunk._status.status in (Status.RUNNING, Status.SUBMITTED))
        return computingLocally

    def isChunkComputingExternally(self, chunk):
        # Note: We do not check computeSessionUid for the submitted status,
        #       as the source instance of the submit has no importance.
        return (chunk._status.execMode == ExecMode.EXTERN) and \
                chunk._status.status in (Status.RUNNING, Status.SUBMITTED)

    @Slot(NodeChunk)
    def stopTask(self, chunk: NodeChunk):
        """ Stop the selected task. """
        chunk.updateStatusFromCache()
        if not chunk.isAlreadySubmitted():
            return
        node = chunk.node
        job = jobManager.getNodeJob(node)
        if job:
            chunkIteration = chunk.range.iteration
            try:
                job.stopChunkTask(node, chunkIteration)
            except Exception as e:
                self.parent().showMessage(f"Failed to stop chunk {chunkIteration} of {node.label}", "error")
                logging.warning(f"Error on stopTask:\n{e}")
            else:
                chunk.updateStatusFromCache()
                chunk.upgradeStatusTo(Status.STOPPED)
                # TODO: Stop depending nodes?
                self.parent().showMessage(f"Stopped chunk {chunkIteration} of {node.label}")
        else:
            chunk.stopProcess()
            self._taskManager._cancelledChunks.append(chunk)
            for chunk in node._chunks:
                if chunk._status.status == Status.SUBMITTED:
                    chunk.stopProcess()
                    self._taskManager._cancelledChunks.append(chunk)
            for n in node.getOutputNodes(recursive=True, dependenciesOnly=True):
                n.clearSubmittedChunks()
                self._taskManager.removeNode(n, displayList=True, processList=True)

    @Slot(Node)
    def stopNode(self, node: Node):
        """ Stop the selected task. """
        job = jobManager.getNodeJob(node)
        if job:
            try:
                job.stopChunkTask(node, -1)
            except Exception as e:
                self.parent().showMessage(f"Failed to stop node {node.label}", "error")
                logging.warning(f"Error on stopTask:\n{e}")
            else:
                node.updateNodeStatusFromCache()
                node.upgradeStatusTo(Status.STOPPED)
                # TODO : Stop depending nodes ?
                self.parent().showMessage(f"Stopped node {node.label}")
        else:
            self.cancelNodeComputation(node)
            node.stopComputation()

    @Slot(NodeChunk)
    def restartTask(self, chunk: NodeChunk):
        """ Relaunch a stopped task. """
        node = chunk.node
        job = jobManager.getNodeJob(node)
        if job:
            chunkIteration = chunk.range.iteration
            try:
                chunk.updateStatusFromCache()
                chunk.upgradeStatusTo(Status.SUBMITTED)
                job.restartChunkTask(node, chunkIteration)
            except Exception as e:
                chunk.updateStatusFromCache()
                chunk.upgradeStatusTo(Status.ERROR)
                self.parent().showMessage(f"Failed to relaunch chunk {chunkIteration} of {node.label}", "error")
                logging.warning(f"Error on restartTask:\n{e}")
            else:
                self.parent().showMessage(f"Relaunched chunk {chunkIteration} of {node.label}")
        else:
            # For this we would need to use a pool (with either chunks or nodes)
            # instead of the list of nodes that are processed serially
            self.parent().showMessage(f"Chunks cannot be launched individually locally", "warning")
            if self.canComputeNode(node):
                self.execute([node])

    @Slot(NodeChunk)
    def skipTask(self, chunk: NodeChunk):
        """
        Skip the task: the job will continue as if the task succeeded.
        In local mode, the chunk status will be set to success.
        """
        chunk.updateStatusFromCache()
        node = chunk.node
        chunkIteration = chunk.range.iteration
        job = jobManager.getNodeJob(node)
        if job:
            try:
                job.skipChunkTask(node, chunkIteration)
            except Exception as e:
                self.parent().showMessage(f"Failed to skip chunk {chunkIteration} of {node.label}", "error")
                logging.warning(f"Error on skipTask:\n{e}")
            else:
                chunk.upgradeStatusTo(Status.SUCCESS)
                self.parent().showMessage(f"Skipped chunk {chunkIteration} of {node.label}")
        else:
            chunk.stopProcess()
            chunk.upgradeStatusTo(Status.SUCCESS)
            self._taskManager._cancelledChunks.append(chunk)
            self.parent().showMessage(f"Skipped chunk {chunkIteration} of {node.label}")

    @Slot(Node)
    def pauseJob(self, node: Node):
        """
        Pause the running job : cancel all scheduled tasks.
        Current task is not stopped but future tasks will not be launched.
        """
        job = jobManager.getNodeJob(node)
        if job:
            try:
                job.pauseJob()
            except Exception as e:
                logging.warning(f"Error on pauseJob:\n{e}")
                self.parent().showMessage(f"Failed to pause the job for node {node}", "error")
            else:
                self.parent().showMessage(f"Paused node {node.label} on farm")
        elif not node.isExtern():
            self.parent().showMessage(f"PauseJob is only available in external computation mode!", "warning")
        else:
            self.parent().showMessage(f"Cannot retrieve the job", "error")

    @Slot(Node)
    def resumeJob(self, node: Node):
        """ Resume the paused job. """
        job = jobManager.getNodeJob(node)
        if job:
            # Node is submitted to farm
            try:
                job.resumeJob()
            except Exception as e:
                self.parent().showMessage(f"Failed to resume node {node.label} on farm")
                logging.warning(f"Error on resumeJob:\n{e}")
            else:
                self.parent().showMessage(f"Resumed the job for node {node}")
        else:
            # In this case user can just relaunch the node computation
            # Could be implemented if we had a paused state on the task manager
            # Where unprocessed nodes are retained
            pass

    @Slot(Node)
    def interruptJob(self, node: Node):
        """ Interrupt the job that processes the node. """
        job = jobManager.getNodeJob(node)
        if job:
            try:
                job.interruptJob()
            except Exception as e:
                self.parent().showMessage(f"Failed to interrupt node {node.label} on farm", "error")
                logging.warning(f"Error on interruptJob:\n{e}")
            else:
                for chunk in self._sortedDFSChunks:
                    if jobManager.getNodeJob(chunk.node) == job:
                        if chunk._status.status in (Status.SUBMITTED, Status.RUNNING):
                            chunk.updateStatusFromCache()
                            chunk.upgradeStatusTo(Status.STOPPED)
                for _node in self._graph.dfsOnFinish(None)[0]:
                    if jobManager.getNodeJob(_node) == job and not _node._chunksCreated and \
                        _node.getGlobalStatus() in (Status.SUBMITTED, Status.RUNNING):
                        _node.upgradeStatusTo(Status.STOPPED)
                self.parent().showMessage(f"Interrupted the job for node {node}")
        elif not node.isExtern():
            for chunk in self._sortedDFSChunks:
                if not chunk.isExtern() and chunk._status.status in (Status.SUBMITTED, Status.RUNNING):
                    chunk.updateStatusFromCache()
                    chunk.upgradeStatusTo(Status.STOPPED)
            for node in self._graph.dfsOnFinish(None)[0]:
                if not node.isExtern() and not node._chunksCreated and \
                    node.getGlobalStatus() in (Status.SUBMITTED, Status.RUNNING):
                    node.upgradeStatusTo(Status.STOPPED)
            self.stopExecution()
            self.parent().showMessage(f"Stopped the local job process")
        else:
            self.parent().showMessage(f"Could not retrieve job for node {node}", "error")

    @Slot(Node)
    def restartJobErrorTasks(self, node: Node):
        """ Restart all tasks in the job that have failed. """
        job = jobManager.getNodeJob(node)
        if job:
            try:
                # Fist update status of each chunk to submitted
                for chunk in self._sortedDFSChunks:
                    if chunk._status.status not in (Status.ERROR, Status.STOPPED, Status.KILLED):
                        continue
                    if jobManager.getNodeJob(chunk.node) == job:
                        chunk.upgradeStatusTo(Status.SUBMITTED)
                for node in self._graph.dfsOnFinish(None)[0]:
                    if not node._chunksCreated and node.getGlobalStatus() in (Status.ERROR, Status.STOPPED, Status.KILLED):
                        node.upgradeStatusTo(Status.SUBMITTED)
                job.restartErrorTasks()
                job.resumeJob()
            except Exception as e:
                self.parent().showMessage(f"Failed to restart error tasks for node {node.label} on farm", "error")
                logging.warning(f"Error on restartJobErrorTasks:\n{e}")
            else:
                self.parent().showMessage(f"Restarted error tasks for the node {node}")
        else:
            # In this case user can just relaunch the node computation
            # Could be implemented if we had a paused state on the task manager
            # Where error/failed nodes are retained
            pass

    @Slot()
    @Slot(Node)
    @Slot(list)
    def submit(self, nodes: Optional[Union[list[Node], Node]] = None):
        """
        Submit the graph to the default Submitter.
        If a node is specified, submit this node and its uncomputed predecessors.
        Otherwise, submit the whole

        Notes:
            Default submitter is specified using the MESHROOM_DEFAULT_SUBMITTER environment variable.
        """
        self.save()  # graph must be saved before being submitted
        self._undoStack.clear()  # the undo stack must be cleared
        nodes = [nodes] if not isinstance(nodes, Iterable) and nodes else nodes
        mrDefaultSubmitter = os.environ.get('MESHROOM_DEFAULT_SUBMITTER', '')
        chosenSubmitter = self.parent()._defaultSubmitterName or mrDefaultSubmitter
        self.parent().showMessage(f"Submit job on farm through {chosenSubmitter}")
        self.parent().showMessage(f"Nodes to submit : {nodes}")
        self._taskManager.submit(self._graph, chosenSubmitter, nodes, submitLabel=self.submitLabel)

    def updateGraphComputingStatus(self):
        dfsNodes = self._graph.dfsOnFinish(None)[0]
        # TODO : these functions should go on the node part
        # We should do any([node.isRunning for node in dfsNodes])

        # update graph computing status
        computingLocally = any([
            ch._status.execMode == ExecMode.LOCAL and \
            (sessionUid in (ch.node._nodeStatus.submitterSessionUid, ch._status.computeSessionUid)) and \
            (ch._status.status in (Status.RUNNING, Status.SUBMITTED))
            for ch in self._sortedDFSChunks
        ])
        # Note: We do not check computeSessionUid for the submitted status,
        #       as the source instance of the submit has no importance.
        submitted = any([ch._status.execMode == ExecMode.EXTERN and ch._status.status in (Status.RUNNING, Status.SUBMITTED) for ch in self._sortedDFSChunks])

        # Handle nodes with uninitialized chunks
        for node in dfsNodes:
            if node._chunksCreated:
                continue
            if node.getGlobalStatus() in (Status.RUNNING, Status.SUBMITTED):
                # TODO : save session ID in node
                if node._nodeStatus.execMode == ExecMode.LOCAL:
                    computingLocally = True
                elif node._nodeStatus.execMode == ExecMode.EXTERN:
                    submitted = True

        if self._computingLocally != computingLocally or self._submitted != submitted:
            self._computingLocally = computingLocally
            self._submitted = submitted
            self.computeStatusChanged.emit()

        # The inline nodes reading nodes that have just been computed can now be evaluated
        self._graph.evaluateInlineNodes()

    def isComputing(self):
        """ Whether is graph is being computed, either locally or externally. """
        return self.isComputingLocally() or self.isComputingExternally()

    def isComputingExternally(self):
        """ Whether this graph is being computed externally. """
        return self._submitted

    def isComputingLocally(self):
        """ Whether this graph is being computed locally (i.e computation can be stopped). """
        ## One solution could be to check if the thread is still running,
        # but the latency in creating/stopping the thread can be off regarding the update signals.
        # isRunningThread = self._taskManager._thread.isRunning()
        ## Another solution is to retrieve the current status directly from all chunks status
        # isRunning = self._taskManager.hasRunningChunks()
        ## For performance reason, we use a precomputed value updated in updateGraphComputingStatus:
        return self._computingLocally

    def push(self, command):
        """
        Try and push the given command to the undo stack.

        Args:
            command (commands.UndoCommand): the command to push
        """
        return self._undoStack.tryAndPush(command)

    def groupedGraphModification(self, title, disableUpdates=True):
        """
        Get a GroupedGraphModification for this Graph.

        Args:
            title (str): the title of the macro command
            disableUpdates (bool): whether to disable graph updates

        Returns:
            GroupedGraphModification: the instantiated context manager
        """
        return commands.GroupedGraphModification(self._graph, self._undoStack, title, disableUpdates)

    @Slot(str)
    def beginModification(self, name):
        """
        Begin a Graph modification.
        Calls to beginModification and endModification may be nested, but
        every call to beginModification must have a matching call to endModification.
        """
        self._modificationCount += 1
        self._undoStack.beginMacro(name)

    @Slot()
    def endModification(self):
        """ Ends a Graph modification. Must match a call to beginModification. """
        assert self._modificationCount > 0
        self._modificationCount -= 1
        self._undoStack.endMacro()

    @Slot(str, QPoint, result=QObject)
    def addNewNode(self, nodeType, position=None, **kwargs):
        """ [Undoable]
        Create a new Node of type 'nodeType' and returns it.

        Args:
            nodeType (str): the type of the Node to create.
            position (QPoint): (optional) the initial position of the node
            **kwargs: optional node attributes values

        Returns:
            Node: the created node, or the existing node when creating a second GraphInput or GraphOutput node
        """
        # A graph has at most one node of these types
        existingNode = self._graph.findGraphIONode(nodeType)
        if existingNode is not None:
            logging.warning(f'The graph already has the {nodeType} node "{existingNode.name}".')
            return existingNode
        if isinstance(position, QPoint):
            position = Position(position.x(), position.y())
        return self.push(commands.AddNodeCommand(self._graph, nodeType, position=position, **kwargs))

    @Slot(Node, str, result=str)
    def renameNode(self, node: Node, newName: str):
        """ Triggers the node renaming.

        In this function the last `_N` index is removed, then all special characters
        (everything except letters and numbers) are removed.
        The name uniqueness will be ensured later by adding a suffix (e.g. `_1`, `_2`, ...)

        Labels can be used to have special characters in the displayed name.

        Args:
            node (Node): Node to rename.
            newName (str): New name to set.

        Returns:
            str: The final name of the node.
        """
        newName = "_".join(newName.split("_")[:-1]) if "_" in newName else newName
        # Eliminate all characters except digits and letters
        newName = re.sub(r"[^0-9a-zA-Z]", "", newName)
        # Create unique name
        uniqueName = self._graph._createUniqueNodeName(newName, {n._name for n in self._graph._nodes if n != node})
        if not newName or uniqueName == node._name:
            return ""
        return self.push(commands.RenameNodeCommand(self._graph, node, uniqueName))

    def moveNode(self, node: Node, position: Position):
        """
        Move `node` to the given `position`.

        Args:
            node: The node to move.
            position: The target position.
        """
        self.push(commands.MoveNodeCommand(self._graph, node, position))

    @Slot(BackdropNode, int, int)
    def resizeNode(self, node, width, height):
        """
        Resize `node` to the given `width` and `height`.

        Args:
            node: The node to resize.
            width: The target width.
            height: The target height.
        """
        with self.groupedGraphModification("Resize Node"):
            if node.hasInternalAttribute("nodeWidth"):
                self.setAttribute(node.internalAttribute("nodeWidth"), width)
            if node.hasInternalAttribute("nodeHeight"):
                self.setAttribute(node.internalAttribute("nodeHeight"), height)

    @Slot(BackdropNode, int, int, QPoint)
    def resizeAndMoveNode(self, node, width, height, position=None):
        """
        Resize `node` to the given `width` and `height`, and move it to the given `position`.

        Args:
            node: The node to resize and move.
            width: The target width.
            height: The target height.
            position: The target position.
        """
        with self.groupedGraphModification("Resize and Move Node"):
            if node.hasInternalAttribute("nodeWidth"):
                self.setAttribute(node.internalAttribute("nodeWidth"), width)
            if node.hasInternalAttribute("nodeHeight"):
                self.setAttribute(node.internalAttribute("nodeHeight"), height)

            if position:
                self.moveNode(node, Position(position.x(), position.y()))

    @Slot(QPoint, int, int, result=QObject)
    def addBackdropNode(self, position, width, height):
        """[Undoable]
        Create a new Backdrop Node at the given position with the given dimensions as a single undo entry.

        Args:
            position (QPoint): the position of the backdrop node.
            width (int): the width of the backdrop node.
            height (int): the height of the backdrop node.

        Returns:
            BackdropNode: the created node.
        """
        with self.groupedGraphModification("Add Backdrop"):
            node = self.addNewNode("Backdrop", position)
            if node.hasInternalAttribute("nodeWidth"):
                self.setAttribute(node.internalAttribute("nodeWidth"), width)
            if node.hasInternalAttribute("nodeHeight"):
                self.setAttribute(node.internalAttribute("nodeHeight"), height)
        return node

    def _getSelectedMovableNodes(self) -> list[Node]:
        """ Return the selected nodes that can be moved (conversion nodes are not displayed). """
        return [node for node in self.iterSelectedNodes() if not node.isConversionNode]

    @Slot(QPoint)
    def moveSelectedNodesBy(self, offset: QPoint):
        """ Move all the selected nodes by the given `offset`. """

        with self.groupedGraphModification("Move Selected Nodes"):
            for node in self._getSelectedMovableNodes():
                position = Position(node.x + offset.x(), node.y + offset.y())
                self.moveNode(node, position)

    def getMeanPosition(self):
        """ Get the average Position of selected nodes. """
        # Not great, would be better if Position was a non-tuple class
        selectedNodes = self._getSelectedMovableNodes()
        sum_pose = [0, 0]
        nb_tot = 0
        for selectedNode in selectedNodes:
            sum_pose[0] += selectedNode.x
            sum_pose[1] += selectedNode.y
            nb_tot += 1
        return Position(int(sum_pose[0] / nb_tot), int(sum_pose[1] / nb_tot))

    @Slot()
    def alignHorizontally(self):
        """ All nodes are moved horizontally to the same position, on an average position of selected nodes. """
        nodePadding = 50
        selectedNodes = self._getSelectedMovableNodes()
        if len(selectedNodes) < 2:
            return

        # Make sure the list is correctly ordered
        selectedNodes = sorted(selectedNodes, key=lambda node:node.x)

        meanX, meanY = self.getMeanPosition()
        nodeWidth = self.layout.nodeWidth
        # Compute the first node X position
        totalWidth = len(selectedNodes) * nodeWidth + (len(selectedNodes) - 1) * nodePadding
        startX = int(meanX - totalWidth / 2 + nodeWidth / 2)
        with self.groupedGraphModification("Align nodes horizontally"):
            for i, selectedNode in enumerate(selectedNodes):
                x = startX + i * (nodeWidth + nodePadding)
                self.moveNode(selectedNode, Position(x, meanY))

    @Slot()
    def alignVertically(self):
        """ All nodes are moved vertically to the same position, on an average position of selected nodes. """
        selectedNodes = self._getSelectedMovableNodes()
        if len(selectedNodes) < 2:
            return

        meanX, _ = self.getMeanPosition()
        with self.groupedGraphModification("Align nodes vertically"):
            for selectedNode in selectedNodes:
                self.moveNode(selectedNode, Position(meanX, selectedNode.y))

    @Slot(list)
    def removeNodes(self, nodes: list[Node]):
        """
        Remove 'nodes' from the graph.

        Args:
            nodes: The nodes to remove.
        """
        if any(n.locked for n in nodes):
            return

        # Conversion nodes only exist along the edges they convert: remove the ones attached to the removed nodes.
        # They are removed first, so that they are restored last on undo, once their connected nodes exist again.
        nodes = self._getAttachedConversionNodes(nodes) + list(nodes)

        with self.groupedGraphModification("Remove Nodes"):
            for node in nodes:
                self.push(commands.RemoveNodeCommand(self._graph, node))

    def _getAttachedConversionNodes(self, nodes: Iterable[Node], inputs: bool = True, outputs: bool = True) -> list[Node]:
        """
        Return the conversion nodes, not part of `nodes`, connected to `nodes`.

        Args:
            nodes: the nodes to consider.
            inputs: whether to return the conversion nodes connected to the inputs of `nodes`.
            outputs: whether to return the conversion nodes connected to the outputs of `nodes`.
        """
        nodes = set(nodes)
        conversionNodes = []
        for edge in self._graph.edges:
            if inputs and edge.src.node.isConversionNode and edge.dst.node in nodes:
                conversionNodes.append(edge.src.node)
            if outputs and edge.dst.node.isConversionNode and edge.src.node in nodes:
                conversionNodes.append(edge.dst.node)
        return [node for node in dict.fromkeys(conversionNodes) if node not in nodes]

    def _withInternalConversionNodes(self, nodes: Iterable[Node]) -> list[Node]:
        """
        Return `nodes` without their conversion nodes, plus the conversion nodes connecting two of them.
        Conversion nodes are not displayed, so they follow the nodes they connect, not the selection.
        """
        nodes = [node for node in nodes if not node.isConversionNode]
        return nodes + [node for node in self._getAttachedConversionNodes(nodes, outputs=False)
                        if node.inputAttribute.isLink and node.inputAttribute.inputLink.node in nodes]

    @Slot()
    def removeSelectedNodes(self):
        """ Remove selected nodes from the graph. """
        self.removeNodes(list(self.iterSelectedNodes()))

    @Slot(list)
    def removeNodesFrom(self, nodes: list[Node]):
        """
        Remove all nodes starting from 'nodes' to graph leaves.

        Args:
            nodes: the nodes to start from.
        """
        with self.groupedGraphModification("Remove Nodes From Selected Nodes"):
            nodesToRemove, _ = self._graph.dfsOnDiscover(startNodes=nodes, reverse=True, dependenciesOnly=True)
            # Filter out nodes that will be removed more than once
            uniqueNodesToRemove = list(dict.fromkeys(nodesToRemove))
            # Perform nodes removal from leaves to start node so that edges can be re-created in correct order on redo
            self.removeNodes(list(reversed(uniqueNodesToRemove)))

    @Slot(list, result=list)
    def duplicateNodes(self, nodes: list[Node]) -> list[Node]:
        """
        Duplicate 'nodes'.

        Args:
            nodes: the nodes to duplicate.

        Returns:
            The list of duplicated nodes.
        """
        # Conversion nodes are not displayed: they follow the nodes they feed, whose duplicates get their own
        nodes = [node for node in nodes if not node.isConversionNode]
        if not nodes:
            return []
        nodes += self._getAttachedConversionNodes(nodes, outputs=False)
        nPositions = [(n.x, n.y) for n in self._graph.nodes]
        # Enable updates between duplication and layout to get correct depths during layout
        with self.groupedGraphModification("Duplicate Selected Nodes", disableUpdates=False):
            # Disable graph updates during duplication
            with self.groupedGraphModification("Node duplication", disableUpdates=True):
                duplicates = self.push(commands.DuplicateNodesCommand(self._graph, nodes))
            # Move nodes below the bounding box formed by the duplicated node(s)
            bbox = self._layout.boundingBox(nodes)

            for n in duplicates:
                yPos = n.y + self.layout.gridSpacing + bbox[3]
                if (n.x, yPos) in nPositions:
                    # Make sure the node will not be moved on top of another node
                    while (n.x, yPos) in nPositions:
                        yPos = yPos + self.layout.gridSpacing + self.layout.nodeHeight
                    self.moveNode(n, Position(n.x, yPos))
                else:
                    self.moveNode(n, Position(n.x, bbox[3] + self.layout.gridSpacing + n.y))
                nPositions.append((n.x, n.y))

        return duplicates

    @Slot(list, result=list)
    def duplicateNodesFrom(self, nodes: list[Node]) -> list[Node]:
        """
        Duplicate all nodes starting from 'nodes' to graph leaves.

        Args:
            node: The nodes to start from.
        Returns:
            The list of duplicated nodes.
        """
        with self.groupedGraphModification("Duplicate Nodes From Selected Nodes"):
            nodesToDuplicate, _ = self._graph.dfsOnDiscover(startNodes=nodes, reverse=True, dependenciesOnly=True)
            # Filter out nodes that will be duplicated more than once
            uniqueNodesToDuplicate = list(dict.fromkeys(nodesToDuplicate))
            duplicates = self.duplicateNodes(uniqueNodesToDuplicate)
        return duplicates

    @Slot(Edge, result=bool)
    def canExpandForLoop(self, currentEdge):
        """ Check if the list attribute can be expanded by looking at all the edges connected to it. """
        listAttribute = currentEdge.src.root
        # Check that the parent is indeed a ListAttribute (it could be a GroupAttribute, for example)
        if not listAttribute or not isinstance(listAttribute, ListAttribute):
            return False
        srcIndex = listAttribute.index(currentEdge.src)
        allSrc = [e.src for e in self._graph.edges.values()]
        for i in range(len(listAttribute)):
            if i == srcIndex:
                continue
            if listAttribute.at(i) in allSrc:
                return False
        return True

    @staticmethod
    def _getConvertedAttribute(attribute: Attribute) -> Attribute:
        """
        Return the attribute receiving the converted value if `attribute` is the input of a conversion node
        (the edge drawn in the Graph Editor ends there), `attribute` itself otherwise.
        """
        if attribute.node.isConversionNode:
            outputLinks = attribute.node.outputAttribute.outputLinks
            if outputLinks:
                return outputLinks[0]
        return attribute

    @Slot(Edge, result=Edge)
    def expandForLoop(self, currentEdge):
        """ Expand 'node' by creating all its output nodes. """
        with self.groupedGraphModification("Expand For Loop Node"):
            listAttribute = currentEdge.src.root
            dst = currentEdge.dst
            # Duplicate the node fed by the loop, not the conversion node in between (duplicated along with it)
            convertedDst = self._getConvertedAttribute(dst)

            for i in range(1, len(listAttribute)):
                duplicates = self.duplicateNodesFrom([convertedDst.node])
                newNode = duplicates[0]
                previousEdge = self.graph.edge(newNode.attribute(convertedDst.name))
                if previousEdge.src.node.isConversionNode:
                    previousEdge = self.graph.edge(previousEdge.src.node.inputAttribute)
                self.replaceEdge(previousEdge, listAttribute.at(i), previousEdge.dst)

            # Last, replace the edge with the first element of the list
            return self.replaceEdge(currentEdge, listAttribute.at(0), dst)

    @Slot(Edge)
    def collapseForLoop(self, currentEdge):
        """ Collapse 'node' by removing all its output nodes. """
        with self.groupedGraphModification("Collapse For Loop Node"):
            listAttribute = currentEdge.src.root
            srcIndex = listAttribute.index(currentEdge.src)
            allSrc = [e.src for e in self._graph.edges.values()]
            for i in reversed(range(len(listAttribute))):
                if i == srcIndex:
                    continue
                occurrence = allSrc.index(listAttribute.at(i)) if listAttribute.at(i) in allSrc else -1
                if occurrence != -1:
                    # Remove the node fed by the loop: its conversion node is removed along with it
                    dst = self._getConvertedAttribute(self.graph.edges.at(occurrence).dst)
                    self.removeNodesFrom([dst.node])
                    # update the edges from allSrc
                    allSrc = [e.src for e in self._graph.edges.values()]

    @Slot()
    def clearSelectedNodesData(self):
        """ Clear data from all selected nodes. """
        self.clearData(self.iterSelectedNodes())

    @Slot(list)
    def clearData(self, nodes: list[Node]):
        """ Clear data from 'nodes'. """
        for n in nodes:
            n.clearData()
        # Clearing data does not change the chunk statuses: reset the inline nodes reading the cleared nodes
        self._graph.evaluateInlineNodes()

    @Slot(list)
    def clearDataFrom(self, nodes: list[Node]):
        """
        Clear data from all nodes starting from 'nodes' to graph leaves.

        Args:
            nodes: The nodes to start from.
        """
        self.clearData(self._graph.dfsOnDiscover(startNodes=nodes, reverse=True, dependenciesOnly=True)[0])

    @Slot(Attribute, Attribute, result=bool)
    def createsCycle(self, src, dst):
        """ Whether connecting 'src' to 'dst' would make a node depend on itself. """
        return self._graph.createsCycle(src, dst)

    @Slot(Attribute, Attribute)
    def addEdge(self, src, dst):
        if isinstance(src, AnySet):
            self.push(commands.ConnectAnySetCommand(self._graph, src=dst, anySetAttribute=src, isSource=True))
        elif isinstance(dst, AnySet):
            self.push(commands.ConnectAnySetCommand(self._graph, src=src, anySetAttribute=dst))
        elif isinstance(src, ListAttribute) and not isinstance(dst, ListAttribute):
            if len(src) == 0:
                logging.warning(f"Cannot connect the empty list '{src.fullName}' to '{dst.fullName}'.")
                return
            self._addEdge(src.at(0), dst)
        elif isinstance(dst, ListAttribute) and not isinstance(src, ListAttribute):
            with self.groupedGraphModification(f"Insert and Add Edge on {dst.fullName}"):
                self.appendAttribute(dst)
                self._addEdge(src, dst.at(-1))
        else:
            self._addEdge(src, dst)

    def _addEdge(self, src, dst):
        conversionNodeTypes = []
        if not isinstance(src, AnySet) and not dst.validateIncomingConnection(src):
            conversionNodeTypes = self._graph.getConversionNodeTypes(src, dst)
        conversionNode = self._reusableConversionNode(dst, conversionNodeTypes)
        if conversionNode:
            # Reconnect the input of the conversion node in place, keeping its parameters
            if conversionNode.inputAttribute.inputLink is not src:
                self.push(commands.AddEdgeCommand(self._graph, src, conversionNode.inputAttribute))
            return
        with self.groupedGraphModification(f"Connect '{src.fullName}'->'{dst.fullName}'"):
            oldEdge = self._graph.edges.get(dst)
            if oldEdge:
                # Only disconnect `dst`: removeEdge would also remove it if it is a list element
                self.push(commands.RemoveEdgeCommand(self._graph, oldEdge))
                if oldEdge.src.node.isConversionNode:
                    # A conversion node only exists along the edge it converts
                    self.removeNodes([oldEdge.src.node])
            if conversionNodeTypes:
                # Attributes of different types: connect them through the first available conversion node
                self._addConversionNode(conversionNodeTypes[0], src, dst)
                return
            self.push(commands.AddEdgeCommand(self._graph, src, dst))

    def _reusableConversionNode(self, dst: Attribute, conversionNodeTypes: list[str]) -> Optional[Node]:
        """
        Return the conversion node already converting the value of `dst` if it can be reused to convert
        a new source, or None.

        Args:
            dst: the attribute being connected.
            conversionNodeTypes: the conversion node types able to convert the new source for `dst`.
        """
        edge = self._graph.edges.get(dst)
        if edge is None or not edge.src.node.isConversionNode:
            return None
        node = edge.src.node
        return node if node.nodeType in conversionNodeTypes else None

    def _addConversionNode(self, nodeType: str, src: Attribute, dst: Attribute,
                           position: Optional[Position] = None) -> Node:
        """
        [Undoable]
        Create a conversion node of type `nodeType`, converting the value of `src` for `dst`.

        Args:
            nodeType: the conversion node type.
            src: the attribute providing the value to convert.
            dst: the attribute receiving the converted value.
            position: the position of the node. If None, the node is placed between `src` and `dst`.

        Returns:
            The created conversion node.
        """
        if position is None:
            position = self._graph.getConversionNodePosition(src, dst)
        with self.groupedGraphModification(f"Connect '{src.fullName}' through {nodeType}"):
            node = self.push(commands.AddNodeCommand(self._graph, nodeType, position=position))
            self.push(commands.AddEdgeCommand(self._graph, src, node.inputAttribute))
            self.push(commands.AddEdgeCommand(self._graph, node.outputAttribute, dst))
        return node

    @Slot(Attribute, Attribute, result=bool)
    def canConvert(self, src: Attribute, dst: Attribute) -> bool:
        """
        Return whether `src` can be connected to `dst` through a conversion node, following the list rules
        of `addEdge`: a list connected to a single attribute (for loop) is converted from its first element,
        and a single attribute connected to a list is converted into a new element of the list.
        """
        if isinstance(src, ListAttribute) and not isinstance(dst, ListAttribute):
            if len(src) == 0:
                return False
            src = src.at(0)
        elif isinstance(dst, ListAttribute) and not isinstance(src, ListAttribute):
            # Temporary element, matching the one that addEdge would append to the list
            dst = attributeFactory(dst.desc.elementDesc, None, dst.isOutput, dst.node, dst)
        return bool(self._graph.getConversionNodeTypes(src, dst))

    @Slot(Node, result=list)
    def getConversionNodeTypes(self, node: Node) -> list[str]:
        """
        Return the conversion node types available to convert the value between the attributes connected
        by the conversion `node` (including its own type), or an empty list if it is not connected.
        """
        if not node or not node.isConversionNode:
            return []
        src, dsts = node.inputAttribute.inputLink, node.outputAttribute.outputLinks
        if src is None or not dsts:
            return []
        return self._graph.getConversionNodeTypes(src, dsts[0])

    @Slot(Node, str, result=QObject)
    def replaceConversionNode(self, node: Node, nodeType: str) -> Optional[Node]:
        """
        [Undoable]
        Replace the conversion `node` with a new conversion node of type `nodeType`, connected
        to the same attributes. If `node` was selected, the new node is selected instead.

        Returns:
            The new conversion node, or None if `nodeType` cannot replace `node`.
        """
        if nodeType == node.nodeType or nodeType not in self.getConversionNodeTypes(node):
            return None
        # A conversion node converts a single edge: one source, one destination
        src, dst = node.inputAttribute.inputLink, node.outputAttribute.outputLinks[0]
        position = node.position
        wasSelected = self.selectedNode is node
        if wasSelected:
            # Do not keep a reference to the removed node
            self.selectedNode = None
        with self.groupedGraphModification(f"Replace Conversion '{node.name}' with {nodeType}"):
            # Disconnect the output explicitly, so that a destination list element is not removed with the node
            self.push(commands.RemoveEdgeCommand(self._graph, self._graph.edge(dst)))
            self.push(commands.RemoveNodeCommand(self._graph, node))
            newNode = self._addConversionNode(nodeType, src, dst, position)
        if wasSelected:
            self.selectNodes([newNode])
            self.selectedNode = newNode
        return newNode

    @Slot(Edge)
    def removeEdge(self, edge):
        # Ignore edges that are not part of the graph anymore (e.g. removed with a conversion node)
        if edge.dst is None or self._graph.edge(edge.dst) is not edge:
            return
        conversionNode = next((attr.node for attr in (edge.src, edge.dst) if attr.node.isConversionNode), None)
        if conversionNode:
            # A conversion node only exists along the edge it converts: remove it with all its edges
            self.removeNodes([conversionNode])
            return
        with self.groupedGraphModification(f"Remove Edge and Delete {edge.dst.fullName}"):
            if isinstance(edge.dst.root, ListAttribute):
                self.push(commands.RemoveEdgeCommand(self._graph, edge))
                self.removeAttribute(edge.dst)
                return
            self.push(commands.RemoveEdgeCommand(self._graph, edge))

    @Slot(list)
    def deleteEdgesByIndices(self, indices):
        with self.groupedGraphModification("Remove Edges"):
            copied = list(self._graph.edges)
            for index in indices:
                self.removeEdge(copied[index])

    @Slot()
    def disconnectSelectedNodes(self):
        with self.groupedGraphModification("Disconnect Nodes"):
            selectedNodes = self._withInternalConversionNodes(self.getSelectedNodes())
            for edge in self._graph.edges[:]:
                # Remove only the edges which are coming or going out of the current selection
                if edge.src.node in selectedNodes and edge.dst.node in selectedNodes:
                    continue

                if edge.dst.node in selectedNodes or edge.src.node in selectedNodes:
                    self.removeEdge(edge)

    @Slot(Edge, Attribute, Attribute, result=Edge)
    def replaceEdge(self, edge, newSrc, newDst):
        with self.groupedGraphModification(f"Replace Edge '{edge.src.fullName}'->'{edge.dst.fullName}' with '{newSrc.fullName}'->'{newDst.fullName}'"):
            if newDst is edge.dst and newDst.node.isConversionNode:
                # Reconnect the input of the conversion node in place: removing the edge would remove the node
                self.push(commands.AddEdgeCommand(self._graph, newSrc, newDst))
            else:
                self.removeEdge(edge)
                self.addEdge(newSrc, newDst)
        return self._graph.edge(newDst)

    @Slot(Attribute, result=Edge)
    def getEdge(self, dst):
        return self._graph.edge(dst)

    @Slot(Attribute, "QVariant")
    def setAttribute(self, attribute, value):
        if isinstance(attribute, ListAttribute) and attribute.conversionNodes:
            with self.groupedGraphModification(f"Set Attribute '{attribute.name}'"):
                # The elements of the list are replaced: remove the conversion nodes feeding them
                self._removeConversionNodesOf(attribute)
                self.push(commands.SetAttributeCommand(self._graph, attribute, value))
            return
        self.push(commands.SetAttributeCommand(self._graph, attribute, value))

    @Slot(Attribute)
    def resetAttribute(self, attribute):
        """ Reset 'attribute' to its default value. """
        with self.groupedGraphModification(f"Reset Attribute '{attribute.name}'"):
            # if the attribute is a ListAttribute, remove all edges
            if isinstance(attribute, ListAttribute):
                self._removeConversionNodesOf(attribute)
                for edge in self._graph.edges:
                    # if the edge is connected to one of the ListAttribute's elements, remove it
                    if edge.src in attribute.value:
                        self.removeEdge(edge)
            self.push(commands.SetAttributeCommand(self._graph, attribute, attribute.getDefaultValue()))

    @Slot(Attribute, str, "QVariant")
    def addAttributeKeyValue(self, attribute, key, value):
        """ Add the given (key, value) pair to the given keyable attribute. """
        self.push(commands.AddAttributeKeyValueCommand(self._graph, attribute, key, value))

    @Slot(Attribute, str)
    def addAttributeKeyDefaultValue(self, attribute, key):
        """ Add the given key with the default value to the given keyable attribute. """
        self.push(commands.AddAttributeKeyValueCommand(self._graph, attribute, key, attribute.getDefaultValue()))

    @Slot(Attribute, str)
    def removeAttributeKey(self, attribute, key):
        """ Remove the given key from the given keyable attribute. """
        self.push(commands.RemoveAttributeKeyCommand(self._graph, attribute, key))

    @Slot(str, str, "QVariantMap")
    def setObservationFromName(self, shapeFullName, key, observation):
        """ Set the given observation for the given shape attribute name. """
        shape = self.graph.attribute(shapeFullName)
        if shape is None:
            shape = self.graph.internalAttribute(shapeFullName)
        self.push(commands.SetObservationCommand(self._graph, shape, key, observation))

    @Slot(ShapeAttribute, str, "QVariantMap")
    def setObservation(self, shape, key, observation):
        """ Set the given observation for the given shape attribute. """
        self.push(commands.SetObservationCommand(self._graph, shape, key, observation))

    @Slot(ShapeAttribute, str)
    def removeObservation(self, shape, key):
        """ Remove the given observation for the given shape attribute. """
        self.push(commands.RemoveObservationCommand(self._graph, shape, key))

    @Slot(CompatibilityNode, result=Node)
    def upgradeNode(self, node):
        """ Upgrade a CompatibilityNode. """
        return self.push(commands.UpgradeNodeCommand(self._graph, node))

    @Slot()
    def upgradeAllNodes(self):
        """ Upgrade all upgradable CompatibilityNode instances in the graph. """
        with self.groupedGraphModification("Upgrade all Nodes"):
            nodes = [n for n in self._graph._compatibilityNodes.values() if n.canUpgrade]
            sortedNodes = sorted(nodes, key=lambda x: x.name)
            for node in sortedNodes:
                self.upgradeNode(node)

    @Slot()
    def forceNodesStatusUpdate(self):
        """ Force re-evaluation of graph's nodes status. """
        self._graph.updateStatusFromCache(force=True)

    @Slot(Attribute, QJsonValue)
    def appendAttribute(self, attribute, value=QJsonValue()):
        if isinstance(value, QJsonValue):
            if value.isArray():
                pyValue = value.toArray().toVariantList()
            else:
                pyValue = None if value.isNull() else value.toObject()
        else:
            pyValue = value
        self.push(commands.ListAttributeAppendCommand(self._graph, attribute, pyValue))

    @Slot(Attribute)
    def removeAttribute(self, attribute):
        with self.groupedGraphModification(f"Remove '{attribute.fullName}'"):
            self._removeConversionNodesOf(attribute)
            # Removing a conversion node also removes the list element it feeds
            if attribute in list(attribute.root.value):
                self.push(commands.ListAttributeRemoveCommand(self._graph, attribute))

    @Slot(Attribute, str, result=Attribute)
    def addAnySetAttribute(self, attribute, attributeType):
        """
        Add a new child attribute of the given description type to an AnySet attribute.

        Args:
            attribute (Attribute): the AnySet attribute
            attributeType (str): the description type of the new attribute (e.g. "FloatParam")

        Returns:
            Attribute: the created attribute, or None if it could not be created
        """
        if not isinstance(attribute, AnySet):
            return None
        command = commands.AddAnySetAttributeCommand(self._graph, attribute, attributeType)
        if not self.push(command):
            return None
        self._addAnySetAttributeCommand = command
        return self._graph.attribute(f"{attribute.fullName}.{command.value['name']}")

    @Slot(Attribute)
    def cancelAnySetAttributeCreation(self, attribute):
        """
        Remove an AnySet child that has just been added, without leaving any trace in the undo history.
        If other commands have been done since it was added, it is removed with an undoable command instead.

        Args:
            attribute (Attribute): the AnySet child created by addAnySetAttribute()
        """
        if not isinstance(attribute.root, AnySet):
            return
        command = self._addAnySetAttributeCommand
        self._addAnySetAttributeCommand = None
        if command is not None and attribute.fullName == f"{command.anySetAttrName}.{command.value['name']}" \
                and self._undoStack.discardLastCommand(command):
            return
        self.removeAnySetAttribute(attribute)

    @Slot(Attribute, "QVariantMap")
    def editAnySetAttribute(self, attribute, parameters):
        """
        Edit the description parameters of an AnySet child attribute.

        Args:
            attribute (Attribute): the AnySet child attribute
            parameters (dict): the edited parameters, among "name", "label", "description", "advanced",
                               "defaultValue", "range" (numeric types) and "values" (choices)
        """
        if not isinstance(attribute.root, AnySet):
            return
        try:
            command = commands.EditAnySetAttributeCommand(self._graph, attribute, parameters)
        except ValueError as e:
            logging.warning(f"Cannot edit attribute '{attribute.fullName}': {e}")
            return
        if command.newValue != command.oldValue:
            self.push(command)

    @Slot(Attribute)
    def removeAnySetAttribute(self, attribute):
        if not isinstance(attribute.root, AnySet):
            return
        with self.groupedGraphModification(f"Remove '{attribute.fullName}'"):
            self._removeConversionNodesOf(attribute)
            self.push(commands.RemoveAnySetAttributeCommand(self._graph, attribute))

    def _removeConversionNodesOf(self, attribute: Attribute):
        """
        [Undoable]
        Remove the conversion nodes feeding `attribute` or its elements or children, before removing or
        replacing it: they would otherwise stay in the graph, hidden and only connected to their source.
        They are removed first, so that they are restored last on undo, once the attribute exists again.
        """
        conversionNodes = attribute.conversionNodes
        if conversionNodes:
            self.removeNodes(conversionNodes)

    @Slot(Attribute, int)
    def moveAnySetAttribute(self, attribute, offset):
        if not isinstance(attribute.root, AnySet):
            return
        self.push(commands.MoveAnySetAttributeCommand(self._graph, attribute, offset))

    @Slot(Attribute)
    def removeImage(self, image):
        if image is None:
            return
        with self.groupedGraphModification("Remove Image"):
            # Look if the viewpoint's intrinsic is used by another viewpoint
            # If not, remove it
            intrinsicId = image.intrinsicId.value

            intrinsicUsed = False
            for intrinsic in self.cameraInit.attribute("viewpoints").getSerializedValue():
                if image.getSerializedValue() != intrinsic and intrinsic['intrinsicId'] == intrinsicId:
                    intrinsicUsed = True
                    break

            if not intrinsicUsed:
                # Find the intrinsic and remove it
                for intrinsic in self.cameraInit.attribute("intrinsics"):
                    if intrinsic.getSerializedValue()["intrinsicId"] == intrinsicId:
                        self.removeAttribute(intrinsic)
                        break

            # After every check we finally remove the attribute
            self.removeAttribute(image)
        self.imageListChanged.emit()

    @Slot(list)
    def removeImages(self, images: list):
        """ Remove a list of images as a single operation. """
        if not images:
            return
        self.push(commands.RemoveSelectedImagesCommand(self._graph, self.cameraInit, images))
        self.imageListChanged.emit()

    @Slot()
    def removeAllImages(self):
        with self.groupedGraphModification("Remove All Images"):
            self.push(commands.RemoveImagesCommand(self._graph, [self.cameraInit]))
        self.imageListChanged.emit()

    @Slot()
    def removeImagesFromAllGroups(self):
        with self.groupedGraphModification("Remove Images From All CameraInit Nodes"):
            self.push(commands.RemoveImagesCommand(self._graph, list(self.cameraInits)))
        self.imageListChanged.emit()

    @Slot(list)
    @Slot(list, int)
    def selectNodes(self, nodes, command=QItemSelectionModel.SelectionFlag.ClearAndSelect):
        """ Update selection with `nodes` using the specified `command`. """
        indices = [self._graph._nodes.indexOf(node) for node in nodes]
        self.selectNodesByIndices(indices, command)

    @Slot(Node)
    @Slot(Node, int)
    def selectFollowing(self, node: Node, command=QItemSelectionModel.SelectionFlag.ClearAndSelect):
        """ Select all the nodes that depend on `node`. """
        self.selectNodes(
            self._graph.dfsOnDiscover(startNodes=[node], reverse=True, dependenciesOnly=True)[0], command
        )
        self.selectedNode = node

    @Slot(int)
    @Slot(int, int)
    def selectNodeByIndex(self, index: int, command=QItemSelectionModel.SelectionFlag.ClearAndSelect):
        """ Update selection with node at the given `index` using the specified `command`. """
        if isinstance(command, int):
            command = QItemSelectionModel.SelectionFlag(command)

        self.selectNodesByIndices([index], command)

        if self._nodeSelection.isRowSelected(index):
            self.selectedNode = self._graph.nodes.at(index)

    @Slot(list)
    @Slot(list, int)
    def selectNodesByIndices(
        self, indices: list[int], command=QItemSelectionModel.SelectionFlag.ClearAndSelect
    ):
        """
        Update selection with node at given `indices` using the specified `command`.

        Args:
            indices: The list of indices to select.
            command: The selection command to use.
        """
        if isinstance(command, int):
            command = QItemSelectionModel.SelectionFlag(command)

        itemSelection = QItemSelection()
        for index in indices:
            itemSelection.select(
                self._graph.nodes.index(index), self._graph.nodes.index(index)
            )

        self._nodeSelection.select(itemSelection, command)

        if self.selectedNode and not self.isSelected(self.selectedNode):
            self.selectedNode = None

    def iterSelectedNodes(self) -> Iterator[Node]:
        """ Iterate over the currently selected nodes. """
        for idx in self._nodeSelection.selectedRows():
            yield self._graph.nodes.at(idx.row())

    @Slot(result=list)
    def getSelectedNodes(self) -> list[Node]:
        """ Return the list of selected Node instances. """
        return list(self.iterSelectedNodes())

    @Slot(Node, result=bool)
    def isSelected(self, node: Node) -> bool:
        """ Whether `node` is part of the current selection. """
        return self._nodeSelection.isRowSelected(self._graph.nodes.indexOf(node))

    @Slot()
    def clearNodeSelection(self):
        """ Clear all node selection. """
        self.selectedNode = None
        self._nodeSelection.clear()

    def clearNodeHover(self):
        """ Reset currently hovered node to None. """
        self.hoveredNode = None

    @Slot(str)
    def setSelectedNodesColor(self, color: str):
        """
        Sets the Provided color on the selected Nodes.

        Args:
            color (str): Hex code of the color to be set on the nodes.
        """
        # Update the color attribute of the nodes which are currently selected
        with self.groupedGraphModification("Set Nodes Color"):
            # For each of the selected nodes -> Check if the node has a color -> Apply the color if it has
            for node in self.iterSelectedNodes():
                if node.hasInternalAttribute("color"):
                    self.setAttribute(node.internalAttribute("color"), color)

    @Slot(result=str)
    def getSelectedNodesContent(self) -> str:
        """
        Serialize the current node selection and return it as JSON formatted string.

        Returns an empty string if the selection is empty.
        """
        if not self._nodeSelection.hasSelection():
            return ""
        nodes = self._withInternalConversionNodes(self.getSelectedNodes())
        if not nodes:
            # Only hidden conversion nodes are selected: they cannot be copied on their own
            return ""
        graphData = self._graph.serializePartial(nodes)
        return json.dumps(graphData, indent=4)

    @Slot(str, QPoint, result=list)
    def pasteNodes(self, serializedData: str, position: Optional[QPoint]=None) -> list[Node]:
        """
        Import string-serialized graph content `serializedData` in the current graph, optionally at the given
        `position`.
        If the `serializedData` does not contain valid serialized graph data, nothing is done.

        This method can be used with the result of "getSelectedNodesContent".
        But it also accepts any serialized content that matches the graph data or graph content format.

        For example, it is enough to have:
        {"nodeName_1": {"nodeType":"CameraInit"}, "nodeName_2": {"nodeType":"FeatureMatching"}}
        in `serializedData` to create a default CameraInit and a default FeatureMatching nodes.

        Args:
            serializedData: The string-serialized graph data.
            position: The position where to paste the nodes. If None, the nodes are pasted at (0, 0).

        Returns:
            list: the list of Node objects that were pasted and added to the graph
        """
        try:
            graphData = json.loads(serializedData)
        except json.JSONDecodeError:
            logging.warning("Content is not a valid JSON string.")
            return []

        pos = Position(position.x(), position.y()) if position else Position(0, 0)
        result = self.push(commands.PasteNodesCommand(self._graph, graphData, pos))
        if result is False:
            logging.warning("Content is not a valid graph data.")
            return []
        return result

    @Slot(Node, result=bool)
    def canComputeNode(self, node: Node) -> bool:
        """ Check if the node can be computed. """
        if node.isCompatibilityNode or not node.isComputableType or node.getLocked():
            return False
        if node.isComputed:
            return True
        if self._graph.canComputeTopologically(node) and self._graph.canSubmitOrCompute(node) % 2 == 1:
            return True
        return False

    @Slot(Node, result=bool)
    def canSubmitNode(self, node: Node) -> bool:
        """ Check if the node can be submitted. """
        if node.isCompatibilityNode or not node.isComputableType or node.getLocked():
            return False
        if node.isComputed:
            return True
        if self._graph.canComputeTopologically(node) and self._graph.canSubmitOrCompute(node)> 1:
            return True
        return False

    undoStack = Property(QObject, lambda self: self._undoStack, constant=True)
    graphChanged = Signal()
    graph = Property(Graph, lambda self: self._graph, notify=graphChanged)
    taskManager = Property(TaskManager, lambda self: self._taskManager, constant=True)
    nodes = Property(QObject, lambda self: self._graph.nodes, notify=graphChanged)
    layout = Property(GraphLayout, lambda self: self._layout, constant=True)

    computeStatusChanged = Signal()
    computing = Property(bool, isComputing, notify=computeStatusChanged)
    computingExternally = Property(bool, isComputingExternally, notify=computeStatusChanged)
    computingLocally = Property(bool, isComputingLocally, notify=computeStatusChanged)
    canSubmit = Property(bool, lambda self: len(submitters), constant=True)

    sortedDFSChunks = Property(QObject, lambda self: self._sortedDFSChunks, constant=True)
    lockedChanged = Signal()

    imageListChanged = Signal()

    selectedNodeChanged = Signal()
    # Current main selected node
    selectedNode = makeProperty(QObject, "_selectedNode", selectedNodeChanged, resetOnDestroy=True)
    # Current chunk selected (used to send signals from TaskManager to ChunksListView)
    selectedChunkChanged = Signal()
    selectedChunk = makeProperty(QObject, "_selectedChunk", selectedChunkChanged, resetOnDestroy=True)

    nodeSelection = makeProperty(QObject, "_nodeSelection")

    hoveredNodeChanged = Signal()
    # Currently hovered node
    hoveredNode = makeProperty(QObject, "_hoveredNode", hoveredNodeChanged, resetOnDestroy=True)

    filePollerRefreshChanged = Signal(int)
    filePollerRefresh = Property(int, lambda self: self._chunksMonitor.filePollerRefresh, notify=filePollerRefreshChanged)
