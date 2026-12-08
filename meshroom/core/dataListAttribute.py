#!/usr/bin/env python
from __future__ import annotations

import copy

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
        self._value = DataListModel([item.name for item in self._desc.items], parent=self)

    # Override
    def _setValue(self, value):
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
        """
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
    def upgradeValue(self, exportedValue):
        """ Set the value within a compatibility node: the keys that match no item are dropped. """
        if self._handleLinkValue(exportedValue):
            return
        if not isinstance(exportedValue, list):
            raise RuntimeError("DataListAttribute.upgradeValue: the given value is of type " +
                               str(type(exportedValue)) + " but a 'list' is expected.")
        itemNames = {item.name for item in self._desc.items}
        self._setValue([{key: v for key, v in row.items() if key in itemNames} if isinstance(row, dict) else row
                        for row in exportedValue])

    # Override
    def uid(self):
        """ Same UID as a ListAttribute of GroupAttributes holding the same values (see ListAttribute.uid). """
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
