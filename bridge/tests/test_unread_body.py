"""A call the bridge does not serve must not break the next call on its connection (the owner, 2026-11-30: "Fix it.").
The 404 was sent with the request's body unread, so the body was taken as the start of the next request, which got 400
and the page could show the bridge as off."""
import http.client
import json

import pytest

from agent_bridge.files import Files, serve


class Data:
    def answer(self, body):
        return {"ok": body}


@pytest.fixture
def port(tmp_path):
    files = Files([("work", str(tmp_path))], lambda token: None)
    srv = serve(files, ["https://agent.example.com"], 0, data=Data())
    yield srv.server_address[1]
    srv.shutdown()


@pytest.mark.parametrize("path", ["/text", "/usage", "/health", "/packs", "/nothing"])
@pytest.mark.parametrize("size", [2, 200, 9000, 300000])
def test_call_not_served_leaves_the_next_call_on_the_connection_working(port, path, size):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.request("POST", path, json.dumps("x" * (size - 2)), {"Content-Type": "application/json"})
    r = c.getresponse()
    assert r.status == 404
    r.read()
    used = c.sock
    c.request("POST", "/data", json.dumps({"n": 1}), {"Authorization": "Bearer owner"})
    r = c.getresponse()
    assert (r.status, json.loads(r.read())) == (200, {"ok": {"n": 1}})
    assert c.sock is used  # the same connection, not a new one


def test_body_over_the_limit_closes_the_connection(port):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    c.putrequest("POST", "/nothing")
    c.putheader("Content-Length", str(4 * 1024 * 1024 + 1))
    c.endheaders()
    c.send(b"x" * (4 * 1024 * 1024))
    r = c.getresponse()
    assert r.status == 404
    r.read()
    c.sock.settimeout(10)
    assert c.sock.recv(1) == b""  # closed by the bridge
