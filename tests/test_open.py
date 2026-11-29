"""Tests for msol-open.py: file types, the Graph sign-in and the OneDrive upload (no network)."""
import base64
import hashlib
import importlib.util
import io
import json
import os
import stat
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("msol_open", ROOT / "msol-open.py")
mo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mo)


class Reply:
    def __init__(self, body=b""):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self):
        return self.body

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class FakeNet:
    """urlopen stand-in: records requests, answers from a list (or raises)."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.requests = []

    def __call__(self, req, timeout=None):
        self.requests.append(req)
        r = self.replies.pop(0)
        if isinstance(r, Exception):
            raise r
        return Reply(r)


def http_error(code, body):
    return urllib.error.HTTPError("https://x", code, "Bad", {}, io.BytesIO(json.dumps(body).encode()))


class Files(unittest.TestCase):
    def test_office_files_map_to_their_app(self):
        self.assertEqual(mo.app_for(Path("a/Report.DOCX")), "word")
        self.assertEqual(mo.app_for(Path("b.xlsx")), "excel")
        self.assertEqual(mo.app_for(Path("c.odp")), "powerpoint")

    def test_other_files_are_refused(self):
        self.assertIsNone(mo.app_for(Path("notes.txt")))
        self.assertIsNone(mo.app_for(Path("docx")))

    def test_file_url_becomes_a_path(self):
        self.assertEqual(mo.local_path("file:///tmp/My%20File.docx"), Path("/tmp/My File.docx"))

    def test_drive_path_escapes_each_segment(self):
        self.assertEqual(mo.drive_path("msol uploads", "a#b?.docx"), "msol%20uploads/a%23b%3F.docx")
        self.assertEqual(mo.drive_path("/x//y/", "z.xlsx"), "x/y/z.xlsx")
        self.assertEqual(mo.drive_path("", "../z.xlsx"), "..%2Fz.xlsx")

    def test_html_escape(self):
        self.assertEqual(mo._html('<a href="x">&'), "&lt;a href=&quot;x&quot;&gt;&amp;")

    def test_default_local_app_skips_msol_itself(self):
        run = mock.Mock(return_value=mock.Mock(stdout="msol-open.desktop\n"))
        with mock.patch.object(mo.subprocess, "run", run):
            self.assertIsNone(mo.default_local_app("application/msword"))
        run.return_value.stdout = "libreoffice-writer.desktop\n"
        with mock.patch.object(mo.subprocess, "run", run):
            self.assertEqual(mo.default_local_app("application/msword"), "libreoffice-writer.desktop")
        with mock.patch.object(mo.subprocess, "run", side_effect=OSError):
            self.assertIsNone(mo.default_local_app("application/msword"))


class GraphCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.token = Path(self.tmp.name) / "graph" / "token.json"

    def graph(self, net=None, client="cid"):
        return mo.Graph(client, "common", self.token, net or FakeNet())

    def store(self, **kw):
        data = {"client_id": "cid", "access_token": "AT", "refresh_token": "RT",
                "expires_at": time.time() + 3600, **kw}
        self.graph()._save(data)


class Tokens(GraphCase):
    def test_saved_token_is_private(self):
        self.store()
        self.assertEqual(stat.S_IMODE(self.token.stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.token.parent.stat().st_mode), 0o700)
        self.assertTrue(self.graph().connected())

    def test_token_of_another_client_id_is_ignored(self):
        self.store()
        self.assertFalse(self.graph(client="other").connected())

    def test_fresh_access_token_is_reused(self):
        self.store()
        net = FakeNet()
        self.assertEqual(self.graph(net).access_token(), "AT")
        self.assertEqual(net.requests, [])

    def test_expired_access_token_is_refreshed(self):
        self.store(expires_at=0)
        net = FakeNet({"access_token": "AT2", "expires_in": 3600})
        self.assertEqual(self.graph(net).access_token(), "AT2")
        form = urllib.parse.parse_qs(net.requests[0].data.decode())
        self.assertEqual(form["grant_type"], ["refresh_token"])
        self.assertEqual(form["refresh_token"], ["RT"])
        self.assertEqual(json.loads(self.token.read_text())["refresh_token"], "RT")   # kept

    def test_refused_refresh_forgets_the_token(self):
        self.store(expires_at=0)
        net = FakeNet(http_error(400, {"error": "invalid_grant", "error_description": "revoked"}))
        with self.assertRaisesRegex(mo.GraphError, "revoked"):
            self.graph(net).access_token()
        self.assertFalse(self.token.exists())

    def test_not_connected(self):
        with self.assertRaisesRegex(mo.GraphError, "not connected"):
            self.graph().access_token()


class SignIn(GraphCase):
    def test_auth_url_uses_pkce(self):
        verifier, challenge = mo._pkce()
        want = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, want)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(
            self.graph().auth_url("http://localhost:1", challenge, "st")).query)
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["scope"], ["Files.ReadWrite offline_access"])
        self.assertEqual(q["redirect_uri"], ["http://localhost:1"])

    def browser(self, params):
        """open_url stand-in: follows the redirect like Edge would, with these query params."""
        def open_url(url):
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
            sent = {k: (q["state"] if v == "STATE" else v) for k, v in params.items()}
            target = q["redirect_uri"].replace("localhost", "127.0.0.1") + "/?" + urllib.parse.urlencode(sent)
            def go():
                try:
                    urllib.request.urlopen(target, timeout=5).read()
                except urllib.error.HTTPError as e:
                    e.close()
            threading.Thread(target=go, daemon=True).start()
        return open_url

    def test_code_is_exchanged_for_a_token(self):
        net = FakeNet({"access_token": "AT", "refresh_token": "RT", "expires_in": 3600})
        g = self.graph(net)
        g.sign_in(self.browser({"code": "C0DE", "state": "STATE"}), timeout=10)
        form = urllib.parse.parse_qs(net.requests[0].data.decode())
        self.assertEqual(form["code"], ["C0DE"])
        self.assertTrue(form["code_verifier"][0])
        self.assertTrue(g.connected())

    def test_refusal_is_reported(self):
        with self.assertRaisesRegex(mo.GraphError, "user said no"):
            self.graph().sign_in(self.browser({"error": "access_denied", "error_description": "user said no",
                                               "state": "STATE"}), timeout=10)

    def test_wrong_state_is_ignored(self):
        with self.assertRaisesRegex(mo.GraphError, "in time"):
            self.graph().sign_in(self.browser({"code": "C0DE", "state": "forged"}), timeout=2)
        self.assertFalse(self.token.exists())

    def test_cancel_stops_waiting(self):
        with self.assertRaisesRegex(mo.GraphError, "cancelled"):
            self.graph().sign_in(lambda _url: None, timeout=30, cancelled=lambda: True)


class Upload(GraphCase):
    def file(self, size):
        f = Path(self.tmp.name) / "Q3 report.xlsx"
        f.write_bytes(b"x" * size)
        return f

    def test_small_file_is_one_put(self):
        self.store()
        net = FakeNet({"name": "Q3 report.xlsx", "webUrl": "https://example/edit"})
        seen = []
        item = self.graph(net).upload(self.file(10), "msol uploads", lambda d, t: seen.append((d, t)))
        self.assertEqual(item["webUrl"], "https://example/edit")
        req = net.requests[0]
        self.assertEqual(req.get_method(), "PUT")
        self.assertIn("/me/drive/root:/msol%20uploads/Q3%20report.xlsx:/content", req.full_url)
        self.assertIn("conflictBehavior=rename", req.full_url)
        self.assertEqual(req.get_header("Authorization"), "Bearer AT")
        self.assertEqual(seen[-1], (10, 10))

    def test_large_file_uses_an_upload_session(self):
        self.store()
        size = mo.CHUNK + 5
        net = FakeNet({"uploadUrl": "https://up.example/session"}, {}, {"name": "x", "webUrl": "https://w"})
        item = self.graph(net).upload(self.file(size), "f")
        self.assertEqual(item["webUrl"], "https://w")
        create, first, last = net.requests
        self.assertTrue(create.full_url.endswith(":/createUploadSession"))
        self.assertEqual(json.loads(create.data)["item"]["@microsoft.graph.conflictBehavior"], "rename")
        self.assertEqual(first.get_header("Content-range"), f"bytes 0-{mo.CHUNK - 1}/{size}")
        self.assertEqual(last.get_header("Content-range"), f"bytes {mo.CHUNK}-{size - 1}/{size}")
        self.assertIsNone(first.get_header("Authorization"))     # pre-authorised URL: no token

    def test_graph_error_message_is_passed_on(self):
        self.store()
        net = FakeNet(http_error(507, {"error": {"code": "quotaLimitReached", "message": "Insufficient Space"}}))
        with self.assertRaisesRegex(mo.GraphError, "507 Insufficient Space"):
            self.graph(net).upload(self.file(1), "f")

    def test_network_failure(self):
        self.store()
        net = FakeNet(urllib.error.URLError("no route"))
        with self.assertRaisesRegex(mo.GraphError, "could not reach Microsoft"):
            self.graph(net).upload(self.file(1), "f")


class Cli(unittest.TestCase):
    def run_cli(self, *args, env=None):
        out = io.StringIO()
        with mock.patch.dict(os.environ, env or {}, clear=False), redirect_stdout(out):
            code = mo.cli(["--onedrive", *args])
        return code, out.getvalue()

    def test_status_without_client_id(self):
        code, out = self.run_cli("status", env={"MSOL_GRAPH_CLIENT_ID": ""})
        self.assertEqual(code, 0)
        self.assertIn("automatic upload: off", out)

    def test_disconnect_deletes_the_token(self):
        with tempfile.TemporaryDirectory() as d:
            tok = Path(d) / "token.json"
            tok.write_text("{}")
            with mock.patch.object(mo, "TOKEN_FILE", tok):
                code, out = self.run_cli("disconnect")
            self.assertEqual(code, 0)
            self.assertFalse(tok.exists())
            self.assertIn("Disconnected", out)

    def test_unknown_command(self):
        with mock.patch.object(sys, "stderr", io.StringIO()):
            self.assertEqual(self.run_cli("bogus")[0], 1)


if __name__ == "__main__":
    unittest.main()
