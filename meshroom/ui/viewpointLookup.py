import operator

from meshroom.ui import viewpoints as viewpointsAccessor


class _Entry:
    """
    Lookup table of a single viewpoints list, valid as long as the list content and the viewIds are unchanged.

    For a ListAttribute of GroupAttributes, the table snapshots the viewpoints objects and listens to their viewIds.
    For a DataList, the rows are plain dicts that are replaced (never edited in place) on change:
    the table is valid as long as the model's revision is unchanged.
    """

    def __init__(self, viewpoints, onViewIdChanged):
        self.viewpoints = viewpoints
        self._onViewIdChanged = onViewIdChanged
        self._isDataList = viewpointsAccessor.isDataList(viewpoints)
        self._snapshot = []
        self._revision = None
        self._table = None

    def matches(self, viewpoints):
        """ Return True if 'viewpoints' still holds the same viewpoints, in the same order, as the table. """
        if self._isDataList:
            # The revision is read at lookup time: it is bumped after the model's change signals
            return self._revision == viewpoints.revision
        return len(viewpoints) == len(self._snapshot) and all(map(operator.is_, viewpoints, self._snapshot))

    def invalidate(self):
        """ Drop the table and stop listening to the viewIds. """
        self._revision = None
        for vp in self._snapshot:
            try:
                vp.viewId.valueChanged.disconnect(self._onViewIdChanged)
            except RuntimeError:
                # The attribute has already been destroyed
                pass
        self._snapshot = []
        self._table = None

    def markDirty(self):
        """ Rebuild the table on next call to 'get'. """
        self._table = None

    def get(self, viewId):
        """ Return the viewpoint matching 'viewId', rebuilding the table if needed. """
        if self._table is None or not self.matches(self.viewpoints):
            self._build()
        return self._table.get(viewId)

    def _build(self):
        self.invalidate()
        self._table = {}
        if self._isDataList:
            self._revision = self.viewpoints.revision
            for vp in self.viewpoints:
                self._table.setdefault(str(vp["viewId"]), vp)
            return
        self._snapshot = list(self.viewpoints)
        for vp in self._snapshot:
            vp.viewId.valueChanged.connect(self._onViewIdChanged)
            # Keep the first match, like a linear search
            self._table.setdefault(str(vp.viewId.value), vp)


class ViewpointLookup:
    """
    Cached search of a viewpoint by viewId in viewpoints lists (e.g. CameraInit.viewpoints.value),
    a list of GroupAttributes (ListAttribute) or of plain dicts (DataList).
    The viewId values are assumed to be ints and not linked to other attributes.

    'get' always returns the first viewpoint whose viewId matches, like a linear search:
      - a list is checked against a snapshot of its items on each call, so adding, removing or
        reordering viewpoints is detected whatever the order in which signals are delivered;
      - editing a viewId drops the table and calls 'onInvalidated' (ListAttribute only: a DataList row
        is replaced, which bumps the model's revision and so is detected on the next call).
    """

    # Number of viewpoints lists kept in cache (e.g. a CameraInit and a temporary CameraInit)
    MAX_LISTS = 4

    def __init__(self, onInvalidated=None):
        """
        Args:
            onInvalidated: callable invoked when a viewId has been edited, so callers that depend
                           on the lookup result can query it again.
        """
        self._entries = []  # most recently used last
        self._onInvalidated = onInvalidated

    def get(self, viewpoints, viewId):
        """
        Return the first viewpoint of 'viewpoints' whose viewId matches 'viewId', None if not found.

        Args:
            viewpoints: the list model of viewpoints to search in.
            viewId (str): the viewId to look for; None never matches.
        """
        if viewId is None or viewpoints is None or len(viewpoints) == 0:
            return None
        return self._entry(viewpoints).get(viewId)

    def clear(self):
        """ Drop all the tables. """
        for entry in self._entries:
            entry.invalidate()
        self._entries = []

    def _entry(self, viewpoints):
        # Fast path: the most recently used list is usually the one queried again
        if self._entries and self._entries[-1].viewpoints is viewpoints:
            return self._entries[-1]

        # Make sure the entry for the requested viewpoints 
        # list is moved to the end (most recently used) if it exists
        for entry in self._entries:
            if entry.viewpoints is viewpoints:
                self._entries.remove(entry)
                self._entries.append(entry)
                return entry

        # If we reach here, no existing entry matches the requested viewpoints list, so we create a new one
        entry = _Entry(viewpoints, self._onViewIdChanged)
        self._entries.append(entry)
        if len(self._entries) > self.MAX_LISTS:
            self._entries.pop(0).invalidate()
        return entry

    def _onViewIdChanged(self):
        # Only mark tables as outdated: disconnecting here would modify the slots of the signal being emitted
        for entry in self._entries:
            entry.markDirty()
        if self._onInvalidated:
            self._onInvalidated()
