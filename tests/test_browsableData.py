import logging
import pytest
from meshroom.core import desc

FIELDS = [desc.Field("id", "Id", desc.FieldType.INT), desc.Field("path", "Image", desc.FieldType.IMAGE)]


def test_defaultHookProvidesNothing():
    assert desc.Node().getBrowsableData(None) is None


def test_imageFieldIsFirstImage():
    data = desc.BrowsableData(FIELDS + [desc.Field("mask", "Mask", desc.FieldType.IMAGE)], [])
    assert data.imageField == "path"
    assert desc.BrowsableData(FIELDS[:1], []).imageField is None


def test_validRecordsMayOmitFields():
    data = desc.BrowsableData(FIELDS, [{"id": 1, "path": "/a.jpg"}, {"id": 2}], key="id")
    assert desc.checkBrowsableData(data, "N") is data


def test_invalidDataIsRejectedAndLogged(caplog):
    bad = [
        desc.BrowsableData(FIELDS + [desc.Field("id", "Again")], []),        # duplicate field
        desc.BrowsableData(FIELDS, [], key="missing"),                       # unknown key
        desc.BrowsableData(FIELDS, [{"id": 1, "other": 2}]),                 # unknown record field
        desc.BrowsableData(FIELDS, ["notADict"]),
        desc.BrowsableData(None, []),
        desc.BrowsableData(FIELDS, None),
        desc.BrowsableData([object()], []),
        desc.BrowsableData(FIELDS, [], key=["x"]),
        {"fields": [], "records": []},                                       # plain dict
    ]
    with caplog.at_level(logging.ERROR):
        assert all(desc.checkBrowsableData(b, "MyNode_1") is None for b in bad)
    assert caplog.text.count("MyNode_1") == len(bad)


def test_noneIsNotAnError(caplog):
    with caplog.at_level(logging.ERROR):
        assert desc.checkBrowsableData(None, "N") is None
    assert caplog.text == ""


def test_fieldTypeIsCoercedFromStr():
    field = desc.Field("a", "A", "int")
    assert field.type is desc.FieldType.INT
    data = desc.BrowsableData([field], [{"a": 1}])
    assert desc.checkBrowsableData(data, "N") is data


def test_unknownFieldTypeIsRejected():
    with pytest.raises(ValueError):
        desc.Field("a", "A", "bogus")


def test_nonStrFieldNameIsRejectedAndLogged(caplog):
    data = desc.BrowsableData([desc.Field([1], "A")], [])
    with caplog.at_level(logging.ERROR):
        assert desc.checkBrowsableData(data, "MyNode_1") is None
    assert "MyNode_1" in caplog.text


class ImagesNode(desc.Node):
    """ Sample node providing its data directly. """

    def getBrowsableData(self, node):
        return desc.BrowsableData(FIELDS, [{"id": 1, "path": "/a.jpg"}, {"id": 2, "path": "/b.jpg"}], key="id")


class LazyImagesNode(desc.Node):
    """ Sample node providing a loader of its data, to run outside of the main thread. """

    def getBrowsableData(self, node):
        def load():
            return desc.BrowsableData(FIELDS, [{"id": 3, "path": "/c.jpg"}], key="id")
        return load


def test_nodeProvidesData():
    data = desc.checkBrowsableData(ImagesNode().getBrowsableData(None), "N")
    assert data is not None and data.key == "id" and len(data.records) == 2


def test_nodeProvidesLoader():
    loader = LazyImagesNode().getBrowsableData(None)
    assert callable(loader)
    data = desc.checkBrowsableData(loader(), "N")
    assert data is not None and data.records == [{"id": 3, "path": "/c.jpg"}]
