import builtins
import hashlib
import io
import ssl
import sys
import types
import urllib.error
import urllib.request

import pytest

from meshroom.core import httpUtils


@pytest.fixture
def noTruststore(monkeypatch):
    """ Make "import truststore" fail. """
    realImport = builtins.__import__

    def fakeImport(name, *args, **kwargs):
        if name == "truststore":
            raise ImportError("No module named 'truststore'")
        return realImport(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "truststore", raising=False)
    monkeypatch.setattr(builtins, "__import__", fakeImport)


def test_createSslContext_withoutTruststore(noTruststore):
    context = httpUtils._createSslContext()
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert context.check_hostname


def test_createSslContext_truststoreFailure(monkeypatch):
    """ A failing truststore must not prevent the module from working. """
    def failingContext(*args, **kwargs):
        raise RuntimeError("unsupported platform")

    monkeypatch.setitem(sys.modules, "truststore", types.SimpleNamespace(SSLContext=failingContext))
    context = httpUtils._createSslContext()
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED


def test_createSslContext_usesTruststore(monkeypatch):
    sentinel = object()
    monkeypatch.setitem(sys.modules, "truststore", types.SimpleNamespace(SSLContext=lambda protocol: sentinel))
    assert httpUtils._createSslContext() is sentinel


class _FakeResponse:
    status = 200

    def __init__(self):
        self.closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True


def test_requestsUseSslContext(monkeypatch):
    """ All requests verify certificates with the module's SSL context, and close their response. """
    calls = []
    responses = []

    def fakeUrlopen(request, timeout=None, context=None):
        calls.append(context)
        responses.append(_FakeResponse())
        return responses[-1]

    monkeypatch.setattr(urllib.request, "urlopen", fakeUrlopen)

    assert httpUtils.fetchStatus("https://example.invalid") == 200
    assert httpUtils.etagMatch("https://example.invalid", "etag") is False

    assert calls == [httpUtils._SSL_CONTEXT] * 2
    assert all(response.closed for response in responses)


def test_etagMatch_notModified(monkeypatch):
    def fakeUrlopen(request, timeout=None, context=None):
        raise urllib.error.HTTPError(request.full_url, 304, "Not Modified", {}, None)

    monkeypatch.setattr(urllib.request, "urlopen", fakeUrlopen)
    assert httpUtils.etagMatch("https://example.invalid", "etag") is True


class FakeResponse(io.BytesIO):
    """ A response of urllib.request.urlopen(), served from memory. """

    def __init__(self, body, status, headers):
        super().__init__(body)
        self.status = status
        self.headers = headers


def test_fetchToFileResumesInterruptedDownload(tmp_path, monkeypatch):
    """ A download cut by the server is resumed from the received bytes, with a range request. """
    content = b"0123456789"
    requests = []

    def urlopen(request, timeout, context=None):
        requests.append(request)
        if not request.has_header("Range"):
            # The connection is closed after half of the content.
            return FakeResponse(content[:5], 200, {"Content-Length": "10", "ETag": '"v1"'})
        assert request.get_header("Range") == "bytes=5-" and request.get_header("If-range") == '"v1"'
        return FakeResponse(content[5:], 206, {"Content-Range": "bytes 5-9/10", "ETag": '"v1"'})

    monkeypatch.setattr(httpUtils.urllib.request, "urlopen", urlopen)
    sha256 = httpUtils.fetchToFile("https://example.org/file.bin", tmp_path / "file.bin")

    assert len(requests) == 2
    assert (tmp_path / "file.bin").read_bytes() == content
    assert sha256 == hashlib.sha256(content).hexdigest()
