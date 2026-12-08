import pytest

from meshroom.core import desc
from meshroom.core.attribute import attributeDescriptionFactory

from .dataListNodes import VIEWPOINT_ITEMS


def makeDesc():
    return desc.DataList(name="viewpoints", items=VIEWPOINT_ITEMS)


@pytest.mark.parametrize("nested", [
    desc.GroupAttribute(name="grp", label="", description="", items=[]),
    desc.ListAttribute(name="lst", label="", description="",
                       elementDesc=desc.IntParam(name="i", label="", description="", value=0, range=None)),
])
def test_descRejectsNestedItems(nested):
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[nested])


def test_descRejectsKeyableItem():
    item = desc.FloatParam(name="f", label="", description="", value=0.0, range=None, keyable=True, keyType="frame")
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[item])


def test_descRejectsCallableEnabled():
    item = desc.IntParam(name="i", label="", description="", value=0, range=None, enabled=lambda node: True)
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[item])


def test_descRejectsCommandLineGroup():
    with pytest.raises(ValueError, match="myData"):
        desc.DataList(name="myData", items=[], commandLineGroup="allParams")


def test_descValidateValue():
    d = makeDesc()
    assert d.validateValue("[{'viewId': 1}]") == [{"viewId": 1}]
    with pytest.raises(ValueError):
        d.validateValue(5)
    with pytest.raises(ValueError):
        d.validateValue([3])


def test_descMatchDescription():
    d = makeDesc()
    assert d.matchDescription([{"viewId": 1, "path": "a"}])
    assert not d.matchDescription([{"unknown": 1}])
    assert d.matchDescription([])


def test_descAsDictRoundTrip():
    d = makeDesc()
    assert d.invalidate is True
    rebuilt = attributeDescriptionFactory(d.asDict())
    assert isinstance(rebuilt, desc.DataList)
    assert [(i.name, type(i)) for i in rebuilt.items] == [(i.name, type(i)) for i in d.items]
    assert d.clone().asDict() == d.asDict()
