#!/usr/bin/env python
# coding:utf-8

import ctypes
import io
import os
import sys
import time

from meshroom.core.node import fetchAndPrintLogFiles
from meshroom.core.node.logManager import redirectOutput


def test_fetchAndPrintLogFiles(tmp_path):
    oldLog = tmp_path / "0.log"
    # Longer than all the new content, so that the clear is seen whenever the file is read
    oldLog.write_bytes(b"old content, longer than the new lines\n")
    newLog = tmp_path / "1.log"
    output = io.BytesIO()

    with fetchAndPrintLogFiles([oldLog.as_posix(), newLog.as_posix()], output=output, interval=0.01):
        # Log cleared before a new computation
        oldLog.write_bytes(b"")
        time.sleep(0.05)
        oldLog.write_bytes(b"first\n")
        time.sleep(0.05)
        with open(oldLog, "ab") as f:
            f.write(b"second\n")
        newLog.write_bytes(b"other chunk\n")

    content = output.getvalue().decode()
    assert "old content" not in content
    assert content.count("first\n") == 1
    assert content.count("second\n") == 1
    assert "other chunk\n" in content


def test_fetchAndPrintLogFilesDeletedLog(tmp_path):
    log = tmp_path / "0.log"
    log.write_bytes(b"")
    output = io.BytesIO()

    # A log deleted while it is read must not fail the computation
    with fetchAndPrintLogFiles([log.as_posix()], output=output, interval=0.01):
        log.write_bytes(b"first\n")
        time.sleep(0.05)
        log.unlink()
        time.sleep(0.05)

    assert output.getvalue().decode() == "first\n"


def test_outputIsRedirectedToTheLogFile(tmp_path, capfd):
    logFile = tmp_path / "chunk.log"
    logFile.write_text("previous log\n")

    with redirectOutput(logFile):
        print("python stdout")
        print("python stderr", file=sys.stderr)
        if sys.platform == "win32":
            os.write(1, b"native stdout\n")
        else:
            # Buffered by the C library, as the output of a DCC: flushed before the output is restored
            ctypes.CDLL(None).printf(b"native stdout\n")
        os.write(2, b"native stderr\n")

    # The output is appended to the log file
    log = logFile.read_text()
    assert log.startswith("previous log\n")
    for line in ("python stdout", "python stderr", "native stdout", "native stderr"):
        assert line in log

    # The standard output and error of the process are restored
    print("after")
    os.write(2, b"native after\n")
    out, err = capfd.readouterr()
    assert "after" in out and "native after" in err
    assert "stdout" not in out and "stderr" not in err
