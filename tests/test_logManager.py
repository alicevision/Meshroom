import io
import time

from meshroom.core.node import fetchAndPrintLogFiles


def test_fetchAndPrintLogFiles(tmp_path):
    oldLog = tmp_path / "0.log"
    # Longer than all the new content, so that the clear is seen whenever the file is read
    oldLog.write_text("old content, longer than the new lines\n")
    newLog = tmp_path / "1.log"
    output = io.BytesIO()

    with fetchAndPrintLogFiles([oldLog.as_posix(), newLog.as_posix()], output=output, interval=0.01):
        # Log cleared before a new computation
        oldLog.write_text("")
        time.sleep(0.05)
        oldLog.write_text("first\n")
        time.sleep(0.05)
        with open(oldLog, "a") as f:
            f.write("second\n")
        newLog.write_text("other chunk\n")

    content = output.getvalue().decode()
    assert "old content" not in content
    assert content.count("first\n") == 1
    assert content.count("second\n") == 1
    assert "other chunk\n" in content


def test_fetchAndPrintLogFilesDeletedLog(tmp_path):
    log = tmp_path / "0.log"
    log.write_text("")
    output = io.BytesIO()

    # A log deleted while it is read must not fail the computation
    with fetchAndPrintLogFiles([log.as_posix()], output=output, interval=0.01):
        log.write_text("first\n")
        time.sleep(0.05)
        log.unlink()
        time.sleep(0.05)

    assert output.getvalue().decode() == "first\n"
