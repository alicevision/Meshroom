#!/usr/bin/env python
# coding:utf-8

import ctypes
import os
import sys

from meshroom.core.node.logManager import redirectOutput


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
