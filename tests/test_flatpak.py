"""Tests for what msol-launcher.py and msol-watch.py do differently in the msol Flatpak."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtWidgets import QApplication, QGroupBox
except ImportError:   # PyQt6 is optional for the rest of the tests
    QApplication = None

ROOT = Path(__file__).resolve().parent.parent


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, ROOT / file)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module      # @dataclass looks the module up here
    spec.loader.exec_module(module)
    return module


watch = load("msol_watch_flatpak", "msol-watch.py")
launcher = load("msol_launcher_flatpak", "msol-launcher.py") if QApplication else None
APP = "io.github.LemcheNET.msol"


class Watcher(unittest.TestCase):
    def test_engine_of_a_process(self):
        self.assertEqual(watch.engine_of("/home/u/msedge --x"), "private")
        with mock.patch.dict(os.environ, {"FLATPAK_ID": APP}):
            self.assertEqual(watch.engine_of("/app/extra/msedge --x"), "bundled")
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(watch.engine_of("/app/extra/msedge --x"), "flatpak")

    def test_qdbus_uses_the_name_that_exists(self):
        with mock.patch.object(watch.shutil, "which", side_effect=lambda b: b == "qdbus"), \
                mock.patch.object(watch.subprocess, "run", return_value=mock.Mock(stdout="ok\n")) as run:
            self.assertEqual(watch.qdbus("/x"), "ok")
        self.assertEqual(run.call_args[0][0][0], "qdbus")


@unittest.skipIf(launcher is None, "PyQt6 is not installed")
class Launcher(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_qdbus_name(self):
        with mock.patch.object(launcher.shutil, "which", side_effect=lambda b: b == "qdbus"):
            self.assertEqual(launcher.qdbus_bin(), "qdbus")

    def close_script(self, flatpak):
        seen = []

        def run(cmd, **_):
            if "org.kde.kwin.Scripting.loadScript" in cmd:
                seen.append(Path(cmd[-2]).read_text())
            return mock.Mock(stdout="1")

        with tempfile.TemporaryDirectory() as state, \
                mock.patch.object(launcher, "STATE", Path(state)), \
                mock.patch.object(launcher, "IN_FLATPAK", flatpak), \
                mock.patch.object(launcher.subprocess, "run", side_effect=run):
            launcher.close_edge_windows([123])
            self.assertEqual(list(Path(state).iterdir()), [])
        return seen[0]

    def test_close_by_process_id_on_the_host(self):
        self.assertIn("[123].indexOf(w.pid)", self.close_script(""))

    def test_close_by_window_id_in_the_flatpak(self):
        script = self.close_script(APP)
        self.assertIn("msedge-", script)
        self.assertNotIn("123", script)

    def test_offline_dialog_has_no_onedrive_sync(self):
        with mock.patch.object(launcher, "IN_FLATPAK", APP), \
                mock.patch.object(launcher, "sync_status", return_value={}), \
                mock.patch.object(launcher, "connectivity", return_value="online"):
            dialog = launcher.OfflineDialog()
        self.addCleanup(dialog.deleteLater)
        hidden = [box.title() for box in dialog.findChildren(QGroupBox) if box.isHidden()]
        self.assertEqual(hidden, ["Your OneDrive files"])

    def test_bundled_edge_shows_no_warning(self):
        window = mock.Mock()
        with mock.patch.object(launcher, "edge_engine", return_value={"engine": "bundled"}):
            launcher.Launcher.edge_check(window, ask=True)
        window.warning.hide.assert_called_once()

    def test_first_start_looks_for_entries_on_the_host(self):
        for flatpak, expected in ((APP, 0), ("", 1)):
            with tempfile.TemporaryDirectory() as home:
                entries = Path(home) / ".local/share/applications"
                entries.mkdir(parents=True)
                (entries / "msol-signin.desktop").touch()
                env = {"HOME": home, "XDG_DATA_HOME": f"{home}/sandbox"}
                with mock.patch.dict(os.environ, env), \
                        mock.patch.object(launcher, "IN_FLATPAK", flatpak), \
                        mock.patch.object(launcher, "run_msol") as run, \
                        mock.patch.object(launcher.Launcher, "refresh"), \
                        mock.patch.object(launcher.QTimer, "singleShot"):
                    window = launcher.Launcher()
                self.addCleanup(window.deleteLater)
                self.assertEqual(run.call_count, expected)

    def test_window_is_tied_to_the_flatpak_entry(self):
        with mock.patch.object(launcher, "IN_FLATPAK", APP), \
                mock.patch.object(launcher, "QApplication") as app, \
                mock.patch.object(launcher, "msol_icon"), \
                mock.patch.object(launcher, "Launcher"), \
                mock.patch.object(launcher.subprocess, "Popen"), \
                mock.patch.object(launcher.sys, "argv", ["msol-launcher"]):
            app.return_value.exec.return_value = 0
            self.assertEqual(launcher.main(), 0)
        app.return_value.setDesktopFileName.assert_called_once_with(APP)


if __name__ == "__main__":
    unittest.main()
