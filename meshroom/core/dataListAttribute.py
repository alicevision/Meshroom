#!/usr/bin/env python
from __future__ import annotations

import copy
import json
import threading

from meshroom.common import DataListModel, Property, Variant
from meshroom.core import hashValue
from meshroom.core.attribute import Attribute, raiseIfLink


class DataListAttribute(Attribute):
    """ Live instance of a desc.DataList: a list of plain dicts held in one DataListModel.

    Unlike a ListAttribute of GroupAttributes, the elements are not Attribute instances:
    each element is a dict holding one value per item description, in the order of the items.
    The values, the serialization and the UID are the same as for a ListAttribute of GroupAttributes
    with the same items.
    """

    # Sentinel for "no pending dynamic value" (None is a valid pending value: a reset)
    _NO_PENDING_VALUE = object()

    def __init__(self, node, attributeDesc, isOutput: bool, root=None, parent=None):
        super().__init__(node, attributeDesc, isOutput, root, parent)

    def __len__(self):
        return len(self.value)

    def __iter__(self):
        return iter(self.value)

    def _itemDefaultValue(self, item):
        """ Return the default value of a field, as Attribute.getDefaultValue does for a child attribute. """
        if item.value is None and not self._isOutput and item._valueType is not None:
            return item._valueType()
        return copy.copy(item.value)

    def _validateRow(self, row) -> dict:
        """
        Build a new element from 'row': missing fields are filled with their default value, and each field
        is validated by its item description, as the child attribute would do in a ListAttribute of groups.

        Raises:
            ValueError: if 'row' is not a dict or holds keys that match no item.
        """
        if not isinstance(row, dict):
            raise ValueError(f"DataList '{self.name}': elements must be dicts (got {type(row)}).")
        items = self._desc.items
        unknownKeys = set(row) - {item.name for item in items}
        if unknownKeys:
            raise ValueError(f"DataList '{self.name}': unknown keys {sorted(unknownKeys)} "
                             f"(expected: {[item.name for item in items]}).")
        return {item.name: item.validateValue(row[item.name]) if item.name in row else self._itemDefaultValue(item)
                for item in items}

    def _validateRows(self, rows) -> list:
        """ Validate the container 'rows' (a list of dicts, or its string form) and each of its elements. """
        return [self._validateRow(row) for row in self._desc.validateValue(rows)]

    def _notifyValueChanged(self):
        """ Request a graph update for an input, then emit valueChanged. """
        if self.isInput:
            self.requestGraphUpdate()
        self.valueChanged.emit()

    @raiseIfLink
    def append(self, value):
        self.extend([value])

    @raiseIfLink
    def extend(self, values):
        self.insert(len(self), values)

    @raiseIfLink
    def insert(self, index, value):
        """ Insert one element (a dict) or several elements (a list of dicts) at 'index'. """
        rows = self._validateRows(value if isinstance(value, (list, tuple)) else [value])
        self._value.insert(index, rows)
        self._notifyValueChanged()

    @raiseIfLink
    def remove(self, index, count=1):
        """ Remove 'count' elements from 'index'. Raises IndexError, without any change, for an invalid range. """
        self._value.removeAt(index, count)
        self._notifyValueChanged()

    # Override
    def _initValue(self):
        # Pending value of a dynamic output, set from any thread and swapped into the model on the main thread
        self._dynamicValueLock = threading.RLock()
        self._dynamicValue = DataListAttribute._NO_PENDING_VALUE
        self._value = DataListModel([item.name for item in self._desc.items], parent=self)

    # Override
    def _setValue(self, value):
        if self.isOutput:
            # Outputs are set in a worker thread (processChunk): only store the validated rows, which is
            # pure Python. The model is updated on the main thread by _resolveValue.
            rows = None if value is None else self._validateRows(value)
            with self._dynamicValueLock:
                self._dynamicValue = rows  # None is a pending reset
            # Queued by Qt to the main-thread receivers, which read the value and so trigger _resolveValue
            self.valueChanged.emit()
            return
        if value is None:
            self.resetToDefaultValue()
            return
        if self._handleLinkValue(value):
            return
        # Validate everything before modifying the model, so that an invalid value leaves it unchanged
        self._value.reset(self._validateRows(value))
        self._notifyValueChanged()

    # Override
    def resetToDefaultValue(self):
        self._value.reset([])
        self._notifyValueChanged()

    def _populateFromDynamicValue(self, value):
        """ Store the value loaded from the values file as pending, and notify (as ListAttribute does). """
        self._setValue(value)

    # Override
    def _resolveValue(self):
        """ Swap the pending value of a dynamic output into the model, on the main thread only. """
        if self._dynamicValue is DataListAttribute._NO_PENDING_VALUE:
            return
        if threading.current_thread() is not threading.main_thread():
            return
        # The swap is done under the lock so that getPrimitiveValue (worker thread) never reads the old model
        # once the pending value is gone. The lock is reentrant and the pending value is cleared before the
        # reset, so that a slot reading the value during the reset does not resolve again.
        with self._dynamicValueLock:
            pendingValue = self._dynamicValue
            if pendingValue is DataListAttribute._NO_PENDING_VALUE:
                return
            self._dynamicValue = DataListAttribute._NO_PENDING_VALUE
            self._value.reset(pendingValue or [])
        self.valueChanged.emit()

    # Override
    def getDefaultValue(self) -> list:
        return []

    # Override
    def getSerializedValue(self):
        if self.isLink:
            return self._getInputLink().asLinkExpr()
        return [dict(row) for row in self._value]

    # Override
    def getPrimitiveValue(self, exportDefault=True):
        """
        Return the elements as a list of dicts. Without 'exportDefault', the fields equal to their default value
        are dropped, as well as the elements whose fields are all default (as ListAttribute/GroupAttribute do).
        A pending value of a dynamic output is returned without touching the model.
        """
        with self._dynamicValueLock:
            pending = self._dynamicValue
            if pending is not DataListAttribute._NO_PENDING_VALUE:
                return [dict(row) for row in pending or []]
            return self._primitiveFromModel(exportDefault)

    def _primitiveFromModel(self, exportDefault):
        if exportDefault:
            return [dict(row) for row in self._value]
        defaults = {item.name: self._itemDefaultValue(item) for item in self._desc.items}
        primitiveValue = []
        for row in self._value:
            nonDefault = {key: v for key, v in row.items() if v != defaults[key]}
            if nonDefault:
                primitiveValue.append(nonDefault)
        return primitiveValue

    # Override
    def getValueStr(self, withQuotes=True) -> str:
        """ Return the JSON of the elements (deterministic), quoted with double quotes if 'withQuotes'. """
        valueStr = json.dumps(self.getPrimitiveValue(), sort_keys=True)
        return f'"{valueStr}"' if withQuotes else valueStr

    # Override
    def upgradeValue(self, exportedValue):
        """ Set the value within a compatibility node: the keys that match no item are dropped.
        As in a GroupAttribute, a row can also be a list/tuple holding the values in the order of the items.

        Raises:
            ValueError: if a list/tuple row does not hold one value per item (as desc.GroupAttribute.validateValue).
        """
        if self._handleLinkValue(exportedValue):
            return
        if not isinstance(exportedValue, list):
            raise RuntimeError("DataListAttribute.upgradeValue: the given value is of type " +
                               str(type(exportedValue)) + " but a 'list' is expected.")
        itemNames = [item.name for item in self._desc.items]

        def upgradeRow(row):
            if isinstance(row, dict):
                return {key: v for key, v in row.items() if key in itemNames}
            if isinstance(row, (list, tuple)):
                if len(row) != len(itemNames):
                    raise ValueError(f"DataList '{self.name}': incoherent number of values in element {row} "
                                     f"(expected {len(itemNames)}).")
                return dict(zip(itemNames, row))
            return row

        self._setValue([upgradeRow(row) for row in exportedValue])

    # Override
    def uid(self):
        """ Same UID as a ListAttribute of GroupAttributes holding the same values (see ListAttribute.uid). """
        if self.isOutput and self._desc.isDynamicValue:
            return hashValue((self.name, self.node._uid))
        if self.isLink:
            return self._getInputLink(recursive=True).uid()

        def fieldUid(v):
            # Same as Attribute.uid() on a scalar or on a non-exclusive choice value
            return hashValue([hashValue(x) for x in sorted(v)]) if isinstance(v, (list, tuple, set)) else hashValue(v)

        items = [item for item in self._desc.items if item.enabled and item.invalidate]
        return hashValue([hashValue([fieldUid(row[item.name]) for item in items]) for row in self._value])

    # Override value property setter
    value = Property(Variant, Attribute._getValue, _setValue, notify=Attribute.valueChanged)
    isDefault = Property(bool, lambda self: len(self.value) == 0, notify=Attribute.valueChanged)
