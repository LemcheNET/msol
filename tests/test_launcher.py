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


FRESH = {"client": "missing", "signed-in": "no", "folder": "/home/u/OneDrive", "only": "all",
         "synced": "no", "mode": "manual", "service": "missing", "gui": "missing"}
READY = {**FRESH, "client": "v2.5.12", "signed-in": "yes", "service": "stopped"}


@unittest.skipIf(launcher is None, "PyQt6 is not installed")
class Helpers(unittest.TestCase):
    def test_valid_response(self):
        ok = "https://login.microsoftonline.com/common/oauth2/nativeclient?code=M.abc&state=1"
        self.assertTrue(launcher.valid_response(ok))
        for bad in ("", "https://login.microsoftonline.com/common/oauth2/nativeclient?error=x",
                    "https://evil.example/common/oauth2/nativeclient?code=1", ok + " more"):
            self.assertFalse(launcher.valid_response(bad), bad)

    def test_connectivity(self):
        for out, want in (("full\n", "online"), ("none\n", "offline"), ("limited\n", "unknown")):
            with mock.patch.object(launcher.subprocess, "run", return_value=mock.Mock(stdout=out)):
                self.assertEqual(launcher.connectivity(), want)
        with mock.patch.object(launcher.subprocess, "run", side_effect=FileNotFoundError):
            self.assertEqual(launcher.connectivity(), "unknown")

    def test_sync_status_parses_key_value_lines(self):
        out = "client:    v2.5.12\nfolder:    /home/u/One Drive\nonly:      /Documents/,/Work/\n"
        with mock.patch.object(launcher.subprocess, "run", return_value=mock.Mock(stdout=out)):
            s = launcher.sync_status()
        self.assertEqual(s, {"client": "v2.5.12", "folder": "/home/u/One Drive", "only": "/Documents/,/Work/"})


class OneDriveSetup(QtCase):
    def make(self, status):
        with mock.patch.object(launcher, "sync_status", return_value=dict(status)):
            dlg = launcher.OneDriveSetupDialog()
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_starts_at_the_first_open_step(self):
        self.assertEqual(self.make(FRESH).stack.currentIndex(), launcher.OneDriveSetupDialog.CLIENT)
        self.assertEqual(self.make({**FRESH, "client": "v1"}).stack.currentIndex(),
                         launcher.OneDriveSetupDialog.SIGNIN)
        self.assertEqual(self.make(READY).stack.currentIndex(), launcher.OneDriveSetupDialog.WHAT)

    def test_install_runs_install_client_and_moves_on(self):
        dlg = self.make(FRESH)
        with mock.patch.object(dlg, "_run", return_value=0) as run, \
                mock.patch.object(launcher, "sync_status", return_value={**FRESH, "client": "v1"}):
            dlg._install_client()
        self.assertEqual(run.call_args[0][0], ["sync", "install-client", "--yes"])
        self.assertEqual(dlg.stack.currentIndex(), dlg.SIGNIN)

    def test_failed_install_stays(self):
        dlg = self.make(FRESH)
        with mock.patch.object(dlg, "_run", return_value=1):
            dlg._install_client()
        self.assertEqual(dlg.stack.currentIndex(), dlg.CLIENT)
        self.assertIn("could not be installed", dlg.client_text.text())

    def test_sign_in_shows_the_page_and_sends_the_response(self):
        dlg = self.make({**FRESH, "client": "v1"})
        with mock.patch.object(launcher.QProcess, "start") as start, mock.patch.object(launcher, "run_msol") as run:
            dlg._signin_button()
            args = start.call_args[0][1]
            self.assertEqual(args[:3], ["sync", "signin", "--files"])
            Path(args[3]).write_text("https://login.microsoftonline.com/authorize?x\n")
            dlg._poll_signin()
        run.assert_called_once_with("signin", "--browser", "https://login.microsoftonline.com/authorize?x")
        self.assertFalse(dlg.signin_btn.isEnabled())
        dlg.response.setText("https://login.microsoftonline.com/common/oauth2/nativeclient?code=abc")
        self.assertTrue(dlg.signin_btn.isEnabled())
        dlg._signin_button()
        self.assertEqual(Path(args[4]).read_text().strip(), dlg.response.text())
        with mock.patch.object(launcher, "sync_status", return_value=READY), \
                mock.patch.object(launcher.subprocess, "run"):
            dlg._signin_finished(0)
        self.assertEqual(dlg.stack.currentIndex(), dlg.WHAT)
        self.assertFalse(Path(args[3]).parent.exists())     # temporary files removed

    def test_failed_sign_in_offers_a_retry(self):
        dlg = self.make({**FRESH, "client": "v1"})
        with mock.patch.object(launcher.QProcess, "start"):
            dlg._signin_button()
        with mock.patch.object(launcher, "sync_status", return_value={**FRESH, "client": "v1"}):
            dlg._signin_finished(1)
        self.assertEqual(dlg.stack.currentIndex(), dlg.SIGNIN)
        self.assertIn("didn't finish", dlg.signin_note.text())
        self.assertEqual(dlg.signin_btn.text(), "Start sign-in")

    def test_what_saves_folder_and_folders(self):
        dlg = self.make(READY)
        dlg.folder.setText("/data/OneDrive")
        dlg.some_folders.setChecked(True)
        dlg.only.setPlainText("Documents\n\n Work \n")
        with mock.patch.object(dlg, "_run", return_value=0) as run, \
                mock.patch.object(launcher, "sync_status", return_value=READY):
            dlg._save_what()
        self.assertEqual([c[0][0] for c in run.call_args_list],
                         [["sync", "folder", "/data/OneDrive"], ["sync", "folders", "Documents", "Work"]])
        self.assertEqual(dlg.stack.currentIndex(), dlg.MODE)

    def test_what_is_read_only_after_the_first_sync(self):
        dlg = self.make({**READY, "synced": "yes"})
        self.assertFalse(dlg.folder.isEnabled())
        with mock.patch.object(dlg, "_run") as run:
            dlg._save_what()
        run.assert_not_called()

    def test_gui_mode_installs_onedrivegui_first(self):
        dlg = self.make(READY)
        with mock.patch.object(launcher, "sync_status", return_value=READY):
            dlg._go(dlg.MODE)
        dlg.mode_gui.setChecked(True)
        with mock.patch.object(dlg, "_run", return_value=0) as run, \
                mock.patch.object(launcher, "sync_status", return_value={**READY, "mode": "gui"}):
            dlg._save_mode()
        self.assertEqual([c[0][0] for c in run.call_args_list], [["sync", "gui-install"], ["sync", "mode", "gui"]])
        self.assertEqual(dlg.stack.currentIndex(), dlg.DONE)

    def test_service_mode_off_without_a_service(self):
        status = {**READY, "service": "missing"}
        dlg = self.make(status)
        with mock.patch.object(launcher, "sync_status", return_value=status):
            dlg._go(dlg.MODE)
        self.assertFalse(dlg.mode_service.isEnabled())
        self.assertTrue(dlg.mode_manual.isChecked())


class Offline(QtCase):
    def make(self, status, net="online"):
        with mock.patch.object(launcher, "sync_status", return_value=status), \
                mock.patch.object(launcher, "connectivity", return_value=net):
            dlg = launcher.OfflineDialog()
        self.addCleanup(dlg.deleteLater)
        return dlg

    def test_not_set_up(self):
        dlg = self.make(FRESH, "offline")
        self.assertIn("offline", dlg.net.text())
        self.assertIn("Not synced", dlg.files_text.text())
        self.assertEqual(dlg.setup_btn.text(), "Set up OneDrive sync…")
        self.assertTrue(dlg.open_btn.isHidden())

    def test_set_up(self):
        dlg = self.make({**READY, "mode": "service", "gui": "2.4.0", "folder": "/"})
        self.assertIn("in the background", dlg.files_text.text())
        self.assertEqual(dlg.setup_btn.text(), "Change OneDrive sync…")
        self.assertFalse(dlg.open_btn.isHidden())
        self.assertFalse(dlg.gui_btn.isHidden())


if __name__ == "__main__":
    unittest.main()
