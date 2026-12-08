"""
Read access to viewpoints (e.g. CameraInit.viewpoints), whatever their form:
  - a ListAttribute of GroupAttributes: each viewpoint is a GroupAttribute;
  - a DataList: each viewpoint is a plain dict.

Pure Python (no Qt import), so that it can be used and tested headless.
"""

import meshroom.common
from meshroom.common.core import CoreDataListModel


def field(viewpoint, name: str):
    """
    Return the value of the field 'name' of 'viewpoint'.

    Args:
        viewpoint (dict|GroupAttribute): the viewpoint.
        name: the name of the field (e.g. "viewId", "path").
    """
    if isinstance(viewpoint, dict):
        value = viewpoint[name]
        # A dict may come from QML (a JS object), where numbers are doubles: ids >= 2^31 (e.g. AliceVision
        # uint32 view ids) come back as floats, which would give "3000000000.0" once converted to a string
        if isinstance(value, float) and value.is_integer():
            return int(value)
        return value
    return viewpoint.childAttribute(name).value


def toDict(viewpoint) -> dict:
    """ Return a new dict holding the values of all the fields of 'viewpoint'. """
    if isinstance(viewpoint, dict):
        return dict(viewpoint)
    return viewpoint.getSerializedValue()


def isDataList(viewpointsValue) -> bool:
    """ Return whether 'viewpointsValue' (the value of a viewpoints attribute) is a DataList model of dicts. """
    return isinstance(viewpointsValue, (meshroom.common.DataListModel, CoreDataListModel))
