#!/usr/bin/env python3
"""Opens a local Office file in Word, Excel or PowerPoint for the web.

Office for the web only edits files stored in OneDrive or SharePoint, so a file
on this computer has to be copied there first. `msol open <file>` (and the
"Microsoft 365 for the web" entry in a file manager's "Open with" menu) asks how:

- Upload automatically: msol puts a copy in your OneDrive through Microsoft
  Graph and opens it. Needs a Graph client id (MSOL_GRAPH_CLIENT_ID, see the
  README) and, once, your consent in the sign-in window.
- Upload it yourself: msol opens the OneDrive window and shows the file in the
  file manager, so you can drag it in. Needs nothing set up.
- Open on this computer: the file's usual app (e.g. LibreOffice).

The copy in OneDrive is what gets edited; the file on this computer stays as it was.
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

HERE = Path(__file__).resolve().parent
MSOL = HERE / "msol"

# Extension -> the msol app (apps.conf id) whose web version edits it.
EXT_APP = {
    ".docx": "word", ".doc": "word", ".docm": "word", ".odt": "word",
    ".xlsx": "excel", ".xls": "excel", ".xlsm": "excel", ".xlsb": "excel", ".ods": "excel",
    ".pptx": "powerpoint", ".ppt": "powerpoint", ".pptm": "powerpoint", ".ppsx": "powerpoint",
    ".odp": "powerpoint",
}
APP_NAMES = {"word": "Word", "excel": "Excel", "powerpoint": "PowerPoint"}
APP_ICONS = {"word": "x-office-document", "excel": "x-office-spreadsheet",
             "powerpoint": "x-office-presentation"}

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = "Files.ReadWrite offline_access"
SIMPLE_UPLOAD_MAX = 4 * 1024 * 1024        # larger files go through an upload session
CHUNK = 320 * 1024 * 32                    # 10 MiB; Graph wants multiples of 320 KiB
TOKEN_FILE = Path(os.environ.get("MSOL_GRAPH_TOKEN_FILE",
                                 Path.home() / ".local/share/msol/graph/token.json"))


def app_for(path: Path) -> str | None:
    return EXT_APP.get(path.suffix.lower())


def local_path(arg: str) -> Path:
    """A path or file:// URL from the command line, as an absolute path."""
    if arg.startswith("file://"):
        arg = urllib.parse.unquote(urllib.parse.urlparse(arg).path)
    return Path(arg).expanduser().resolve()


def ev(kind: str, message: str) -> None:
    subprocess.run([str(MSOL), "ev", kind, message], check=False,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def run_msol(*args: str) -> None:
    subprocess.Popen([str(MSOL), *args], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class GraphError(Exception):
    pass


def _pkce() -> tuple[str, str]:
    """(verifier, S256 challenge) for the authorization code flow."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def drive_path(folder: str, name: str) -> str:
    """The Graph path of <folder>/<name> under the drive root, each segment escaped."""
    parts = [p for p in folder.strip("/").split("/") if p] + [name]
    return "/".join(urllib.parse.quote(p, safe="") for p in parts)


class Graph:
    """Just enough Microsoft Graph for one job: put a file in OneDrive.

    Signs in with the OAuth 2.0 authorization code flow with PKCE (a public
    client, no secret). The sign-in page opens in msol's Edge profile, so it
    is usually a single "Accept"; the redirect comes back to a loopback port.
    The refresh token is kept in TOKEN_FILE, readable only by you.
    """

    def __init__(self, client_id: str, tenant: str = "common", token_file: Path = TOKEN_FILE,
                 urlopen: Callable = urllib.request.urlopen) -> None:
        self.client_id = client_id
        self.authority = f"https://login.microsoftonline.com/{urllib.parse.quote(tenant, safe='')}/oauth2/v2.0"
        self.token_file = token_file
        self.urlopen = urlopen

    # ---- tokens --------------------------------------------------------------
    def _load(self) -> dict:
        try:
            data = json.loads(self.token_file.read_text())
        except (OSError, ValueError):
            return {}
        return data if data.get("client_id") == self.client_id else {}

    def _save(self, data: dict) -> None:
        self.token_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.token_file.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(data, f)
        os.replace(tmp, self.token_file)

    def connected(self) -> bool:
        return bool(self._load().get("refresh_token"))

    def forget(self) -> None:
        self.token_file.unlink(missing_ok=True)

    def _token_request(self, form: dict) -> dict:
        body = urllib.parse.urlencode({"client_id": self.client_id, "scope": SCOPES, **form}).encode()
        reply = self._call(urllib.request.Request(f"{self.authority}/token", data=body, method="POST"))
        if "access_token" not in reply:
            raise GraphError("Microsoft did not return a token")
        data = {"client_id": self.client_id, "access_token": reply["access_token"],
                "refresh_token": reply.get("refresh_token") or self._load().get("refresh_token", ""),
                "expires_at": time.time() + int(reply.get("expires_in", 3600))}
        self._save(data)
        return data

    def access_token(self) -> str:
        data = self._load()
        if data.get("access_token") and data.get("expires_at", 0) > time.time() + 60:
            return data["access_token"]
        if not data.get("refresh_token"):
            raise GraphError("not connected to OneDrive")
        try:
            return self._token_request({"grant_type": "refresh_token",
                                        "refresh_token": data["refresh_token"]})["access_token"]
        except GraphError:
            self.forget()          # revoked or expired: connect again next time
            raise

    # ---- sign-in -------------------------------------------------------------
    def auth_url(self, redirect_uri: str, challenge: str, state: str) -> str:
        return f"{self.authority}/authorize?" + urllib.parse.urlencode({
            "client_id": self.client_id, "response_type": "code", "redirect_uri": redirect_uri,
            "response_mode": "query", "scope": SCOPES, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256", "prompt": "select_account",
        })

    def sign_in(self, open_url: Callable[[str], None], timeout: float = 300,
                cancelled: Callable[[], bool] = lambda: False) -> None:
        verifier, challenge = _pkce()
        state = secrets.token_urlsafe(24)
        result: dict[str, str] = {}

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 (http.server's name)
                q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
                if q.get("state") != state:
                    self.send_error(400, "Unexpected request")
                    return
                result.update(q)
                ok = "code" in q
                page = ("<h2>msol is connected to your OneDrive.</h2><p>You can close this window.</p>" if ok
                        else "<h2>msol was not connected.</h2><p>You can close this window.</p>")
                body = f"<!doctype html><meta charset=utf-8><title>msol</title>{page}".encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        server.timeout = 0.5
        redirect_uri = f"http://localhost:{server.server_address[1]}"
        try:
            open_url(self.auth_url(redirect_uri, challenge, state))
            deadline = time.monotonic() + timeout
            while not result and time.monotonic() < deadline and not cancelled():
                server.handle_request()
        finally:
            server.server_close()
        if not result:
            raise GraphError("cancelled" if cancelled() else "the sign-in did not finish in time")
        if "code" not in result:
            raise GraphError(result.get("error_description") or result.get("error") or "sign-in refused")
        self._token_request({"grant_type": "authorization_code", "code": result["code"],
                             "redirect_uri": redirect_uri, "code_verifier": verifier})

    # ---- upload --------------------------------------------------------------
    def _call(self, req: urllib.request.Request) -> dict:
        try:
            with self.urlopen(req, timeout=120) as r:
                raw = r.read()
        except urllib.error.HTTPError as e:
            try:
                err = json.loads(e.read() or b"{}")
            except ValueError:
                err = {}
            msg = err.get("error_description") or (err.get("error") or {})
            if isinstance(msg, dict):
                msg = msg.get("message") or ""
            raise GraphError(f"{e.code} {msg or e.reason}".strip()) from None
        except urllib.error.URLError as e:
            raise GraphError(f"could not reach Microsoft ({e.reason})") from None
        return json.loads(raw) if raw else {}

    def _graph(self, method: str, url: str, data: bytes | None = None,
               headers: dict | None = None, auth: bool = True) -> dict:
        h = dict(headers or {})
        if auth:
            h["Authorization"] = f"Bearer {self.access_token()}"
        return self._call(urllib.request.Request(url, data=data, method=method, headers=h))

    def upload(self, path: Path, folder: str,
               progress: Callable[[int, int], None] = lambda _done, _total: None) -> dict:
        """Uploads path to <folder>/ in your OneDrive (renaming on a clash); returns the driveItem."""
        size = path.stat().st_size
        item = f"{GRAPH}/me/drive/root:/{drive_path(folder, path.name)}"
        if size <= SIMPLE_UPLOAD_MAX:
            progress(0, size)
            out = self._graph("PUT", f"{item}:/content?@microsoft.graph.conflictBehavior=rename",
                              path.read_bytes(), {"Content-Type": "application/octet-stream"})
            progress(size, size)
            return out
        session = self._graph("POST", f"{item}:/createUploadSession",
                              json.dumps({"item": {"@microsoft.graph.conflictBehavior": "rename"}}).encode(),
                              {"Content-Type": "application/json"})
        upload_url = session.get("uploadUrl")
        if not upload_url:
            raise GraphError("OneDrive did not start the upload")
        out: dict = {}
        with path.open("rb") as f:
            done = 0
            while done < size:
                chunk = f.read(CHUNK)
                end = done + len(chunk) - 1
                # The upload URL is pre-authorised: sending a token to it is refused.
                out = self._graph("PUT", upload_url, chunk,
                                  {"Content-Range": f"bytes {done}-{end}/{size}",
                                   "Content-Length": str(len(chunk))}, auth=False)
                done = end + 1
                progress(done, size)
        return out


def default_local_app(mime: str) -> str | None:
    """The desktop file that opens this type on this computer, unless that is msol itself."""
    try:
        out = subprocess.run(["xdg-mime", "query", "default", mime], capture_output=True,
                             text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return out if out and out != "msol-open.desktop" else None


# ---- dialog (Qt is imported here, so the functions above work without it) ------
def main(argv: list[str]) -> int:  # pragma: no cover - interactive
    from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
    from PyQt6.QtCore import QMimeDatabase
    from PyQt6.QtGui import QDesktopServices, QIcon
    from PyQt6.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel, QLayout, QMessageBox,
                                 QProgressBar, QPushButton, QVBoxLayout, QWidget)

    app = QApplication(argv)
    app.setApplicationName("Microsoft 365")
    app.setDesktopFileName("msol-open")
    f = HERE / "icons" / "msol.svg"
    app.setWindowIcon(QIcon(str(f)) if f.is_file() else QIcon.fromTheme("applications-office"))

    if len(argv) < 2:
        QMessageBox.warning(None, "Open in Microsoft 365", "No file given. Usage: msol open <file>")
        return 2
    path = local_path(argv[1])
    app_id = app_for(path)
    if not path.is_file() or app_id is None:
        QMessageBox.warning(None, "Open in Microsoft 365",
                            f"{path.name} is not a file Word, Excel or PowerPoint for the web can open.")
        return 2
    app_name = APP_NAMES[app_id]
    folder = os.environ.get("MSOL_UPLOAD_FOLDER") or "msol uploads"
    client_id = os.environ.get("MSOL_GRAPH_CLIENT_ID", "").strip()
    graph = Graph(client_id, os.environ.get("MSOL_GRAPH_TENANT") or "common") if client_id else None
    mime = QMimeDatabase().mimeTypeForFile(str(path)).name()
    local_app = default_local_app(mime)

    class Signals(QObject):
        status = pyqtSignal(str)
        progress = pyqtSignal(int, int)
        done = pyqtSignal(str, str)      # web url, name in OneDrive
        failed = pyqtSignal(str)

    class OpenDialog(QDialog):
        def __init__(self) -> None:
            super().__init__()
            self.setWindowTitle(f"Open in {app_name} for the web")
            self.setFixedWidth(520)
            self.cancelled = False
            self.sig = Signals()
            self.sig.status.connect(lambda s: self.status.setText(s))
            self.sig.progress.connect(self._progress)
            self.sig.done.connect(self._done)
            self.sig.failed.connect(self._failed)
            # One page at a time; the dialog takes the height of the page shown.
            lay = QVBoxLayout(self)
            lay.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
            self.choose_page = self._choose_page()
            self.busy_page = self._busy_page()
            self.result_page, self.result_text, self.result_buttons = self._message_page()
            for page in (self.choose_page, self.busy_page, self.result_page):
                lay.addWidget(page)
            self._show_page(self.choose_page)

        def _show_page(self, page: QWidget) -> None:
            for w in (self.choose_page, self.busy_page, self.result_page):
                w.setVisible(w is page)
            self.adjustSize()

        @staticmethod
        def _text(s: str) -> QLabel:
            label = QLabel(s)
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.RichText)
            return label

        def _header(self, lay: QVBoxLayout) -> None:
            row = QHBoxLayout()
            icon = QLabel()
            icon.setPixmap(QIcon.fromTheme(APP_ICONS[app_id]).pixmap(48, 48))
            row.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
            title = QLabel(f"<b>{_html(path.name)}</b><br>{_html(_shorten(str(path.parent), 64))}")
            title.setToolTip(str(path))
            title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            row.addWidget(title, 1)
            lay.addLayout(row)

        def _choose_page(self) -> QWidget:
            w = QWidget(); lay = QVBoxLayout(w)
            self._header(lay)
            lay.addWidget(self._text(
                f"{app_name} for the web can only edit files that are in OneDrive. msol can put a "
                f"<b>copy</b> of this file in your OneDrive (folder “{_html(folder)}”) and open it there.<br><br>"
                "Your changes are saved in OneDrive, not in the file on this computer. To bring them "
                "back here, download the file from OneDrive."))
            buttons = QHBoxLayout()
            if local_app:
                b = QPushButton("Open on this computer")
                b.clicked.connect(self._open_locally)
                buttons.addWidget(b)
            buttons.addStretch(1)
            cancel = QPushButton("Cancel"); cancel.clicked.connect(self.reject)
            buttons.addWidget(cancel)
            if graph:
                manual = QPushButton("Upload it myself…"); manual.clicked.connect(self._guided)
                buttons.addWidget(manual)
                auto = QPushButton("Upload and open"); auto.clicked.connect(self._upload)
                if not graph.connected():
                    auto.setToolTip("The first time, Microsoft asks you to let msol use your OneDrive.")
                primary = auto
            else:
                primary = QPushButton("Open OneDrive to upload…"); primary.clicked.connect(self._guided)
            buttons.addWidget(primary)
            primary.setDefault(True); primary.setFocus()
            lay.addLayout(buttons)
            return w

        def _busy_page(self) -> QWidget:
            w = QWidget(); lay = QVBoxLayout(w)
            self._header(lay)
            self.status = self._text("")
            lay.addWidget(self.status)
            self.bar = QProgressBar(); self.bar.setRange(0, 0)
            lay.addWidget(self.bar)
            row = QHBoxLayout(); row.addStretch(1)
            stop = QPushButton("Cancel"); stop.clicked.connect(self.reject)
            row.addWidget(stop)
            lay.addLayout(row)
            return w

        def _message_page(self) -> tuple[QWidget, QLabel, QHBoxLayout]:
            w = QWidget(); lay = QVBoxLayout(w)
            self._header(lay)
            text = self._text("")
            text.setOpenExternalLinks(False)
            text.linkActivated.connect(lambda url: run_msol("open-url", url))
            lay.addWidget(text)
            row = QHBoxLayout(); row.addStretch(1)
            lay.addLayout(row)
            return w, text, row

        def _show_message(self, html: str, retry: bool = False) -> None:
            while self.result_buttons.count() > 1:
                self.result_buttons.takeAt(1).widget().deleteLater()
            if retry:
                b = QPushButton("Upload it myself…"); b.clicked.connect(self._guided)
                self.result_buttons.addWidget(b)
            close = QPushButton("Close"); close.clicked.connect(self.accept)
            self.result_buttons.addWidget(close)
            close.setDefault(True); close.setFocus()
            self.result_text.setText(html)
            self._show_page(self.result_page)

        # ---- actions ------------------------------------------------------------
        def _open_locally(self) -> None:
            ev("OPEN-FILE", f"{path.name} -> this computer ({local_app})")
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
            self.accept()

        def _guided(self) -> None:
            ev("OPEN-FILE", f"{path.name} -> OneDrive, uploaded by hand")
            run_msol("launch", "onedrive")
            show_in_file_manager(path)
            self._show_message(
                "The OneDrive window is opening, and the file manager shows the file.<br><br>"
                f"1. Drag <b>{_html(path.name)}</b> from the file manager into the OneDrive window.<br>"
                f"2. When it has uploaded, click it in OneDrive to open it in {app_name}.<br><br>"
                "OneDrive keeps the copy you edit; the file on this computer is not changed.")

        def _upload(self) -> None:
            self._show_page(self.busy_page)
            self.status.setText("Connecting to OneDrive…")
            threading.Thread(target=self._work, daemon=True).start()

        def _work(self) -> None:
            try:
                if not graph.connected():
                    self.sig.status.emit("Allow msol to use your OneDrive in the window that opened. "
                                         "You only need to do this once.")
                    graph.sign_in(lambda url: run_msol("open-url", url), cancelled=lambda: self.cancelled)
                    ev("ONEDRIVE", "connected (Graph)")
                self.sig.status.emit(f"Uploading {_html(path.name)} to OneDrive…")
                item = graph.upload(path, folder, lambda d, t: self.sig.progress.emit(d, t))
                url = item.get("webUrl")
                if not url:
                    raise GraphError("OneDrive did not return a link to the file")
                self.sig.done.emit(url, item.get("name") or path.name)
            except GraphError as e:
                self.sig.failed.emit(str(e))
            except OSError as e:
                self.sig.failed.emit(f"could not read the file ({e.strerror or e})")

        def _progress(self, done: int, total: int) -> None:
            if total > 0:
                self.bar.setRange(0, 1000)
                self.bar.setValue(int(done * 1000 / total))

        def _done(self, url: str, name: str) -> None:
            if self.cancelled:
                return
            ev("OPEN-FILE", f"{path.name} -> OneDrive, uploaded as {folder}/{name}")
            run_msol("open-url", url)
            renamed = f" (as “{_html(name)}”: a file with that name was already there)" if name != path.name else ""
            self._show_message(
                f"Uploaded to <b>{_html(folder)}</b> in your OneDrive{renamed} and opening it in {app_name}.<br><br>"
                "Edits are saved to that copy, not to the file on this computer. "
                f"<a href=\"{_html(url)}\">Open it again</a>")

        def _failed(self, msg: str) -> None:
            if self.cancelled:
                return
            ev("WARNING", f"upload of {path.name} failed: {msg}")
            self._show_message(f"The upload did not work: {_html(msg)}.<br><br>"
                               "You can still upload the file to OneDrive yourself.", retry=True)

        def reject(self) -> None:
            self.cancelled = True
            super().reject()

    dlg = OpenDialog()
    dlg.show()
    return 0 if dlg.exec() else 1


def show_in_file_manager(path: Path) -> None:  # pragma: no cover - needs a desktop session
    """Select the file in the file manager (FileManager1 D-Bus API), else open its folder."""
    try:
        from PyQt6.QtDBus import QDBusConnection, QDBusInterface
        iface = QDBusInterface("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1",
                               "org.freedesktop.FileManager1", QDBusConnection.sessionBus())
        if iface.isValid():
            reply = iface.call("ShowItems", [path.as_uri()], "")
            if not reply.errorName():
                return
    except ImportError:
        pass
    subprocess.Popen(["xdg-open", str(path.parent)], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _shorten(s: str, n: int) -> str:
    """s with its middle replaced by '…' when it is longer than n characters."""
    return s if len(s) <= n else s[: n // 2 - 1] + "…" + s[-(n - n // 2):]


def _html(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def cli(argv: list[str]) -> int:
    """`msol onedrive status|disconnect` (no Qt needed)."""
    client_id = os.environ.get("MSOL_GRAPH_CLIENT_ID", "").strip()
    cmd = argv[1] if len(argv) > 1 else "status"
    if cmd == "status":
        if not client_id:
            print("automatic upload: off (no MSOL_GRAPH_CLIENT_ID; files are uploaded by hand)")
            return 0
        print(f"automatic upload: on (client id {client_id}, tenant {os.environ.get('MSOL_GRAPH_TENANT') or 'common'})")
        print(f"connected:        {'yes' if Graph(client_id).connected() else 'no (connects on first upload)'}")
        print(f"upload folder:    {os.environ.get('MSOL_UPLOAD_FOLDER') or 'msol uploads'}")
        return 0
    if cmd == "disconnect":
        TOKEN_FILE.unlink(missing_ok=True)
        print("Disconnected: msol's OneDrive token is deleted. To also withdraw the permission at "
              "Microsoft, remove msol at https://myapps.microsoft.com (work) or "
              "https://account.live.com/consent/Manage (personal).")
        return 0
    print("usage: msol onedrive status|disconnect", file=sys.stderr)
    return 1


if __name__ == "__main__":  # pragma: no cover
    if len(sys.argv) > 1 and sys.argv[1] == "--onedrive":
        sys.exit(cli(sys.argv[1:]))
    sys.exit(main(sys.argv))
