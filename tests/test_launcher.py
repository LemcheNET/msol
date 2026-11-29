"""Offscreen Qt tests for the Edge install/update dialog and banner in msol-launcher.py."""
import importlib.util
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PyQt6.QtCore import QByteArray
    from PyQt6.QtWidgets import QApplication, QMessageBox
except ImportError:   # PyQt6 is optional for the rest of the tests
    QApplication = None

ROOT = Path(__file__).resolve().parent.parent
launcher = None
if QApplication is not None:
    spec = importlib.util.spec_from_file_location("msol_launcher", ROOT / "msol-launcher.py")
    launcher = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = launcher     # @dataclass looks the module up here
    spec.loader.exec_module(launcher)


@unittest.skipIf(launcher is None, "PyQt6 is not installed")
class QtCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])


class EdgeInstallDialog(QtCase):
    def make(self, update=False):
        with mock.patch.object(launcher.QProcess, "start") as start:
            dlg = launcher.EdgeInstallDialog(None, update)
        self.addCleanup(dlg.deleteLater)
        return dlg, start

    def feed(self, dlg, text):
        with mock.patch.object(launcher.QProcess, "readAllStandardOutput",
                               return_value=QByteArray(text.encode())):
            dlg._read()

    def test_install_runs_edge_install(self):
        dlg, start = self.make()
        self.assertEqual(start.call_args[0][1], ["edge-install"])
        self.assertEqual(dlg.windowTitle(), "Install msol's Edge")
        self.assertFalse(dlg.is_update)
        self.assertIsNone(dlg.ok)

    def test_update_runs_edge_update(self):
        dlg, start = self.make(update=True)
        self.assertEqual(start.call_args[0][1], ["edge-update"])
        self.assertEqual(dlg.windowTitle(), "Update msol's Edge")
        self.assertTrue(dlg.is_update)

    def test_progress_line_sets_the_bar(self):
        dlg, _ = self.make()
        self.feed(dlg, "######## 42,5%")
        self.assertEqual((dlg.bar.maximum(), dlg.bar.value()), (100, 42))

    def test_text_after_the_download_goes_back_to_busy(self):
        dlg, _ = self.make()
        self.feed(dlg, "###### 100%\r")
        self.assertEqual(dlg.bar.maximum(), 100)
        self.feed(dlg, "msol: checking the signature\n")
        self.assertEqual(dlg.bar.maximum(), 0)
        self.assertEqual(dlg.detail.text(), "msol: checking the signature")

    def test_failed_install_shows_the_error(self):
        dlg, _ = self.make()
        dlg.output = "curl: (6) Could not resolve host\n"
        dlg._finished(1, None)
        self.assertFalse(dlg.ok)
        self.assertIn("could not be installed", dlg.label.text())
        self.assertIn("Could not resolve host", dlg.detail.text())

    def test_failed_update_says_updated(self):
        dlg, _ = self.make(update=True)
        dlg._finished(1, None)
        self.assertIn("could not be updated", dlg.label.text())
        self.assertEqual(dlg.detail.text(), "Unknown error")

    def finish_ok(self, update, running):
        dlg, _ = self.make(update=update)
        with mock.patch.object(launcher.subprocess, "run") as run, \
                mock.patch.object(launcher, "edge_pids", return_value=[123] if running else []):
            dlg._finished(0, None)
        run.assert_called_once()
        return dlg

    def test_successful_install(self):
        dlg = self.finish_ok(update=False, running=False)
        self.assertTrue(dlg.ok)
        self.assertIn("is installed", dlg.label.text())
        self.assertNotIn("Close all Microsoft app windows", dlg.detail.text())

    def test_successful_update_with_running_windows(self):
        dlg = self.finish_ok(update=True, running=True)
        self.assertIn("up to date", dlg.label.text())
        self.assertIn("Close all Microsoft app windows", dlg.detail.text())

    def test_button_accepts_on_success_and_rejects_on_failure(self):
        dlg, _ = self.make()
        dlg.ok = True
        with mock.patch.object(dlg, "accept") as accept:
            dlg._button()
        accept.assert_called_once()
        dlg.ok = False
        with mock.patch.object(dlg, "reject") as reject:
            dlg._button()
        reject.assert_called_once()


class EdgeBanner(QtCase):
    """edge_check() and install_edge() use a few widgets of the launcher; stub the rest."""

    def stub(self):
        return mock.Mock(edge_update_pending=False)

    def check(self, engine, ask=False, answer=None):
        me = self.stub()
        with mock.patch.object(launcher, "edge_engine", return_value=engine), \
                mock.patch.object(launcher.QMessageBox, "question", return_value=answer) as question:
            launcher.Launcher.edge_check(me, ask)
        return me, question

    def test_up_to_date_private_edge_hides_the_banner(self):
        me, _ = self.check({"engine": "private", "update": "none"})
        me.warning.hide.assert_called_once()
        me.warning.show.assert_not_called()

    def test_newer_edge_shows_the_update_banner(self):
        me, _ = self.check({"engine": "private", "update": "available", "latest": "150.0"})
        self.assertTrue(me.edge_update_pending)
        self.assertIn("150.0", me.warning_text.setText.call_args[0][0])
        me.install_edge_btn.setText.assert_called_with("Update Edge…")
        me.warning.show.assert_called_once()

    def test_flatpak_by_choice_shows_a_warning_without_install_button(self):
        me, question = self.check({"engine": "flatpak", "setting": "flatpak"}, ask=True)
        self.assertFalse(me.edge_update_pending)
        me.install_edge_btn.setText.assert_called_with("Install msol's Edge…")
        me.install_edge_btn.setVisible.assert_called_with(False)
        question.assert_not_called()

    def test_missing_edge_asks_and_installs_on_yes(self):
        me, question = self.check({"engine": "flatpak", "setting": "auto"}, ask=True,
                                  answer=QMessageBox.StandardButton.Yes)
        question.assert_called_once()
        me.install_edge.assert_called_once_with(False)

    def test_missing_edge_does_not_install_on_no(self):
        me, _ = self.check({"engine": "flatpak", "setting": "auto"}, ask=True,
                           answer=QMessageBox.StandardButton.No)
        me.install_edge.assert_not_called()

    def test_missing_edge_without_ask_only_warns(self):
        me, question = self.check({"engine": "flatpak", "setting": "auto"})
        question.assert_not_called()
        me.warning.show.assert_called_once()

    def test_install_edge_refreshes_after_success(self):
        me = self.stub()
        with mock.patch.object(launcher, "EdgeInstallDialog") as dialog:
            dialog.return_value.exec.return_value = 1
            launcher.Launcher.install_edge(me, True)
        dialog.assert_called_once_with(me, True)
        me.edge_check.assert_called_once()
        me.build_tiles.assert_called_once()
        me.refresh.assert_called_once()

    def test_install_edge_does_nothing_when_cancelled(self):
        me = self.stub()
        with mock.patch.object(launcher, "EdgeInstallDialog") as dialog:
            dialog.return_value.exec.return_value = 0
            launcher.Launcher.install_edge(me)
        me.edge_check.assert_not_called()


if __name__ == "__main__":
    unittest.main()
