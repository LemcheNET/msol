"""Tests for the input checks in msol-native-host.py and msol-icons.py (stdlib unittest only)."""
import importlib.util
import io
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


def load(name: str, file: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


host = load("msol_native_host", "msol-native-host.py")
icons = load("msol_icons", "msol-icons.py")


class SafeUrl(unittest.TestCase):
    def test_accepts_plain_https(self):
        self.assertEqual(host.safe_url("https://www.office.com/launch/word?a=1"),
                         "https://www.office.com/launch/word?a=1")

    def test_rejects_other_schemes_and_leading_dash(self):
        for url in ("http://office.com", "ftp://x", "-https://x", "--help", "file:///etc/passwd", ""):
            self.assertIsNone(host.safe_url(url), url)

    def test_rejects_whitespace_and_control_characters(self):
        for url in ("https://a b", "https://x\n--evil", "https://x\x00", "https://x\t"):
            self.assertIsNone(host.safe_url(url), repr(url))

    def test_rejects_very_long_urls(self):
        self.assertIsNone(host.safe_url("https://x/" + "a" * 5000))


class AppId(unittest.TestCase):
    def test_host_app_id(self):
        self.assertTrue(host.APP_ID.fullmatch("word"))
        self.assertTrue(host.APP_ID.fullmatch("power-bi_2"))
        for bad in ("", "-x", "../x", "a/b", "A", "a b", "a" * 65):
            self.assertIsNone(host.APP_ID.fullmatch(bad), bad)

    def test_icons_app_id(self):
        self.assertTrue(icons.APP_ID.fullmatch("Word"))
        for bad in ("", "../x", "a/b", ".hidden", "a.b", "-x"):
            self.assertIsNone(icons.APP_ID.fullmatch(bad), bad)


class Decide(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        conf = Path(self.tmp.name) / "apps.conf"
        conf.write_text("word|Word|https://www.office.com/launch/word|||||\n# comment\n\n")
        patcher = mock.patch.dict("os.environ", {"MSOL_APPS_FILE": str(conf)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_app_start_page_launches_the_app(self):
        self.assertEqual(host.decide("https://www.office.com/launch/word"), ("launch", "word"))

    def test_other_microsoft_link_opens_a_window(self):
        url = "https://contoso.sharepoint.com/doc.docx"
        self.assertEqual(host.decide(url), ("open", url))

    def test_login_and_foreign_links_stay_in_the_browser(self):
        self.assertEqual(host.decide("https://login.microsoftonline.com/x")[0], "keep")
        self.assertEqual(host.decide("https://example.org/")[0], "keep")
        self.assertEqual(host.decide("http://www.office.com/")[0], "keep")


class HostMain(unittest.TestCase):
    def run_main(self, msg):
        data = json.dumps(msg).encode()
        stdin = mock.Mock(buffer=io.BytesIO(struct.pack("<I", len(data)) + data))
        stdout = mock.Mock(buffer=io.BytesIO())
        with mock.patch.object(sys, "stdin", stdin), mock.patch.object(sys, "stdout", stdout), \
                mock.patch.object(host.subprocess, "run") as run, \
                mock.patch.object(host.subprocess, "Popen") as popen:
            self.assertEqual(host.main(), 0)
        out = stdout.buffer.getvalue()
        reply = json.loads(out[4:])
        return reply, run, popen

    def test_unsafe_url_is_kept_and_nothing_runs(self):
        reply, run, popen = self.run_main({"url": "--help"})
        self.assertEqual(reply, {"action": "keep"})
        run.assert_not_called()
        popen.assert_not_called()

    def test_missing_url_is_kept(self):
        reply, _, popen = self.run_main({})
        self.assertEqual(reply, {"action": "keep"})
        popen.assert_not_called()

    def test_microsoft_link_is_opened(self):
        with mock.patch.object(host, "decide", return_value=("open", "https://x.sharepoint.com/a")):
            reply, _, popen = self.run_main({"url": "https://x.sharepoint.com/a"})
        self.assertEqual(reply, {"action": "opened"})
        self.assertEqual(popen.call_args[0][0][1:], ["open-url", "https://x.sharepoint.com/a"])

    def test_app_link_is_launched(self):
        with mock.patch.object(host, "decide", return_value=("launch", "word")):
            reply, run, popen = self.run_main({"url": "https://www.office.com/launch/word?x=1"})
        self.assertEqual(reply, {"action": "opened"})
        self.assertEqual(popen.call_args[0][0][1:], ["launch", "word"])
        self.assertEqual(run.call_args[0][0][1:3], ["ev", "LINK"])

    def test_bad_app_id_from_the_config_is_not_launched(self):
        with mock.patch.object(host, "decide", return_value=("launch", "--evil")):
            reply, run, popen = self.run_main({"url": "https://www.office.com/x"})
        self.assertEqual(reply, {"action": "keep"})
        popen.assert_not_called()

    def test_short_read_returns_none(self):
        with mock.patch.object(sys, "stdin", mock.Mock(buffer=io.BytesIO(b"ab"))):
            self.assertIsNone(host.read_msg())


class Icons(unittest.TestCase):
    def test_size_of(self):
        self.assertEqual(icons.size_of("192x192"), 192)
        self.assertEqual(icons.size_of("48x48 96x96"), 48)
        self.assertEqual(icons.size_of("any"), 10_000)
        self.assertEqual(icons.size_of(""), 0)

    def test_size_of_is_fast_on_hostile_input(self):
        import time
        start = time.perf_counter()
        icons.size_of("1" * 200_000)
        self.assertLess(time.perf_counter() - start, 1.0)

    def test_is_svg(self):
        self.assertTrue(icons.is_svg(b"  <svg xmlns='x'></svg>"))
        self.assertTrue(icons.is_svg(b"<?xml version='1.0'?><svg/>"))
        self.assertFalse(icons.is_svg(b"\x89PNG\r\n"))

    def test_icon_candidates_prefers_svg(self):
        html = ('<link rel="icon" href="/a.png" sizes="32x32">'
                '<link rel="icon" href="/b.svg">')
        found = icons.icon_candidates("https://example.com/app", html)
        self.assertEqual(found[0], "https://example.com/b.svg")
        self.assertIn("https://example.com/favicon.ico", found)

    def test_save_image_writes_svg(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / "word"
            self.assertEqual(icons.save_image(b"<svg/>", dest), "svg")
            self.assertTrue(dest.with_suffix(".svg").exists())

    def test_main_skips_ids_that_would_leave_the_icon_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "icons"
            lines = "../evil|site|https://example.com\nsub/dir|site|https://example.com\n"
            with mock.patch.object(sys, "argv", ["msol-icons.py", str(out)]), \
                    mock.patch.object(sys, "stdin", io.StringIO(lines)), \
                    mock.patch.object(icons, "get_icon") as get_icon, \
                    mock.patch("builtins.print"):
                self.assertEqual(icons.main(), 0)
            get_icon.assert_not_called()
            self.assertEqual(list(Path(tmp).iterdir()), [out])

    def test_main_fetches_valid_ids_and_keeps_existing_icons(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "excel.svg").write_text("<svg/>")
            lines = "word|site|https://example.com\nexcel|site|https://example.com\nshort|x\n"
            with mock.patch.object(sys, "argv", ["msol-icons.py", str(out)]), \
                    mock.patch.object(sys, "stdin", io.StringIO(lines)), \
                    mock.patch.dict("os.environ", {}, clear=False), \
                    mock.patch.object(icons, "get_icon", return_value="ok") as get_icon, \
                    mock.patch("builtins.print"):
                icons.os.environ.pop("MSOL_REFRESH", None)
                self.assertEqual(icons.main(), 0)
            self.assertEqual(get_icon.call_count, 1)
            self.assertEqual(get_icon.call_args[0][0], "word")


if __name__ == "__main__":
    unittest.main()
