# desc/browsableData.py

import logging
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional


class FieldType(str, Enum):
    """ Type of a field of a BrowsableData. """
    STR = "str"
    INT = "int"
    FLOAT = "float"
    BOOL = "bool"
    FILE = "file"
    IMAGE = "image"


@dataclass(frozen=True)
class Field:
    """ A named column of a BrowsableData: its record key, its display label and its type. """
    name: str
    label: str
    type: FieldType = FieldType.STR

    def __post_init__(self):
        """ Accept the type as a FieldType value (e.g. "int").

        Raises:
            ValueError: If the type is not a FieldType value.
        """
        object.__setattr__(self, "type", FieldType(self.type))


@dataclass
class BrowsableData:
    """ Tabular data a node provides to the Data Browser.

    Attributes:
        fields: The columns of the data.
        records: The rows, as dicts keyed by field name (a record may omit fields).
        key: Optional name of the field that identifies a record.
    """
    fields: List[Field]
    records: List[Dict[str, Any]]
    key: Optional[str] = None

    @property
    def imageField(self) -> Optional[str]:
        """ Name of the first IMAGE field, or None if there is none. """
        for f in self.fields:
            if f.type == FieldType.IMAGE:
                return f.name
        return None

    def validate(self) -> None:
        """ Check the consistency of the data.

        Raises:
            ValueError: On fields that are not a list of Field, a field name that is not a str, records that are not
                a list, a key that is neither None nor a str, duplicate field names, a key that is not a field name,
                a record that is not a dict or a record using an unknown field name.
        """
        if not isinstance(self.fields, list) or not all(isinstance(f, Field) for f in self.fields):
            raise ValueError("fields must be a list of Field")
        if not all(isinstance(f.name, str) for f in self.fields):
            raise ValueError("field names must be str")
        if not isinstance(self.records, list):
            raise ValueError("records must be a list")
        if self.key is not None and not isinstance(self.key, str):
            raise ValueError("key must be None or a str")
        names = [f.name for f in self.fields]
        if len(set(names)) != len(names):
            raise ValueError("duplicate field names")
        if self.key is not None and self.key not in names:
            raise ValueError(f"key '{self.key}' is not a field name")
        for i, record in enumerate(self.records):
            if not isinstance(record, dict):
                raise ValueError(f"record {i} is not a dict")
            unknown = [k for k in record if k not in names]
            if unknown:
                raise ValueError(f"record {i} has unknown fields {unknown}")


def checkBrowsableData(result: Any, nodeName: str) -> Optional[BrowsableData]:
    """ Validate what a node's getBrowsableData provided.

    Args:
        result: The value to check.
        nodeName: Name of the node, used in the error message.

    Returns:
        The data if it is a valid BrowsableData, None if result is None or invalid (an error is logged).
    """
    if result is None:
        return None
    if not isinstance(result, BrowsableData):
        logging.error(f"{nodeName}: getBrowsableData must provide a BrowsableData, got {type(result).__name__}")
        return None
    try:
        result.validate()
    except ValueError as e:
        logging.error(f"{nodeName}: invalid browsable data: {e}")
        return None
    return result
