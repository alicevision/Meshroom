import pytest

# dataBrowserModel imports PySide6 (Qt model): skip when it is not available
dataBrowserModel = pytest.importorskip("meshroom.ui.dataBrowserModel", exc_type=ImportError)
from meshroom.core import desc  # noqa: E402

FIELDS = [desc.Field("viewId", "View ID", desc.FieldType.INT), desc.Field("path", "Image", desc.FieldType.IMAGE)]
RECORDS = [{"viewId": 3, "path": "/img/c.jpg"}, {"viewId": 1, "path": "/img/a.jpg"},
           {"viewId": 2}, {"path": "/img/nokey.jpg"}, {"viewId": 1, "path": "/img/duplicate.jpg"}]


def makeModel(data):
    model = dataBrowserModel.DataBrowserModel()
    model.setBrowsableData(data)
    return model


def test_lookupsByKey():
    model = makeModel(desc.BrowsableData(FIELDS, RECORDS, key="viewId"))
    assert model.recordOfKey("1") is RECORDS[1]  # the first record wins
    assert model.recordOfKey("9") is None
    assert model.imageOfKey("3") == "/img/c.jpg"
    assert model.imageOfKey("2") == ""
    assert model.rowOfKey("2") == 2
    assert model.rowOfKey("9") == -1


def test_orderedKeysByImagePath():
    model = makeModel(desc.BrowsableData(FIELDS, RECORDS, key="viewId"))
    # Records without key are skipped, records without image come first
    assert model.orderedKeys == ["2", "1", "3"]


def test_withoutKeyOrImage():
    model = makeModel(desc.BrowsableData(FIELDS, RECORDS))
    assert model.recordOfKey("1") is None
    assert model.orderedKeys == []
    model = makeModel(desc.BrowsableData(FIELDS[:1], [{"viewId": 5}, {"viewId": 4}], key="viewId"))
    assert model.orderedKeys == ["5", "4"]  # model order kept
    assert model.imageOfKey("5") == ""


def test_resetRebuildsTheLookups():
    model = makeModel(desc.BrowsableData(FIELDS, RECORDS, key="viewId"))
    model.setBrowsableData(None)
    assert model.recordOfKey("1") is None
    assert model.orderedKeys == []
    assert model.imageOfKey("1") == ""
