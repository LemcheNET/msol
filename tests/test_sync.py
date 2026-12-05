"""Tests for `msol offline`, the offline notice at launch, and `msol sync` (bash, run in a temporary home).

Fake `onedrive`, `kdialog`, `xdg-open` and Edge programs record what msol runs.
"""
import os
import stat
import subprocess
import tempfile
import textwrap
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MSOL = ROOT / "msol"

FAKE_ONEDRIVE = r"""#!/bin/bash
# Fake OneDrive client: --version, and --auth-files <url>:<response> like the real one.
echo "onedrive $*" >> "$HOME/calls"
case "$1" in
  --version) echo "onedrive v9.9.9"; exit 0 ;;
  --auth-files)
    url="${2%%:*}" resp="${2#*:}"
    echo "https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=x" > "$url"
    for _ in $(seq 100); do [[ -f "$resp" ]] && break; sleep 0.1; done
    grep -q 'nativeclient?code=' "$resp" || exit 1
    mkdir -p "$HOME/.config/onedrive"; echo token > "$HOME/.config/onedrive/refresh_token"; exit 0 ;;
esac
"""

RECORDER = """#!/bin/bash
echo "{name} $*" >> "$HOME/calls"
exit "${{FAKE_{var}_RC:-0}}"
"""


def write_exe(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class MsolCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)
        bin_ = self.home / "bin"
        write_exe(bin_ / "onedrive", FAKE_ONEDRIVE)
        for name in ("kdialog", "xdg-open", "notify-send", "systemctl", "nmcli"):
            write_exe(bin_ / name, RECORDER.format(name=name, var=name.replace("-", "_").upper()))
        write_exe(self.home / "edge/current/opt/microsoft/msedge/msedge",
                  '#!/bin/bash\necho "edge $*" >> "$HOME/calls"\n')
        self.env = {
            "HOME": str(self.home), "PATH": f"{bin_}:/usr/bin:/bin",
            "MSOL_LOGGING": "off", "MSOL_LINKS": "off", "MSOL_EDGE_UPDATE_CHECK": "off",
            "MSOL_ENGINE": "private", "MSOL_EDGE_DIR": str(self.home / "edge"),
            "MSOL_DESKTOP_DIR": str(self.home / "applications"), "LANG": "C.UTF-8",
        }

    def msol(self, *args, env=None, **kw):
        return subprocess.run([str(MSOL), *args], env={**self.env, **(env or {})}, capture_output=True,
                              text=True, stdin=subprocess.DEVNULL, timeout=30, **kw)

    def calls(self) -> list[str]:
        f = self.home / "calls"
        return f.read_text().splitlines() if f.exists() else []

    @property
    def od_conf(self) -> Path:
        return self.home / ".config/onedrive"


class OfflineLaunch(MsolCase):
    def launch(self, app, **env):
        return self.msol("launch", app, env={"MSOL_NET": "offline", "WAYLAND_DISPLAY": "wayland-0", **env})

    def edge_calls(self):
        return [c for c in self.calls() if c.startswith("edge ")]

    def test_online_opens_without_a_notice(self):
        self.assertEqual(self.msol("launch", "word", env={"MSOL_NET": "online"}).returncode, 0)
        self.assertFalse([c for c in self.calls() if c.startswith("kdialog")])
        self.assertIn("--app=https://www.office.com/launch/word", self.edge_calls()[0])

    def test_outlook_opens_offline_without_a_notice(self):
        self.launch("outlook")
        self.assertFalse([c for c in self.calls() if c.startswith("kdialog")])
        self.assertEqual(len(self.edge_calls()), 1)

    def test_cancel_leaves_the_app_closed(self):
        r = self.launch("word", FAKE_KDIALOG_RC="1")   # no synced folder: continue/cancel; 1 = cancel
        self.assertEqual(r.returncode, 0)
        self.assertIn("--warningcontinuecancel", self.calls()[0])
        self.assertFalse(self.edge_calls())

    def test_open_anyway(self):
        self.launch("word", FAKE_KDIALOG_RC="0")
        self.assertEqual(len(self.edge_calls()), 1)

    def test_synced_folder_is_offered(self):
        (self.home / "OneDrive").mkdir()
        self.launch("excel", FAKE_KDIALOG_RC="0")      # yes = open the folder
        self.assertIn("--warningyesnocancel", self.calls()[0])
        for _ in range(20):                             # xdg-open runs in the background
            if any(c.startswith("xdg-open") for c in self.calls()):
                break
            time.sleep(0.1)
        self.assertIn(f"xdg-open {self.home}/OneDrive", self.calls())
        self.assertFalse(self.edge_calls())

    def test_synced_folder_no_opens_the_app_anyway(self):
        (self.home / "OneDrive").mkdir()
        self.launch("excel", FAKE_KDIALOG_RC="1")
        self.assertEqual(len(self.edge_calls()), 1)

    def test_check_can_be_turned_off(self):
        self.launch("word", MSOL_OFFLINE_CHECK="off")
        self.assertFalse([c for c in self.calls() if c.startswith("kdialog")])
        self.assertEqual(len(self.edge_calls()), 1)

    def test_hidden_start_skips_the_check(self):
        self.msol("launch", "teams", "--hidden", env={"MSOL_NET": "offline", "WAYLAND_DISPLAY": "w"})
        self.assertFalse([c for c in self.calls() if c.startswith("kdialog")])

    def test_without_a_desktop_it_notifies_and_opens(self):
        env = {**self.env, "MSOL_NET": "offline"}
        env.pop("WAYLAND_DISPLAY", None)
        subprocess.run([str(MSOL), "launch", "word"], env=env, stdin=subprocess.DEVNULL, capture_output=True)
        self.assertTrue(any(c.startswith("notify-send") for c in self.calls()))
        self.assertEqual(len(self.edge_calls()), 1)

    def test_connectivity_from_networkmanager(self):
        env = {"WAYLAND_DISPLAY": "w", "FAKE_KDIALOG_RC": "1"}
        write_exe(self.home / "bin/nmcli", "#!/bin/bash\necho none\n")
        self.msol("launch", "word", env=env)
        self.assertTrue(any(c.startswith("kdialog") for c in self.calls()))


class OfflineStatus(MsolCase):
    def test_not_synced(self):
        out = self.msol("offline", env={"MSOL_NET": "offline"}).stdout
        self.assertIn("Network: offline", out)
        self.assertIn("General → Offline", out)
        self.assertIn("msol sync setup", out)

    def test_synced(self):
        self.od_conf.mkdir(parents=True)
        (self.od_conf / "refresh_token").write_text("t")
        out = self.msol("offline", env={"MSOL_NET": "online"}).stdout
        self.assertIn(f"synced to {self.home}/OneDrive", out)

    def test_unknown_subcommand(self):
        self.assertEqual(self.msol("offline", "bogus").returncode, 1)


class SyncSettings(MsolCase):
    def status(self) -> dict:
        out = self.msol("sync", "status").stdout
        return {k.strip(): v.strip() for k, _, v in (line.partition(":") for line in out.splitlines())}

    def test_fresh_status(self):
        s = self.status()
        self.assertEqual(s["client"], "v9.9.9")
        self.assertEqual((s["signed-in"], s["synced"], s["only"], s["gui"]), ("no", "no", "all", "missing"))
        self.assertEqual(s["folder"], f"{self.home}/OneDrive")

    def test_folder_is_written_to_the_client_config_keeping_other_options(self):
        self.od_conf.mkdir(parents=True)
        (self.od_conf / "config").write_text('# mine\nmonitor_interval = "300"\nsync_dir = "~/Old"\n')
        r = self.msol("sync", "folder", "~/Cloud/OD/")
        self.assertEqual(r.stdout.strip(), f"{self.home}/Cloud/OD")
        text = (self.od_conf / "config").read_text()
        self.assertIn('monitor_interval = "300"', text)
        self.assertIn(f'sync_dir = "{self.home}/Cloud/OD"', text)
        self.assertNotIn("~/Old", text)
        self.assertEqual(self.status()["folder"], f"{self.home}/Cloud/OD")

    def test_folder_refuses_quotes(self):
        r = self.msol("sync", "folder", '/tmp/a"b')
        self.assertEqual(r.returncode, 1)

    def test_folder_and_folders_refuse_after_the_first_sync(self):
        self.od_conf.mkdir(parents=True)
        (self.od_conf / "items.sqlite3").write_text("")
        self.assertIn("resync", self.msol("sync", "folder", "/tmp/x").stderr)
        self.assertIn("resync", self.msol("sync", "folders", "Documents").stderr)
        self.assertEqual(self.msol("sync", "folder", f"{self.home}/OneDrive").returncode, 0)  # unchanged: fine

    def test_folders(self):
        r = self.msol("sync", "folders", " Documents ", "/Work/Projects/", "")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ["/Documents/", "/Work/Projects/"])
        self.assertEqual(self.status()["only"], "/Documents/,/Work/Projects/")
        self.msol("sync", "folders", "all")
        self.assertFalse((self.od_conf / "sync_list").exists())
        self.assertEqual(self.status()["only"], "all")

    def test_folders_refuses_exclusions(self):
        self.assertEqual(self.msol("sync", "folders", "!Temp").returncode, 1)

    def test_mode_manual_turns_off_service_and_gui_autostart(self):
        auto = self.home / ".config/autostart/msol-onedrivegui.desktop"
        auto.parent.mkdir(parents=True)
        auto.write_text("x")
        self.assertEqual(self.msol("sync", "mode", "manual").returncode, 0)
        self.assertFalse(auto.exists())
        self.assertIn("systemctl --user disable --now onedrive.service", self.calls())

    def test_mode_service_needs_a_sign_in(self):
        self.assertIn("sign in first", self.msol("sync", "mode", "service").stderr)

    def test_mode_service(self):
        self.od_conf.mkdir(parents=True)
        (self.od_conf / "refresh_token").write_text("t")
        r = self.msol("sync", "mode", "service")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("systemctl --user enable --now onedrive.service", self.calls())

    def test_mode_gui_needs_onedrivegui(self):
        self.assertIn("gui-install", self.msol("sync", "mode", "gui").stderr)

    def test_setup_and_signin_need_a_terminal(self):
        self.assertIn("terminal", self.msol("sync", "setup").stderr)
        self.assertIn("terminal", self.msol("sync", "signin").stderr)

    def test_install_client_when_installed(self):
        self.assertIn("already installed", self.msol("sync", "install-client").stdout)


class SyncSignInFiles(MsolCase):
    """The launcher's sign-in: `msol sync signin --files <url> <response>`."""

    def test_sign_in_through_files(self):
        url, resp = self.home / "url", self.home / "response"
        proc = subprocess.Popen([str(MSOL), "sync", "signin", "--files", str(url), str(resp)], env=self.env,
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        for _ in range(50):
            if url.exists() and url.stat().st_size:
                break
            time.sleep(0.1)
        self.assertIn("authorize", url.read_text())
        resp.write_text("https://login.microsoftonline.com/common/oauth2/nativeclient?code=abc\n")
        out, _ = proc.communicate(timeout=20)
        self.assertEqual(proc.returncode, 0, out)
        self.assertTrue((self.od_conf / "refresh_token").exists())
        self.assertIn("--display-quota", self.calls()[-1])

    def test_signin_page_opens_only_microsoft_addresses(self):
        page = self.home / "url"
        page.write_text("https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=x\n")
        self.assertEqual(self.msol("sync", "signin-page", str(page)).returncode, 0)
        edge = [c for c in self.calls() if c.startswith("edge ")]
        self.assertTrue(edge[0].endswith(" https://login.microsoftonline.com/common/oauth2/v2.0/authorize?client_id=x"))
        for bad in ("--remote-debugging-port=9222", "https://evil.example/x", "https://login.microsoftonline.com/a b"):
            page.write_text(bad + "\n")
            (self.home / "calls").unlink(missing_ok=True)
            self.assertEqual(self.msol("sync", "signin-page", str(page)).returncode, 1, bad)
            self.assertFalse([c for c in self.calls() if c.startswith("edge")], bad)

    def test_rejects_colons_in_file_names(self):
        self.assertEqual(self.msol("sync", "signin", "--files", "/tmp/a:b", "/tmp/c").returncode, 1)


class ObsDist(unittest.TestCase):
    """obs_dist maps /etc/os-release to the client's repository folder."""

    def dist(self, os_release: str) -> str:
        with tempfile.NamedTemporaryFile("w", suffix=".os-release", delete=False) as f:
            f.write(textwrap.dedent(os_release))
        self.addCleanup(os.unlink, f.name)
        script = f'source <(sed -n "/^obs_dist() (/,/^)/p" "{MSOL}"); obs_dist'
        return subprocess.run(["bash", "-c", script], env={"MSOL_OS_RELEASE": f.name, "PATH": "/usr/bin:/bin"},
                              capture_output=True, text=True).stdout.strip()

    def test_ubuntu_and_debian(self):
        self.assertEqual(self.dist('ID=ubuntu\nVERSION_ID="24.04"\n'), "xUbuntu_24.04")
        self.assertEqual(self.dist('ID=debian\nVERSION_ID="13"\n'), "Debian_13")
        self.assertEqual(self.dist("ID=debian\n"), "Debian_Testing")

    def test_ubuntu_based(self):
        self.assertEqual(self.dist('ID=linuxmint\nID_LIKE="ubuntu debian"\nVERSION_ID="22"\nUBUNTU_CODENAME=noble\n'),
                         "xUbuntu_24.04")
        self.assertEqual(self.dist('ID=neon\nID_LIKE="ubuntu debian"\nVERSION_ID="24.04"\n'), "xUbuntu_24.04")

    def test_unknown(self):
        self.assertEqual(self.dist("ID=fedora\nVERSION_ID=41\n"), "")


if __name__ == "__main__":
    unittest.main()
