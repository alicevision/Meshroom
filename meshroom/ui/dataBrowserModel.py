""" Data Browser: the data a node provides through its descriptor's `getBrowsableData`, exposed to QML as a table model.

`DataBrowser` keeps the node whose data is shown (its source) and loads its data, in a thread when the node provides
a loader; `DataBrowserModel` exposes that data with one column per field and one row per record.
"""
import logging
from threading import Thread
from typing import Any, Callable, Optional

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QObject, Qt, QTimer, Signal, Slot, Property

from meshroom.core.desc import BrowsableData, checkBrowsableData


class DataBrowserModel(QAbstractTableModel):
    """ Table model of a BrowsableData: one column per field, one row per record. """

    ImageRole = Qt.UserRole + 1
    KeyRole = Qt.UserRole + 2
    RecordRole = Qt.UserRole + 3

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._data: Optional[BrowsableData] = None
        # Record of each key value, as a str (the first record wins); keys sorted by image path
        self._byKey: dict = {}
        self._orderedKeys: list = []

    def setBrowsableData(self, data: Optional[BrowsableData]) -> None:
        """ Show `data` (nothing if None), resetting the model. """
        self.beginResetModel()
        self._data = data
        self._indexKeys()
        self.endResetModel()
        self.fieldsChanged.emit()

    def _indexKeys(self) -> None:
        """ Build the lookup of the records by key and the keys sorted by image path. """
        self._byKey = {}
        if self._data and self._data.key:
            for record in self._data.records:
                if self._data.key in record:
                    self._byKey.setdefault(self._str(record[self._data.key]), record)
        imageField = self._data.imageField if self._data else None
        self._orderedKeys = sorted(self._byKey, key=lambda k: self._str(self._byKey[k].get(imageField)) if imageField else "")

    def _records(self) -> list:
        return self._data.records if self._data else []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() else len(self._records())

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if parent.isValid() or not self._data else len(self._data.fields)

    @staticmethod
    def _str(value: Any) -> str:
        """ Return the text of a cell value: "" if absent. """
        return "" if value is None else str(value)

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or not self._data or not 0 <= index.row() < len(self._data.records):
            return None
        record = self._data.records[index.row()]
        if role == Qt.DisplayRole:
            if not 0 <= index.column() < len(self._data.fields):
                return None
            return self._str(record.get(self._data.fields[index.column()].name))
        if role == self.ImageRole:
            imageField = self._data.imageField
            return self._str(record.get(imageField)) if imageField else ""
        if role == self.KeyRole:
            return self._str(record.get(self._data.key)) if self._data.key else ""
        if role == self.RecordRole:
            return record
        return None

    def roleNames(self) -> dict:
        return {
            Qt.DisplayRole: b"display",
            self.ImageRole: b"image",
            self.KeyRole: b"key",
            self.RecordRole: b"record",
        }

    @Slot(int, result=str)
    def keyAt(self, row: int) -> str:
        """ Return the key value of the record at `row` as a str, "" if there is no key or no such row. """
        records = self._records()
        if not self._data or not self._data.key or not 0 <= row < len(records):
            return ""
        return self._str(records[row].get(self._data.key))

    @Slot(str, result=int)
    def rowOfKey(self, key: str) -> int:
        """ Return the row of the first record whose key value, as a str, is `key`; -1 if there is none. """
        record = self._byKey.get(key)
        if record is None:
            return -1
        return next(row for row, r in enumerate(self._data.records) if r is record)

    # Note: result is a QVariant as returning None from a QObject result crashes QML (PySide6 6.12)
    @Slot(str, result="QVariant")
    def recordOfKey(self, key: str) -> Optional[dict]:
        """ Return the first record whose key value, as a str, is `key`; None if there is none. """
        return self._byKey.get(key)

    @Slot(str, result=str)
    def imageOfKey(self, key: str) -> str:
        """ Return the image path of the record whose key is `key`; "" if there is no such record or no image. """
        record = self._byKey.get(key)
        if record is None or not self._data.imageField:
            return ""
        return self._str(record.get(self._data.imageField))

    def _fields(self) -> list:
        if not self._data:
            return []
        return [{"name": f.name, "label": f.label, "type": f.type.value} for f in self._data.fields]

    fieldsChanged = Signal()
    fields = Property("QVariantList", _fields, notify=fieldsChanged)
    imageField = Property(str, lambda self: (self._data.imageField or "") if self._data else "", notify=fieldsChanged)
    keyField = Property(str, lambda self: (self._data.key or "") if self._data else "", notify=fieldsChanged)
    count = Property(int, lambda self: len(self._records()), notify=fieldsChanged)
    # Keys of the records (as str) sorted by image path: the order of the sequence of the viewers
    orderedKeys = Property("QVariantList", lambda self: list(self._orderedKeys), notify=fieldsChanged)


class DataBrowser(QObject):
    """ Controller of the Data Browser: the node whose data is shown (`source`), the loading `state`, and the `model`.

    A candidate node becomes the source only if it provides data: a node without data keeps the current one.
    The data of the source is evaluated again when its status or its folder changes, and cleared when it is removed.
    """

    EMPTY = "empty"
    LOADING = "loading"
    READY = "ready"
    NO_DATA = "noData"

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._model = DataBrowserModel(self)
        self._source = None
        self._state = self.EMPTY
        # Id of the last load request: the result of an older one is dropped
        self._request = 0
        # At most one loader runs at a time (a superseded loader cannot be stopped and keeps running): the request made
        # meanwhile waits as (request, loader, nodeName), each new one replacing the previous one
        self._loaderRunning = False
        self._pendingLoad = None
        # Status and folder changes come in bursts (one per chunk status change during a computation, one per upstream
        # change): they schedule a single reload, so that the model is not reset nor a loader started for each one
        self._reloadTimer = QTimer(self)
        self._reloadTimer.setSingleShot(True)
        self._reloadTimer.setInterval(200)
        self._reloadTimer.timeout.connect(self.reload)
        # Automatic connection: queued to the main thread when emitted from the loading thread
        self._loaded.connect(self._applyLoaded)

    def _setState(self, state: str) -> None:
        if state != self._state:
            self._state = state
            self.stateChanged.emit()

    def _setSource(self, node) -> None:
        """ Set the source node, moving the connections to its signals from the previous one. """
        if node is self._source:
            return
        if self._source is not None:
            try:
                self._source.globalStatusChanged.disconnect(self._scheduleReload)
                self._source.internalFolderChanged.disconnect(self._scheduleReload)
                self._source.aliveChanged.disconnect(self._onSourceAliveChanged)
            except (RuntimeError, TypeError):
                pass  # source already destroyed
        # A reload scheduled for the previous source must not happen
        self._reloadTimer.stop()
        self._source = node
        # The data of the previous source must not be shown as the data of the new one
        self._model.setBrowsableData(None)
        if node is not None:
            node.globalStatusChanged.connect(self._scheduleReload)
            node.internalFolderChanged.connect(self._scheduleReload)
            node.aliveChanged.connect(self._onSourceAliveChanged)
        self.sourceChanged.emit()

    @staticmethod
    def _check(result: Any, nodeName: str) -> Optional[BrowsableData]:
        """ Return `result` if it is a valid BrowsableData, None otherwise (an error is logged). """
        try:
            return checkBrowsableData(result, nodeName)
        except Exception:
            logging.exception(f"{nodeName}: could not check the browsable data")
            return None

    def _query(self, node) -> Any:
        """ Call the getBrowsableData hook of `node`.

        Returns:
            None (no data, no descriptor, or the hook failed), a valid BrowsableData, or a loader.
        """
        # A CompatibilityNode may have no descriptor
        if node.nodeDesc is None:
            return None
        try:
            result = node.nodeDesc.getBrowsableData(node)
        except Exception:
            logging.exception(f"{node.name}: getBrowsableData failed")
            return None
        if callable(result):
            return result
        return self._check(result, node.name)

    def _apply(self, result: Any) -> None:
        """ Show the data of the source: `result` is a BrowsableData, or a loader run in a thread. """
        self._request += 1
        if isinstance(result, BrowsableData):
            self._model.setBrowsableData(result)
            self._setState(self.READY)
            return
        self._setState(self.LOADING)
        if self._loaderRunning:
            self._pendingLoad = (self._request, result, self._source.name)
        else:
            self._startLoader(self._request, result, self._source.name)

    def _startLoader(self, request: int, loader: Callable[[], Any], nodeName: str) -> None:
        """ Run `loader` in a thread; its result is delivered to `_applyLoaded` with `request`. """
        self._loaderRunning = True

        # Only runs the loader: the node and the Qt objects must not be used from the thread
        def load():
            try:
                data = loader()
            except Exception:
                logging.exception(f"{nodeName}: the browsable data loader failed")
                data = None
            try:
                self._loaded.emit(request, data)
            except RuntimeError:
                pass  # the DataBrowser was destroyed during the load

        # Daemon: a load still running on network storage must not prevent Meshroom from closing
        Thread(target=load, daemon=True).start()

    def _applyLoaded(self, request: int, result: Any) -> None:
        """ Show the data loaded by `request`, unless another request was made since; start the pending load, if any. """
        self._loaderRunning = False
        pending, self._pendingLoad = self._pendingLoad, None
        # A pending request outdated meanwhile (data without loader, no data, cleared) is not run
        if pending is not None and pending[0] == self._request:
            self._startLoader(*pending)
        if request != self._request or self._source is None:
            return
        data = self._check(result, self._source.name)
        self._model.setBrowsableData(data)
        self._setState(self.READY if data else self.NO_DATA)

    @Slot(QObject)
    def setCandidate(self, node) -> None:
        """ Show the data of `node` if it provides some; otherwise (or if `node` is None) nothing changes. """
        if node is None:
            return
        result = self._query(node)
        if result is None:
            return
        self._setSource(node)
        self._apply(result)

    @Slot()
    def reload(self) -> None:
        """ Evaluate the data of the source again: if it provides none, the model is emptied but the source is kept. """
        self._reloadTimer.stop()
        if self._source is None:
            return
        result = self._query(self._source)
        if result is None:
            self._request += 1  # a running load is outdated
            self._model.setBrowsableData(None)
            self._setState(self.NO_DATA)
            return
        self._apply(result)

    @Slot()
    def clear(self) -> None:
        """ Show nothing: no source, an empty model, and the running loads dropped. """
        self._request += 1
        self._reloadTimer.stop()
        self._setSource(None)
        self._model.setBrowsableData(None)
        self._setState(self.EMPTY)

    @Slot()
    def _scheduleReload(self) -> None:
        """ Reload the source 200 ms after a change of its status or folder, once for all the changes meanwhile.

        The timer is not restarted by the changes meanwhile: a computation changing the status continuously must not
        postpone the reload indefinitely.
        """
        if not self._reloadTimer.isActive():
            self._reloadTimer.start()

    @Slot()
    def _onSourceAliveChanged(self) -> None:
        if self._source is not None and not self._source.alive:
            self.clear()

    sourceChanged = Signal()
    stateChanged = Signal()
    # Emitted from the loading thread with the id of the load request and the loader result
    _loaded = Signal(int, object)
    model = Property(QObject, lambda self: self._model, constant=True)
    source = Property(QObject, lambda self: self._source, notify=sourceChanged)
    state = Property(str, lambda self: self._state, notify=stateChanged)
