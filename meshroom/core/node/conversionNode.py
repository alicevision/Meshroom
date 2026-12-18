#!/usr/bin/env python

import logging

from meshroom.common import Property, Signal
from meshroom.core.attribute import Attribute
from meshroom.core.node.node import Node


class ConversionNode(Node):
    """
    A Node converting the value of its "input" attribute into the type of its "output" attribute.

    The output value is evaluated on-the-fly from the input value (see desc.ConversionNode.convert),
    so the node is never computed and its output is always up-to-date.
    """
    def __init__(self, nodeType, position=None, parent=None, uid=None, **kwargs):
        super().__init__(nodeType, position, parent=parent, uid=uid, **kwargs)
        self.outputAttribute._valueEvaluator = ConversionNode._evaluateOutputValue
        # Last logged conversion error, to log each error only once
        self._loggedConversionError = ""
        # Attributes receiving the converted value at the last notification (see _notifyConvertedAttributes)
        self._convertedAttributes = []
        # Connecting the output changes the validity of the converted attribute (see Attribute.getErrorMessages)
        self.outputAttribute.outputLinksChanged.connect(self._notifyConvertedAttributes)

    def _isConversionNode(self) -> bool:
        return True

    @staticmethod
    def _evaluateOutputValue(attribute: Attribute):
        return attribute.node.getConvertedValue()

    def getConvertedValue(self):
        """
        Return the converted value of the "input" attribute, or None if it cannot be evaluated
        (dynamic upstream value not computed yet, or conversion error).
        """
        value, error = self._convert()
        if error and error != self._loggedConversionError:
            logging.warning(f"Failed to convert the value '{self.inputAttribute.value}' on node '{self.name}': {error}")
        self._loggedConversionError = error
        return value

    def _convert(self) -> tuple:
        """
        Convert the value of the "input" attribute.

        Returns:
            tuple: the converted value (None if it cannot be evaluated) and the conversion error message
                   (empty if the conversion succeeded or the input value is not available yet).
        """
        value = self.inputAttribute.value
        if value is None:
            return None, ""
        try:
            return self.nodeDesc.convert(self, value), ""
        except Exception as exc:
            return None, str(exc)

    def getConversionError(self) -> str:
        """ Return the error message of the conversion of the current "input" value, or an empty string. """
        return self._convert()[1]

    def _onAttributeChanged(self, attr: Attribute):
        super()._onAttributeChanged(attr)
        if not attr.isInput or (self.graph and self.graph.isLoading):
            return
        # Any change on the inputs (connection, upstream value or conversion parameter) may change
        # the converted value: notify the output attribute and the attributes connected to it.
        output = self.outputAttribute
        output.valueChanged.emit()
        self.conversionErrorChanged.emit()
        if self.graph:
            for edge in self.graph.outEdges(output):
                edge.dst.valueChanged.emit()
        self._notifyConvertedAttributes()

    def _notifyConvertedAttributes(self):
        """
        Notify the converted attributes, and the lists or groups containing them (which also report the conversion
        errors of their elements and children), that their conversion error may have changed.
        The attributes disconnected since the last notification are notified too, as they lose the conversion error.
        """
        convertedAttributes = [edge.dst for edge in self.graph.outEdges(self.outputAttribute)] if self.graph else []
        for attribute in dict.fromkeys(self._convertedAttributes + convertedAttributes):
            for attr in attribute._selfAndParents():
                attr.errorMessageChanged.emit()
            attribute.node.hasInvalidAttributeChanged.emit()
        self._convertedAttributes = convertedAttributes

    # The attribute holding the value to convert.
    inputAttribute = Property(Attribute, lambda self: self.attribute(self.nodeDesc.inputAttributeName), constant=True)
    # The attribute holding the converted value.
    outputAttribute = Property(Attribute, lambda self: self.attribute(self.nodeDesc.outputAttributeName), constant=True)
    # Whether the conversion may lose information (see desc.ConversionNode.lossy).
    isLossy = Property(bool, lambda self: self.nodeDesc.lossy, constant=True)
    conversionErrorChanged = Signal()
    # The error message of the conversion of the current input value, empty if there is none.
    conversionError = Property(str, getConversionError, notify=conversionErrorChanged)
