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
        return viewpoint[name]
    return viewpoint.childAttribute(name).value


def toDict(viewpoint) -> dict:
    """ Return a new dict holding the values of all the fields of 'viewpoint'. """
    if isinstance(viewpoint, dict):
        return dict(viewpoint)
    return viewpoint.getSerializedValue()


def isDataList(viewpointsValue) -> bool:
    """ Return whether 'viewpointsValue' (the value of a viewpoints attribute) is a DataList model of dicts. """
    return isinstance(viewpointsValue, (meshroom.common.DataListModel, CoreDataListModel))
