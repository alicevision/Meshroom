from meshroom.core.fileUtils import resolveRecordPath, toUpperSnake

RECORD = {"viewId": 12, "path": "/img/shot_0042.jpg", "poseId": 7, "intrinsicId": None}


def test_toUpperSnake():
    assert toUpperSnake("viewId") == "VIEW_ID"
    assert toUpperSnake("intrinsicId") == "INTRINSIC_ID"
    assert toUpperSnake("path") == "PATH"
    assert toUpperSnake("rig2Id") == "RIG2_ID"


def test_fieldsGiveTags():
    assert resolveRecordPath("/c/<VIEW_ID>_<POSE_ID>.exr", RECORD, "path") == "/c/12_7.exr"


def test_imageFieldGivesPathTags():
    assert resolveRecordPath("/c/<FILESTEM>.exr", RECORD, "path") == "/c/shot_0042.exr"
    assert resolveRecordPath("<FRAMEID>|<EXTENSION>|<PATH>", RECORD, "path") == "0042|.jpg|/img/shot_0042.jpg"


def test_noneValueAndUnknownTagAreRemoved():
    assert resolveRecordPath("/c/<INTRINSIC_ID><UNKNOWN>.csv", RECORD, "path") == "/c/.csv"


def test_withoutImageField():
    assert resolveRecordPath("/c/<VIEW_ID>/<FILESTEM>", RECORD, None) == "/c/12/"
    assert resolveRecordPath("/c/<VIEW_ID>", {"viewId": 1}, "path") == "/c/1"
