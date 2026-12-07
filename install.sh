#!/bin/bash
# Public bootstrap. No system Python, Git, npm or administrator access required.
set -euo pipefail
umask 077
RELEASE='v0.1.0-alpha.8'
VERSION='0.1.0a8'
SOURCE_SHA='6bf5d0d1e508337ace50f53d0dcdfabdffb16ed5fe0e430a6d236e424293dda5'
UV_VERSION='0.13.13'
ROOT="${DOT_COMPANION_INSTALL_ROOT:-$HOME/.local/share/dot-companion}"
NO_OPEN=0
LOCAL_SOURCE=''
while [ "$#" -gt 0 ]; do
  case "$1" in
    --no-open) NO_OPEN=1; shift ;;
    --root|--source) [ "$#" -ge 2 ] || { echo "Missing value for $1" >&2; exit 2; }; if [ "$1" = --root ]; then ROOT="$2"; else LOCAL_SOURCE="$2"; fi; shift 2 ;;
    --help) echo 'Dot Companion setup: bash install.sh [--no-open] [--root PATH] [--source REVIEWED_SOURCE]'; exit 0 ;;
    *) echo "Unknown option: $1. Use --help." >&2; exit 2 ;;
  esac
done
case "$ROOT" in /*) ;; *) echo 'Choose an absolute installation path.' >&2; exit 2 ;; esac
case "$(uname -s):$(uname -m)" in
  Darwin:arm64) TARGET='aarch64-apple-darwin'; UV_SHA='9e859ab62a9ad9a37ad8f33bb6982fd1529f1d6cd166355b77eb30fec703a5e5' ;;
  Darwin:x86_64) TARGET='x86_64-apple-darwin'; UV_SHA='3d03adbdd9f943190a6cc21042396d084f5389a2f2fdeea947616ed8f39d90f5' ;;
  *) echo 'This installer currently supports Apple Silicon and Intel Macs. On Windows use install.ps1. Linux users can use the documented Python source install.' >&2; exit 1 ;;
esac
for tool in curl tar shasum; do command -v "$tool" >/dev/null || { echo "Setup needs $tool. Install it and retry." >&2; exit 1; }; done
mkdir -p "$ROOT"
TEMP_DIR=$(mktemp -d "${TMPDIR:-/tmp}/dot-companion-setup.XXXXXX")
cleanup() { rm -rf -- "$TEMP_DIR"; }
trap cleanup EXIT
trap 'echo "Setup paused. Please retry the same command. Existing conversations are preserved." >&2' ERR
download() { curl --fail --location --silent --show-error --retry 3 --connect-timeout 20 --proto '=https' --tlsv1.2 "$1" -o "$2"; }
verify() { local actual; actual=$(shasum -a 256 "$1"); [ "${actual%% *}" = "$2" ] || { echo 'Download checksum did not match. Nothing from this download was executed. Please retry.' >&2; return 1; }; }
printf '\n  Dot Companion\n  A little setup. A companion of your own.\n\n'
printf '  [1/4] Preparing a private Python runtime…\n'
download "https://github.com/astral-sh/uv/releases/download/$UV_VERSION/uv-$TARGET.tar.gz" "$TEMP_DIR/uv.tar.gz"
verify "$TEMP_DIR/uv.tar.gz" "$UV_SHA"
tar -xzf "$TEMP_DIR/uv.tar.gz" -C "$TEMP_DIR"
UV="$TEMP_DIR/uv-$TARGET/uv"
export UV_PYTHON_INSTALL_DIR="$ROOT/python"
export UV_CACHE_DIR="$TEMP_DIR/uv-cache"
export UV_PYTHON_BIN_DIR="$TEMP_DIR/python-bin"
"$UV" python install 3.13 --no-progress >"$ROOT/python-install.log" 2>&1 || { echo "Python setup needs attention. See $ROOT/python-install.log" >&2; exit 1; }
PYTHON=$("$UV" python find --managed-python 3.13)
printf '  [2/4] Downloading and verifying Companion…\n'
if [ -n "$LOCAL_SOURCE" ]; then
  SOURCE="$LOCAL_SOURCE"
  RELEASE_ID=''
  printf '        Using your explicitly selected local source.\n'
else
  download "https://github.com/usedotai/dot-companion/releases/download/$RELEASE/dot_companion-$VERSION.tar.gz" "$TEMP_DIR/companion.tar.gz"
  verify "$TEMP_DIR/companion.tar.gz" "$SOURCE_SHA"
  "$PYTHON" -c 'import sys,tarfile; a=tarfile.open(sys.argv[1]); entries=a.getmembers(); assert all(x.isfile() or x.isdir() for x in entries), "Unexpected archive member"; a.extractall(sys.argv[2], filter="data")' "$TEMP_DIR/companion.tar.gz" "$TEMP_DIR/source"
  SOURCE="$TEMP_DIR/source/dot_companion-$VERSION"
  RELEASE_ID="$SOURCE_SHA"
fi
printf '  [3/4] Installing your companion…\n        First setup can take a few minutes.\n'
"$PYTHON" "$SOURCE/scripts/install.py" --source "$SOURCE" --root "$ROOT" --release-id "$RELEASE_ID"
printf '\n  [4/4] Ready to meet your companion.\n\n'
printf '  Next: choose a name and character, then connect a model.\n'
printf '  Computer and browser access can be enabled when you need them.\n'
printf '  Reopen anytime: "%s/dot-companion" --open\n\n' "$ROOT"
if [ "$NO_OPEN" -eq 0 ]; then
  printf '  Opening onboarding. Keep this Terminal window open while Companion runs.\n\n'
  "$ROOT/dot-companion" --open
fi
