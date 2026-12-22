#!/usr/bin/env bash
# Installs msol for the current user on SteamOS (Desktop Mode). No root, and
# nothing outside your home folder, so SteamOS updates leave it in place.
#   ./install.sh              install or upgrade
#   ./install.sh --uninstall  remove msol (keeps your sign-in and settings)
set -euo pipefail

SRC="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
BASE="$HOME/.local/share/msol"          # msol's own data folder (fixed, see msol)
APP="$BASE/app"
VENV="$BASE/venv"
LINK="$HOME/.local/bin/msol"
COMPLETION="$DATA/bash-completion/completions/msol"
PLASMOID="$DATA/plasma/plasmoids/io.github.lemchenet.msol.teams"

die() { echo "msol: $*" >&2; exit 1; }

uninstall() {
  if [[ -x "$APP/msol" ]]; then "$APP/msol" uninstall; fi
  if [[ -L "$LINK" && "$(readlink "$LINK")" == "$APP/msol" ]]; then rm -f "$LINK"; fi
  rm -rf -- "$APP" "$VENV" "$PLASMOID"
  rm -f -- "$COMPLETION"
  echo "Removed msol. Your sign-in, Edge and settings are still in $BASE and ~/.config/msol."
}

case "${1:-}" in
  "") ;;
  --uninstall) uninstall; exit 0 ;;
  *) die "usage: install.sh [--uninstall]" ;;
esac

[[ "$EUID" -ne 0 ]] || die "run this as your normal user, not with sudo"
[[ "$(uname -m)" == x86_64 ]] || die "only x86_64 is supported"
[[ -f "$SRC/msol" && -f "$SRC/VERSION" ]] || die "run install.sh from the unpacked msol-*-steamos folder"
missing=()
for c in python3 curl gpg gpgv bsdtar pgrep; do command -v "$c" >/dev/null || missing+=("$c"); done
(( ${#missing[@]} == 0 )) || die "missing commands: ${missing[*]}"

# PyQt6: use the system's, else a private Python environment next to msol.
if python3 -c 'import PyQt6.QtWidgets' 2>/dev/null; then
  rm -rf -- "$VENV"
elif ! "$VENV/bin/python3" -c 'import PyQt6.QtWidgets' 2>/dev/null; then
  echo "Installing PyQt6 into $VENV (from pypi.org, checksums verified)…"
  rm -rf -- "$VENV"
  python3 -m venv "$VENV"
  "$VENV/bin/python3" -m pip install --quiet --require-hashes --only-binary=:all: -r "$SRC/requirements.txt"
  "$VENV/bin/python3" -c 'import PyQt6.QtWidgets' || die "PyQt6 was installed but does not load"
fi

# Copy first, then swap, so a failed copy leaves the old version working.
mkdir -p "$BASE"
rm -rf -- "$APP.new"
cp -a "$SRC" "$APP.new"
rm -rf -- "$APP"
mv -T "$APP.new" "$APP"

mkdir -p "${LINK%/*}" "${COMPLETION%/*}" "${PLASMOID%/*}"
ln -sfn "$APP/msol" "$LINK"
cp "$APP/bash-completion/msol" "$COMPLETION"
rm -rf -- "$PLASMOID"
cp -a "$APP/plasmoid/io.github.lemchenet.msol.teams" "$PLASMOID"
# Plasma does not have ~/.local/bin on its PATH, so the widget gets the full path.
sed -i "s|\"msol \" + args|\"'$LINK' \" + args|" "$PLASMOID/contents/ui/main.qml"

"$APP/msol" install
echo
echo "msol $(cat "$APP/VERSION") is installed. Open 'Microsoft 365 Launcher' from the application menu."
