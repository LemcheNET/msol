<img src="icons/msol.svg" alt="msol icon: a penguin in front of an app grid" width="96" align="right">

# Microsoft on Linux (`msol`)

[![CI](https://github.com/LemcheNET/msol/actions/workflows/ci.yml/badge.svg)](https://github.com/LemcheNET/msol/actions/workflows/ci.yml)
[![CodeQL](https://github.com/LemcheNET/msol/actions/workflows/codeql.yml/badge.svg)](https://github.com/LemcheNET/msol/actions/workflows/codeql.yml)

Runs Microsoft's web apps (Outlook, Word, Excel, PowerPoint, OneNote, OneDrive,
Teams, …) in **Microsoft Edge** as **separate app windows**, each with its own
menu entry, taskbar entry and icon, like locally installed Office. They all
share **one sign-in**. Made for KDE Plasma 6 on Wayland.

Website: <https://products.lemche.net/msol/>

msol is an independent project, not made, endorsed or supported by Microsoft.

## How it works

- **One shared Edge instance.** Every app window runs in the same dedicated Edge
  profile (`~/.local/share/msol/edge-profile`), apart from your normal Edge
  browsing. All windows share its cookies, so after you sign in once, every other
  Microsoft app signs you in automatically (SSO).
- **The sign-in lasts.** The profile is stored on disk, so you stay signed in
  after closing every app or rebooting, as long as you answered *Yes* to
  "Stay signed in?".
- **Its own Edge.** `msol edge-install` downloads the official Edge `.deb` from
  packages.microsoft.com, verifies it, and unpacks it into
  `~/.local/share/msol/edge`. It needs no root, adds no apt repository, and
  leaves your everyday Edge (Flatpak) alone. It checks Microsoft's repository
  signature, then the package index checksum, then the package SHA256.
- **Separate windows, sharp on Wayland.** Each app opens with
  `msedge --app=<url>` on native Wayland. Native Edge gives every app window its
  own Wayland app ID (for example `msedge-www.office.com__launch_word-Default`).
  Each generated `.desktop` file names that ID in `StartupWMClass`, so KDE gives
  every app its own taskbar entry and icon. KDE scales the windows itself (no
  stretching), and they use your system GPU drivers. Tested on KDE Plasma 6
  (Wayland) with Edge 158.
- **Flatpak fallback.** Without the private copy, `msol` uses the Edge Flatpak.
  The Flatpak gives every Wayland window the same ID, so in that case it runs
  under XWayland to keep the windows separate (see Notes).

## Setup

**From the LemcheNET apt repository** (Debian, Ubuntu, Kubuntu, KDE neon), so
`apt upgrade` brings new versions:

```bash
curl -fsSLo /tmp/lemchenet-archive-keyring.deb https://products.lemche.net/apt/lemchenet-archive-keyring.deb
sudo apt install /tmp/lemchenet-archive-keyring.deb
sudo apt update && sudo apt install msol
```

The `lemchenet-archive-keyring` package adds the
[repository that serves all LemcheNET products](https://products.lemche.net/#apt)
and the key that signs it, and keeps both up to date.

The old msol-only repository (`https://products.lemche.net/msol/apt`, key
`BFF6 2184 3185 94CF F101  AA92 BDD4 2290 9F65 02DA`) still gets every release, so
existing installations keep updating.

**Or from a single .deb:** download `msol_<version>_all.deb` from the
[latest release](https://github.com/LemcheNET/msol/releases/latest) and run
`sudo apt install ./msol_*_all.deb`. From version 1.2.0 on, this also adds the
APT repository, so later versions arrive through `apt upgrade`.

Then open **Microsoft 365 Launcher** from the application menu. On first start it
offers to download msol's own Edge and creates the menu entries. The package puts
msol in `/usr/lib/msol` with `msol` on your `PATH`. To change the app list, copy
`/usr/lib/msol/apps.conf` to `~/.config/msol/apps.conf` and edit that copy.

**SteamOS (Steam Deck), in Desktop Mode:** download
`msol-<version>-steamos.tar.gz` and `SHA256SUMS` from the
[latest release](https://github.com/LemcheNET/msol/releases/latest), then:

```bash
sha256sum -c --ignore-missing SHA256SUMS
tar -xzf msol-*-steamos.tar.gz
./msol-*-steamos/install.sh
```

It installs into your home folder only (no root, no `steamos-readonly
disable`), so SteamOS updates keep it. If the system has no PyQt6, the installer
puts a pinned copy from pypi.org in `~/.local/share/msol/venv`. There is no
automatic update: run the newer release's `install.sh`, and run it again if a
SteamOS update stops the launcher from starting. Remove msol with
`~/.local/share/msol/app/install.sh --uninstall`. Not available on SteamOS:
`msol sync install-client` (OneDrive client) and Game Mode.

**From source:**

```bash
./msol edge-install   # once: msol's own Edge (about 200 MB download)
./msol install
```

`msol install` creates one menu entry per app in `apps.conf` (search for "Word",
"Outlook", …), plus **Microsoft Account (sign-in)**.

First time only:

1. Open **Microsoft Account (sign-in)**, or run `./msol signin`.
2. Sign in to your Microsoft account. When asked "Stay signed in?", choose **Yes**.
3. Optional: click the Edge profile icon and sign the profile in with the same
   account. Edge then signs you in to Microsoft sites on its own.
4. Close the window and open apps from the menu. They are already signed in.

## SteamOS (Flatpak)

In Desktop Mode, open
[the msol install file](https://products.lemche.net/msol/flatpak/msol.flatpakref)
and click **Install** in Discover. Then open **Microsoft 365 Launcher** from the
application menu. No terminal is needed. (Until the Flatpak is published the link
does not work: use the tarball under [Setup](#setup).)

Microsoft Edge is downloaded from Microsoft as part of the install, and updates
arrive in Discover together with msol.

Not available in the Flatpak: OneDrive sync, opening local files, automatic
upload, starting apps at login and the Teams widget.

Before removing msol, choose **Uninstall…** in the launcher to clean up its menu
entries, then remove it in Discover.

### Publishing the Flatpak

Publishing is off until the repository variable `PUBLISH_FLATPAK` is `true`.
The Flatpak workflow then attaches `msol.flatpak` to the latest release and
redeploys the site, which serves a repository signed with the APT signing key.
It checks daily for a new Edge. GitHub pauses scheduled workflows after 60 days
without repository activity; re-enable it under Actions if that happens.

## Working offline

Microsoft's web apps need a network, and a caching proxy can't change that: their
pages are live, signed-in API calls. What does work offline:

- **Outlook and Calendar**, after you turn on Outlook's offline mode once:
  Outlook → Settings → General → Offline (`msol offline outlook` opens Outlook).
  Microsoft offers this for work and school accounts.
- **Your OneDrive files**, synced to this computer by the
  [OneDrive Client for Linux](https://github.com/abraunegg/onedrive). Open them in
  desktop apps.

`msol offline` shows what is set up. Opening another app while offline shows a
notice that offers your OneDrive folder instead (`MSOL_OFFLINE_CHECK=off` in
`msol.conf` turns it off). The launcher shows a banner while you're offline.

**OneDrive sync, guided:** in the launcher click **Work offline… → Set up
OneDrive sync…**, or run `msol sync setup` in a terminal. Both walk through:

1. installing the client from its maintainers' repository (needs your password),
2. signing in (Microsoft's page opens in msol's Edge; you paste the address of
   the blank page you end on),
3. choosing the folder (default `~/OneDrive`) and, if you like, only some folders,
4. keeping it in sync: in the background (systemd user service), with
   [OneDriveGUI](https://github.com/bpozdena/OneDriveGUI) (a tray icon; msol
   downloads its AppImage and checks it against the SHA-256 GitHub publishes),
   or only when you run `msol sync now`.

Single steps: `msol sync status|install-client|signin|folder|folders|mode|now|open|gui-install|gui`.
`msol uninstall --all` removes OneDriveGUI but keeps your files and the client's settings.

## Choosing apps

`apps.conf` lists 32 Microsoft web apps in groups: **Office**, **Collaboration**,
**Power Platform**, **Viva** and **More**. By default only the Office group is
shown: Microsoft 365 Copilot, Microsoft 365, Outlook, Calendar, Word, Excel,
PowerPoint, OneNote, OneDrive and Teams.

To change which apps are shown, click **Customize apps…** in the launcher.
Tick single apps, or click a group name to tick the whole group. **Restore
defaults** goes back to the Office set. From a terminal:

```bash
./msol list                        # all apps; * = shown
./msol enable "Power Platform" loop
./msol disable calendar
./msol enable defaults
```

Your choice is saved in `~/.config/msol/enabled-apps`, and the app menu is
updated to match. `apps.conf` itself keeps the defaults. A few addresses could
not be checked while signed out (Connections, Lists, Learning, Viva and
Add-ins). If one opens the wrong page, `msol log` shows what it loaded; change
its URL in `apps.conf`.

## Icons

There are two icon styles, chosen under **Customize apps… → Icons** or from a terminal:

```bash
./msol icons official    # Microsoft's own icons
./msol icons generic     # icons from your desktop's icon theme (default)
./msol icons status
```

`official` downloads the icons once, into `~/.local/share/msol/icons/official`.
Word, Excel, PowerPoint, Outlook, OneNote, OneDrive, Teams, SharePoint, Visio,
Forms, To Do, Loop and Microsoft 365 come from Microsoft's Fluent brand-icon CDN.
The others come from the icon each app's own site declares. Apps whose site
only shows a login page when signed out (and any other that fails) keep their
generic icon. Run `msol icons official --refresh` to fetch them again. The
icons are Microsoft's trademarks: they are fetched for use on your own
computer and are not part of this project.

Your own icons always win: put `~/.config/msol/icons/<id>.png` or `.svg` there
(the ids are in `msol list`), then run `msol install`.

## Microsoft 365 Launcher

`msol install` also adds **Microsoft 365 Launcher** (or run `./msol gui`). It is
a small start screen, like Office's, built with PyQt6:

- one tile per app in `apps.conf`; click a tile to open that app in its own window
- sign-in status, which refreshes every few seconds:
  - green: signed in, and stays signed in (shows the expiry date)
  - amber: signed in for this session only, so sign in again and choose "Stay signed in"
  - red: not signed in
- **Sign in…** opens the shared profile in a normal window
- **Sign out…** closes all app windows and deletes the saved profile. It asks
  for confirmation first.
- if msol's own Edge is not installed, the launcher asks on start whether to
  install it (about 170 MB from packages.microsoft.com, with a progress bar), and
  otherwise shows an amber warning with an **Install msol's Edge…** button. Without
  it msol falls back to the Flatpak Edge, where links from the app menu open in a
  full browser window. If you chose the Flatpak Edge yourself (`MSOL_ENGINE=flatpak`),
  it only shows the warning. Each fallback launch also writes a `WARNING` to the event log.
- **Uninstall…** lets you choose between removing only the menu entries and
  removing everything (see [Uninstalling](#uninstalling)).

The status comes from the names and expiry dates of Microsoft's sign-in
cookies in the profile (`ESTSAUTHPERSISTENT` for work/school, `MSPAuth`/`WLSSC`
for personal accounts). It never reads cookie values.

## Teams widget

Microsoft Teams in msol is an Edge app window: closing it ends Teams. The
**Teams (msol)** widget for the Plasma panel keeps it close at hand instead:

- **Click** shows Teams, or hides it when it's in front. Hidden means
  minimised and left out of the taskbar: Teams keeps running and still sends
  notifications. If Teams isn't running, a click starts it.
- **Right-click** for Show, Hide, Quit, and **Start Teams at login (hidden)**.

Add it with right-click on the panel → **Add Widgets…** → search for "Teams (msol)".
Clicking ✕ on the Teams window still quits Teams (Edge doesn't let msol change
that); hide it with the widget or minimise it instead.

The same works from the command line, for any app:

```bash
msol window teams toggle      # show, hide, toggle, close or status
msol autostart teams on       # start at login, hidden (off / status)
msol launch teams --hidden    # start without showing the window
```

## Links between apps

The apps link to each other, for example through Microsoft's app menu (the
grid icon in the top corner) or a document in Teams. An app window would
normally open such a link in a full Edge browser window. msol loads a small
helper extension (`extension/`) and a native-messaging helper
(`msol-native-host.py`) that catch these links:

- A link to a known app (its start address, or one of the **Also opens**
  addresses in `apps.conf`, such as `word.cloud.microsoft`) opens that app the
  normal way, with its own taskbar entry and icon.
- Any other link on a Microsoft site, such as a document, opens in a window of
  its own.
- Everything else, including sign-in pages and other websites, stays in the
  browser.

Only links opened *from an app window* are handled. Browser windows you open
yourself are left alone. Each decision is written to the event log as `LINK`.
The helper only works with the private Edge (`msol edge-install`); a Flatpak
Edge can't run it. Turn it off with `MSOL_LINKS=off` in
`~/.config/msol/msol.conf`. Edge loads it when it starts, so close all apps
once after updating msol.

## Opening files from this computer

Word, Excel and PowerPoint for the web only edit files stored in OneDrive or
SharePoint. To edit a file on this computer, right-click it in the file manager
and choose **Open with → Microsoft 365 for the web**, or run
`msol open <file>`. msol asks what to do:

- **Upload and open** (only with automatic upload, see below): msol puts a copy
  in the `msol uploads` folder in your OneDrive and opens it in the right app.
  If a file with that name is already there, the copy gets a new name; nothing
  in OneDrive is overwritten.
- **Upload it myself / Open OneDrive to upload**: msol opens the OneDrive window
  and shows the file in the file manager. Drag it into OneDrive, then click it
  there to open it. This needs no setup.
- **Open on this computer**: the file's usual app, such as LibreOffice.

You always edit the **copy in OneDrive**; the file on this computer doesn't
change. Download it from OneDrive to bring your changes back. msol doesn't make
itself the default app for these files, so double-clicking still opens your
usual app. Each choice is logged as `OPEN-FILE`, with the file name.

Types: `.docx .doc .docm .odt`, `.xlsx .xls .xlsm .xlsb .ods`,
`.pptx .ppt .pptm .ppsx .odp`.

### Automatic upload (optional)

msol uploads through Microsoft Graph, which needs an app registration in
Microsoft Entra ID. The sign-in cookies of the app windows can't be used for
this. To set one up:

1. In the [Entra admin centre](https://entra.microsoft.com) go to
   **App registrations → New registration**. Pick who can use it: your
   organisation only (then set `MSOL_GRAPH_TENANT` to your tenant ID), or any
   organisation *and personal Microsoft accounts* (the default `common` works).
2. Under **Authentication → Add a platform → Mobile and desktop applications**,
   add the redirect URI `http://localhost`, and set
   **Allow public client flows** to *Yes*. No client secret is needed.
3. Under **API permissions**, add the delegated Microsoft Graph permission
   `Files.ReadWrite` (`offline_access` is requested automatically).
4. Put the **Application (client) ID** in `~/.config/msol/msol.conf`:

   ```bash
   MSOL_GRAPH_CLIENT_ID=00000000-0000-0000-0000-000000000000
   # MSOL_GRAPH_TENANT=organizations   # common (default) | organizations | consumers | <tenant id>
   # MSOL_UPLOAD_FOLDER="Documents/From my laptop"
   ```

The first upload opens Microsoft's consent page in an msol window, where you are
usually already signed in. Accept it once. msol keeps the refresh token in
`~/.local/share/msol/graph/token.json`, readable only by you. Some work tenants
don't let users consent to apps themselves; then an admin must grant consent
for the registration, or you keep uploading by hand.

`msol onedrive status` shows whether automatic upload is set up and connected.
`msol onedrive disconnect` deletes the token. Signing out in the launcher and
`msol uninstall --all` delete it too.

## Event log (for testing)

While you test, msol writes down what happens, so you don't have to. The
log is `~/.local/state/msol/events.log`. Show it with `msol log` (last 60
lines), `msol log 200`, or follow it live with `msol log -f`.

| Event | Meaning |
|---|---|
| `LAUNCH` | An app was started, and from where: the launcher, a menu/taskbar entry, or a terminal. Also shows whether Edge was already running |
| `SIGNIN-OPEN` | The sign-in window was opened |
| `EDGE-START` / `EDGE-EXIT` | The msol Edge process started or exited (closing the last app window ends it) |
| `WINDOW-OPEN` / `WINDOW-TITLE` / `WINDOW-CLOSE` | An app window, with a verdict from its title: `LOGIN PROMPT`, `ACCOUNT PICKER`, `STAY-SIGNED-IN PROMPT`, `AUTO SIGN-IN` (Microsoft's "Working..." single sign-on step, no input needed; a `LOGIN PROMPT` that turns into this within a second was automatic too), `LOADING` or `APP` (signed in and working) |
| `SIGNIN-WEB` | The web "stay signed in" cookie: name, when it was created, when it expires. A new creation time means you signed in again |
| `SIGNIN-EDGE` | The account the Edge profile is signed in to |
| `ACCOUNT-CACHE` | Whether Edge's account cache (`~/.cache/Microsoft/Edge/IdentityCache`) holds an account |
| `OPEN-FILE` | A file from this computer was opened through `msol open`, and how: uploaded by msol, uploaded by hand, or opened locally |
| `ONEDRIVE` | msol was connected to OneDrive for automatic upload |
| `NOTE` | Your own note |

Add a note before each test case:

```bash
./msol note "case 3: closed all apps, reopened Outlook from the taskbar"
```

The log stays on this computer. It holds window titles, which can include
document names, plus cookie names and dates, but never cookie values. A small
background watcher (`msol-watch.py`) records the window and sign-in events. It
starts with Edge or the launcher, and stops by itself two minutes after both
have closed. It follows windows through a KWin script named `msol-watch`, which
it unloads when it stops. To turn logging off, put `MSOL_LOGGING=off` in
`~/.config/msol/msol.conf`.

## Commands

| Command | What it does |
|---|---|
| `msol install` | (Re)create the menu entries from `apps.conf` |
| `msol gui` | Open the Microsoft 365 Launcher |
| `msol open-url <url>` | Open any https link as a window of its own |
| `msol open <file>` | Edit a file from this computer in Word, Excel or PowerPoint for the web, through a copy in OneDrive (see [Opening files from this computer](#opening-files-from-this-computer)) |
| `msol onedrive status\|disconnect` | Show or remove the connection for automatic upload |
| `msol launch <id>` | Open one app, e.g. `msol launch excel` |
| `msol signin-edge` | Open Edge's own account sign-in page in a small window (the wizard uses this) |
| `msol signin [url]` | Open a sign-in window in the shared profile (`--browser` for a full browser window) |
| `msol list` | Show all apps, their group, and which ones are shown |
| `msol enable` / `disable <id\|group\|all\|defaults>` | Choose which apps are shown |
| `msol icons [generic\|official\|status]` | Choose the icon style |
| `msol edge-install` / `edge-update` | Install, or update to, the newest Edge in `~/.local/share/msol/edge`. Native Edge doesn't update itself outside apt, so run `edge-update` now and then |
| `msol engine` | Show which Edge is in use (`private` or `flatpak`) |
| `msol note <text>` | Add your own line to the event log |
| `msol log [N\|-f]` | Show the last N events, or follow them live |
| `msol uninstall` | Remove the menu entries and the link helper; keep the sign-in, msol's Edge and settings |
| `msol uninstall --all` | Remove everything msol created (asks first; `--yes` skips the question) |

## Uninstalling

There are two levels, in the launcher (**Uninstall…**) and on the command line:

- `msol uninstall` removes the menu entries and the link helper registration.
  Your sign-in, msol's own Edge, app choices and event log stay, so
  `msol install` brings everything back as it was.
- `msol uninstall --all` also deletes, after asking:
  - the sign-in profile `~/.local/share/msol/edge-profile` (this signs you out)
  - msol's own Edge `~/.local/share/msol/edge`
  - the official icons `~/.local/share/msol/icons/official`
  - your settings and own icons `~/.config/msol`
  - the event log `~/.local/state/msol`
  - Edge's account cache `~/.cache/Microsoft/Edge` and `~/.config/microsoft-edge`,
    but only when no system-wide Edge is installed (`/opt/microsoft/msedge*`), which
    would share them.

  Close the Microsoft app windows first; the launcher does that for you.

If you installed the package, remove it afterwards with `sudo apt remove msol`.
Neither touches the Flatpak Edge, its data, or the GL driver installed for it.
msol's program files stay in this folder; delete it to finish removing msol.
To start over after `--all`, run `msol edge-install` and then `msol install`.
Without msol's own Edge, msol uses the Flatpak Edge, and links from Microsoft's app menu
open in a full browser window again.

## Customising

- **Apps:** edit `apps.conf`, then run `msol install` again. Every app needs a
  different host/path in its URL, because the window class comes from the URL.
- **Personal Microsoft account** (outlook.com/hotmail): change the Outlook URLs
  to `https://outlook.live.com/mail/` and `https://outlook.live.com/calendar/`.
- **Settings:** create `~/.config/msol/msol.conf` (it is a bash file). For example:

  ```bash
  # Which Edge to use: auto (private copy if installed), private or flatpak
  MSOL_ENGINE=auto
  # Use Edge Beta or Dev for the private copy (then run msol edge-install):
  MSOL_EDGE_CHANNEL=beta
  # Don't check daily for a newer Edge (private engine):
  MSOL_EDGE_UPDATE_CHECK=off
  # Flatpak engine only: force a zoom factor instead of following KDE:
  MSOL_SCALE=1.25
  ```

## Troubleshooting

**Keeping Edge up to date.** msol's own Edge doesn't update itself. Once a day,
when you open an app, msol checks Microsoft's repository (signature-verified) in
the background. If a newer Edge exists, it adds a `WARNING` to `msol log`, shows
one desktop notification per version, and the launcher shows an **Update Edge…**
banner. To check or update by hand:

```bash
msol edge-update --check   # prints installed and latest; exit status 10 = newer available
msol edge-update           # installs the newest Edge (the previous version is kept)
```

Open app windows keep running the old version until you close and reopen them.
Turn the daily check off with `MSOL_EDGE_UPDATE_CHECK=off` in `msol.conf`.

**Edge crashes at start (`msedge` dumps core with SIGTRAP) on Ubuntu or Kubuntu 24.04+.**
Those releases block unprivileged user namespaces through AppArmor, and Edge's
sandbox needs them. Edge from Microsoft's own package has an AppArmor profile;
the copy msol unpacks into your home directory does not, so Edge aborts before
it opens a window. The msol `.deb` installs a profile (`/etc/apparmor.d/msol-edge`)
that grants `userns` to that one binary. If you run msol from git or a tarball,
or the `.deb` was installed before the profile existed, run:

```bash
msol apparmor status    # shows whether the restriction is on and the profile is present
msol apparmor install   # installs and loads the profile (asks for sudo)
```

**The apps ask for a password after every restart.** The Edge profile itself
needs to be signed in, not only the web pages. For work accounts, especially
ones that use AD FS for sign-in, the "Stay signed in" cookie alone is often not
enough. Use the guided sign-in: in the launcher, click **Sign in…** (or **Set up
automatic sign-in…**). It:

1. explains the steps, and offers to close any open Microsoft apps (Edge must
   be closed to start the sign-in page);
2. opens a small Edge window on Edge's own *Let's get you signed in* page
   (`edge://unified-signin`), without the favorites bar or other tabs. Pick your
   account, click **Continue**, and finish any password or phone prompt;
3. notices when the profile is signed in, closes that window cleanly (like the
   close button, so Edge saves the sign-in), and confirms.

From a terminal, `msol signin-edge` opens the same page, without the guidance.
msol starts Edge with `--disable-sync`, so the sign-in doesn't copy your
everyday Edge's bookmarks, extensions or tabs. When you switch between the
Flatpak and the private Edge, sign in again: each one locks its saved data with
its own key, so it can't read what the other saved.

**Clicking around is slow (Flatpak engine).** Edge is drawing everything without the GPU
(software rendering). The Edge Flatpak uses runtime
`org.freedesktop.Platform//25.08`, which needs the matching 64-bit GL driver
extension. If only `GL32.default` is installed, every Edge window falls back to
the CPU, including your everyday Edge. Install the 64-bit driver extension:

```bash
flatpak install flathub org.freedesktop.Platform.GL.default//25.08
```

Then close all Edge windows and start the apps again. `flatpak list --runtime | grep GL`
should list `GL.default 25.08`.

**Microsoft 365 Copilot asks for your password and an MFA approval when the
other apps don't.** That's your organization's sign-in policy, not a separate
profile: Copilot asks Microsoft for an extra permission
(`M365Copilot.Read.All`), and the policy can require a fresh sign-in with MFA
for that. The event log then shows a `LOGIN PROMPT` for Copilot (your
organization's own sign-in page) followed by the MFA page, while the other
apps go straight to `APP`. Edge offers to save the password because you typed
it into a login form in this profile.

## Notes

- **Sharp text with the Flatpak engine.** The windows run under XWayland. Set KDE's
  *Display Configuration → Legacy applications (X11)* to **Apply scaling
  themselves**. Otherwise KDE draws them at 100% and stretches them, which looks
  blurry. `msol` reads that factor (`[Xwayland] Scale` in `kwinrc`) and passes
  it to Edge as `--force-device-scale-factor`. With mixed monitors (125% and
  100%), Edge windows on the 100% monitor appear 25% larger.
- A link opened from an app (for example a document from OneDrive) opens in the
  same shared instance, so it is already signed in.
- The private copy and the Flatpak can use the same profile, but not at the
  same time. Close all Microsoft app windows before you switch engines.

## Development

- CI (`.github/workflows/ci.yml`) runs shellcheck, ruff and checks on
  `apps.conf`, then builds the `.deb` with [nfpm](https://nfpm.goreleaser.com)
  (`packaging/nfpm.yaml`) and test-installs it.
- CodeQL scans the Python, JavaScript and workflow files on every push, on pull
  requests and weekly.
- A release: push a tag such as `v1.0.0`. The release workflow builds the
  `.deb` and the SteamOS tarball, publishes them with a `SHA256SUMS` file, and starts the Pages workflow.
- The APT repository (`https://products.lemche.net/msol/apt`) is rebuilt by the
  Pages workflow from the `.deb` files of all releases (`packaging/apt/build-repo.sh`),
  signed with the `APT_SIGNING_KEY` secret, and test-installed with apt before it
  is published.
- The website is `site/`, published to GitHub Pages when it changes on `main`.
- `main` is protected: changes go in through pull requests that pass CI and CodeQL.

## Contributing

Pull requests are welcome. Sign off your commits (`git commit -s`, the DCO);
see [CONTRIBUTING.md](CONTRIBUTING.md) for the checks every pull request runs.

## Licence

MIT, see [LICENSE](LICENSE).

