#!/usr/bin/env python

import contextlib
import ctypes
import logging
import os
import sys
import threading
from typing import List

from meshroom.core.mtyping import PathLike


class LogFileTail:
    """ Read what is written to a log file, from one read to the next. """

    def __init__(self, logFile: PathLike):
        self.logFile = logFile
        # Skip what is already in the file
        self.position = self._size()

    def _size(self) -> int:
        try:
            return os.path.getsize(self.logFile)
        except OSError:  # Not created yet, or deleted
            return 0

    def readNewContent(self) -> bytes:
        """ Return what was written to the file since the last read. """
        size = self._size()
        # The log is cleared when a computation starts: read it again from its start
        # shortcut: a log cleared and refilled past its old size between two reads loses its start; read from 0 if it shows up
        if size < self.position:
            self.position = 0
        if size == self.position:
            return b""
        with open(self.logFile, "rb") as f:
            f.seek(self.position)
            content = f.read()
        self.position += len(content)
        return content


@contextlib.contextmanager
def fetchAndPrintLogFiles(logFiles: List[PathLike], output=None, interval: float = 0.5):
    """
    Print the lines written to the log files while the context runs.

    Args:
        logFiles: the log files to print. They may not exist yet.
        output: the binary stream to print to. Defaults to the standard output.
        interval: the time in seconds between two reads of the files.
    """
    tails = [LogFileTail(logFile) for logFile in logFiles]
    stop = threading.Event()

    def printNewContent():
        for tail in tails:
            # Best effort: printing the logs must never fail the computation (deleted file, NFS error, closed output)
            try:
                content = tail.readNewContent()
                if content:
                    stream = output if output is not None else sys.stdout.buffer
                    # Print what is waiting in the text stream first to keep the lines in order
                    sys.stdout.flush()
                    stream.write(content)
                    stream.flush()
            except (OSError, ValueError):  # ValueError: output already closed
                pass

    def printUntilStopped():
        while not stop.wait(interval):
            printNewContent()

    thread = threading.Thread(target=printUntilStopped, daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join()
        # Print the last lines
        printNewContent()


def _flushOutput():
    """ Flush the Python and C standard output buffers, so that what was written goes to the current output. """
    sys.stdout.flush()
    sys.stderr.flush()
    # The C library fully buffers the output of native code (e.g. a DCC) written to a file: without a flush, it
    # would be written once the output is restored, or in the log of another chunk
    # shortcut: not flushed on Windows, where native code may use another C runtime than ctypes would load
    if sys.platform != "win32":
        ctypes.CDLL(None).fflush(None)


@contextlib.contextmanager
def redirectOutput(logFile: PathLike):
    """
    Append the standard output and error of the current process to 'logFile', as when a chunk is computed in its
    own process: both the Python ones (print) and the ones of native code (e.g. a DCC).
    """
    _flushOutput()
    savedFds = (os.dup(1), os.dup(2))
    try:
        # Line buffered, so that the prints and the log records written to the same file stay in order
        with open(logFile, "a", buffering=1) as f, contextlib.redirect_stdout(f), contextlib.redirect_stderr(f):
            os.dup2(f.fileno(), 1)
            os.dup2(f.fileno(), 2)
            try:
                yield
            finally:
                _flushOutput()
    finally:
        os.dup2(savedFds[0], 1)
        os.dup2(savedFds[1], 2)
        os.close(savedFds[0])
        os.close(savedFds[1])


class LogManager:
    dateTimeFormatting = '%H:%M:%S'

    def __init__(self, logger, logFile):
        self.logger: logging.Logger = logger
        self.logFile: PathLike = logFile
        self._previousHandlers: List[logging.Handler] = []
        self._previousLevel: int = 0

    class Formatter(logging.Formatter):
        def format(self, record):
            # Make level name lower case
            record.levelname = record.levelname.lower()
            return logging.Formatter.format(self, record)

    def configureLogger(self):
        self._previousLevel = self.logger.level
        self._previousHandlers = []
        for handler in self.logger.handlers[:]:
            self._previousHandlers.append(handler)
            self.logger.removeHandler(handler)
        handler = logging.FileHandler(self.logFile)
        formatter = self.Formatter('[%(asctime)s.%(msecs)03d][%(levelname)s] %(message)s',
                                   self.dateTimeFormatting)
        handler.setFormatter(formatter)
        self.logger.addHandler(handler)

    def restorePreviousLogger(self):
        for h in self.logger.handlers[:]:
            self.logger.removeHandler(h)
        for h in self._previousHandlers:
            self.logger.addHandler(h)
        self.logger.setLevel(self._previousLevel)

    def clearLogFile(self):
        open(self.logFile, 'w').close()

    def start(self, level):
        # Make sure the log file exists
        if not os.path.exists(self.logFile):
            self.clearLogFile()
        self.configureLogger()
        self.logger.propagate = False
        self.logger.setLevel(self.textToLevel(level))
        self.progressBar = False

    def end(self):
        for handler in self.logger.handlers[:]:
            # Stops the file being locked
            handler.close()

    def makeProgressBar(self, end, message=''):
        assert end > 0
        assert not self.progressBar

        self.progressEnd = end
        self.currentProgressTics = 0
        self.progressBar = True

        with open(self.logFile, 'a') as f:
            if message:
                f.write(message+'\n')
            f.write('0%   10   20   30   40   50   60   70   80   90   100%\n')
            f.write('|----|----|----|----|----|----|----|----|----|----|\n\n')

            f.close()

        with open(self.logFile, "r") as f:
            content = f.read()
            self.progressBarPosition = content.rfind('\n')

    def updateProgressBar(self, value):
        assert self.progressBar
        assert value <= self.progressEnd

        tics = round((value/self.progressEnd)*51)

        with open(self.logFile, "r+") as f:
            text = f.read()
            for i in range(tics-self.currentProgressTics):
                text = text[:self.progressBarPosition]+'*'+text[self.progressBarPosition:]
            f.seek(0)
            f.write(text)

        self.currentProgressTics = tics

    def completeProgressBar(self):
        assert self.progressBar

        self.progressBar = False

    @staticmethod
    def textToLevel(text):
        text = text.lower()
        if text in ["critical", "fatal"]:
            return logging.CRITICAL
        elif text == "error":
            return logging.ERROR
        elif text == "warning":
            return logging.WARNING
        elif text == "info":
            return logging.INFO
        elif text == "debug":
            return logging.DEBUG
        elif text == "trace":
            return logging.TRACE
        else:
            return logging.NOTSET
