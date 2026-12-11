#!/usr/bin/env bash
# AS50 TCI (bench, WATER ONLY) - one-time macOS installer (macOS 11 or later, Apple silicon or Intel).
# No administrator password is needed.
#
#   straight from GitHub, in Terminal:  curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash
#   from an unpacked release:           bash macos/install.sh
#
# What it does
#   1. copies the program to ~/as50_tci (AS50_HOME=... to change); logs in ~/as50_tci/tci/logs are kept
#   2. Python: its own CPython 3.14 in ~/as50_tci/python (python-build-standalone, the standalone build
#      that uv uses; pinned release, SHA-256 checked), for this user only, no password, the system Python
#      untouched. Only if that download fails: a Homebrew or Command Line Tools Python 3.9+ already on the
#      Mac, else `brew install python`. python.org's macOS Python is not used (see find_python).
#   3. pyserial in a private venv: ~/as50_tci/venv
#   4. apps "AS50 TCI 실행" and "AS50 TCI 연습" (simulated pump) in ~/Applications
#      (Launchpad, Spotlight; drag them to the Dock)
# The setup made by hand before this installer is left alone: ~/as50venv, tci/run_bench.command and the
# folder it runs from are not touched. An "AS50 TCI 실행" app made by tci/install_launcher.command is
# renamed "AS50 TCI 실행 (이전)" and keeps working (a Dock icon for it follows the rename).
# Run it again to update; it skips steps that are already done.
# AS50_SRC_URL=<tar.gz URL> installs another archive (a test build) instead of the v$VERSION tag.
# AS50_PYTHON_FROM=standalone|system|brew forces one way of getting Python (used to test those paths);
# AS50_PYTHON=<python3 path> uses that Python for the venv instead.
set -euo pipefail

# Everything runs inside main(), called on the last line, so that `curl ... | bash` has read the whole
# script before anything runs (a half-downloaded script does nothing). macOS /bin/bash is 3.2: no
# associative arrays, and "${a[@]}" of an empty array is an error under set -u.
main() {
  VERSION=0.8.0
  REPO=slrmwm/as50-tci-bench
  DEST=${AS50_HOME:-$HOME/as50_tci}
  APPS=$HOME/Applications
  MARK="made by as50_tci macos/install.sh"
  ONE_LINE="curl -fsSL https://raw.githubusercontent.com/$REPO/main/macos/install.sh | bash"
  # python-build-standalone release used when no Python is installed (pinned, with its SHA-256 from the
  # release's SHA256SUMS): https://github.com/astral-sh/python-build-standalone/releases/tag/20261210
  PBS_TAG=20261210
  PBS_PY=3.14.11
  PBS_SHA_ARM64=334feac5d2522e08982532b4f58c848ab412234ca674c07774b6444d436dae8c
  PBS_SHA_X86_64=2202372a394f7df59914af75589cc206252681c3884cbc64d0bb379c7a8a7547

  say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
  die() { printf '\033[31m오류: %s\033[0m\n' "$*" >&2; exit 1; }

  [[ $(uname -s) == Darwin ]] || die "macOS용 설치기입니다. Linux는 linux/install.sh를 쓰세요."
  [[ $(id -u) -ne 0 ]] || die "sudo 없이, 평소 사용자로 실행하세요."
  command -v curl >/dev/null || die "curl이 필요합니다."

  # ---------------------------------------------------------------- 1. source and copy
  SRC=""
  if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
    cand=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)
    [[ -f "$cand/tci/tci_as50.py" ]] && SRC=$cand
  fi
  TMP=$(mktemp -d)
  trap 'rm -rf "$TMP"' EXIT
  if [[ -z "$SRC" ]]; then
    say "AS50 TCI v$VERSION 내려받는 중 (github.com/$REPO)"
    mkdir "$TMP/src"
    curl -fsSL "${AS50_SRC_URL:-https://github.com/$REPO/archive/refs/tags/v$VERSION.tar.gz}" | tar -xzf - -C "$TMP/src" ||
      die "내려받기 실패 (인터넷 연결을 확인하세요)."
    SRC=$(find "$TMP/src" -mindepth 1 -maxdepth 1 -type d | head -1)
    [[ -n "$SRC" && -f "$SRC/tci/tci_as50.py" ]] || die "내려받은 파일에 tci/tci_as50.py가 없습니다."
  fi
  ver=$(sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' "$SRC/tci/tci_as50.py")

  mkdir -p "$DEST"
  DEST=$(cd "$DEST" && pwd -P)
  if [[ "$SRC" != "$DEST" ]]; then
    say "프로그램 복사: $DEST (v$ver)"
    # merges into an existing folder: files it does not copy (tci/logs, venv, python) stay
    (cd "$SRC" && tar --exclude .git --exclude .git.nosync --exclude .git-rewrite --exclude .github \
        --exclude ./tci/logs --exclude ./venv --exclude ./python --exclude __pycache__ --exclude .DS_Store \
        -cf - .) | (cd "$DEST" && tar -xf -) || die "복사 실패"
  else
    say "설치 폴더에서 실행 중: $DEST (v$ver)"
  fi
  chmod +x "$DEST/macos/"*.command "$DEST/macos/"*.sh
  # a release unpacked from a browser download carries the quarantine flag, and Terminal would then
  # refuse to open the .command launchers; this copy was installed on purpose
  xattr -dr com.apple.quarantine "$DEST" 2>/dev/null || true

  # ---------------------------------------------------------------- 2. finding or installing Python
  # usable: a real Python 3.9+ with venv and ensurepip
  py_ok() { [[ -x "$1" ]] && "$1" -c 'import sys, venv, ensurepip; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1; }
  # A Python already on the Mac, for when the standalone download fails: Homebrew, python3 on PATH, then
  # Apple's Command Line Tools python3 (/usr/bin/python3 is only a stub that opens an "install the
  # command line developer tools" dialog until they are installed, so it is tried only if they are).
  # python.org's macOS Python (/Library/Frameworks/Python.framework, also behind /usr/local/bin/python3)
  # is skipped: on GitHub's Macs (2026-12-11) this program's control loop ran several times slower with
  # python.org 3.14.11 and 3.15.2 while the status-screen server was up (the simulated pump timed out),
  # and normally with the same versions from Homebrew or python-build-standalone.
  find_python() {
    local c
    for c in /opt/homebrew/bin/python3 /usr/local/bin/python3 "$(command -v python3 || true)" /usr/bin/python3; do
      [[ -n "$c" ]] || continue
      if [[ "$c" == /usr/bin/python3 ]]; then xcode-select -p >/dev/null 2>&1 || continue; fi
      py_ok "$c" || continue
      case $("$c" -c 'import sys; print(sys.base_prefix)' 2>/dev/null) in
        /Library/Frameworks/Python.framework/*) continue ;;
      esac
      echo "$c"; return 0
    done
    return 1
  }

  install_standalone() {
    local arch sha name
    case $(uname -m) in
      arm64)  arch=aarch64; sha=$PBS_SHA_ARM64 ;;
      x86_64) arch=x86_64;  sha=$PBS_SHA_X86_64 ;;
      *) return 1 ;;
    esac
    name="cpython-$PBS_PY+$PBS_TAG-$arch-apple-darwin-install_only.tar.gz"
    say "Python $PBS_PY 내려받는 중 (python-build-standalone, 이 사용자만, 비밀번호 없이)"
    curl -fL --progress-bar -o "$TMP/py.tar.gz" \
      "https://github.com/astral-sh/python-build-standalone/releases/download/$PBS_TAG/${name/+/%2B}" || return 1
    if [[ "$(shasum -a 256 "$TMP/py.tar.gz" | cut -d' ' -f1)" != "$sha" ]]; then
      echo "   내려받은 Python의 SHA-256이 맞지 않아 쓰지 않습니다."; return 1
    fi
    rm -rf "$TMP/py" "$DEST/python.new" && mkdir "$TMP/py"
    tar -xzf "$TMP/py.tar.gz" -C "$TMP/py" && mv "$TMP/py/python" "$DEST/python.new" || return 1
    rm -rf "$DEST/python" && mv "$DEST/python.new" "$DEST/python"
    xattr -dr com.apple.quarantine "$DEST/python" 2>/dev/null || true
    py_ok "$DEST/python/bin/python3" && NEWPY=$DEST/python/bin/python3
  }

  install_brew() {
    local b
    b=$(command -v brew || true)
    [[ -z "$b" && -x /opt/homebrew/bin/brew ]] && b=/opt/homebrew/bin/brew
    [[ -z "$b" && -x /usr/local/bin/brew ]] && b=/usr/local/bin/brew
    [[ -n "$b" ]] || return 1
    say "Homebrew로 Python 설치 (brew install python)"
    HOMEBREW_NO_AUTO_UPDATE=1 "$b" install python || return 1
    py_ok "$("$b" --prefix)/bin/python3" && NEWPY=$("$b" --prefix)/bin/python3
  }

  # ---------------------------------------------------------------- 2-3. Python and pyserial (venv)
  # a working venv from an earlier run is kept as it is, so an update downloads nothing
  VPY=$DEST/venv/bin/python
  if [[ -z "${AS50_PYTHON_FROM:-}" && -x "$VPY" ]] && "$VPY" -c "import serial" 2>/dev/null; then
    echo "   venv: $DEST/venv (그대로 씀: $("$VPY" -c 'import sys, serial; print("python", sys.version.split()[0], "/ pyserial", serial.__version__)'))"
  else
    PY="" NEWPY=""
    case ${AS50_PYTHON_FROM:-} in
      "")
        if [[ -n "${AS50_PYTHON:-}" ]]; then PY=$AS50_PYTHON
        elif py_ok "$DEST/python/bin/python3"; then PY=$DEST/python/bin/python3
        elif install_standalone; then PY=$NEWPY
        else
          PY=$(find_python || true)
          if [[ -n "$PY" ]]; then echo "   Python을 내려받지 못해 이 Mac에 있는 Python을 씁니다."
          elif install_brew; then PY=$NEWPY
          fi
        fi ;;
      standalone) install_standalone && PY=$NEWPY ;;
      system)     PY=$(find_python || true) ;;
      brew)       install_brew && PY=$NEWPY ;;
      *)          die "AS50_PYTHON_FROM은 standalone, system, brew 중 하나입니다." ;;
    esac
    [[ -n "$PY" ]] && py_ok "$PY" ||
      die "Python을 준비하지 못했습니다. 인터넷 연결을 확인하고 이 명령을 다시 실행하세요."
    echo "   python: $PY ($("$PY" -c 'import sys; print(sys.version.split()[0])'))"
    say "pyserial 설치: $DEST/venv (인터넷 필요)"
    rm -rf "$DEST/venv"
    "$PY" -m venv "$DEST/venv" || die "venv를 만들지 못했습니다."
    "$VPY" -m pip install --quiet --disable-pip-version-check pyserial || die "pyserial 설치 실패 (인터넷 연결을 확인하세요)."
  fi

  # ---------------------------------------------------------------- 4. apps in ~/Applications
  mkdir -p "$APPS"
  # an "AS50 TCI 실행" app made by tci/install_launcher.command runs the bench folder it was made from
  # (with ~/as50venv): keep it under another name instead of replacing it
  old="$APPS/AS50 TCI 실행.app"
  if [[ -e "$old" ]] && ! grep -qF "$MARK" "$old/Contents/MacOS/launcher" 2>/dev/null; then
    keep="$APPS/AS50 TCI 실행 (이전).app"
    [[ -e "$keep" ]] && keep="$APPS/AS50 TCI 실행 (이전 $(date +%Y%m%d-%H%M%S)).app"
    mv "$old" "$keep"
    from=$(sed -n 's/^# generated by install_launcher.command; bench folder: //p' "$keep/Contents/MacOS/launcher" 2>/dev/null || true)
    echo "   전에 만든 실행 앱은 「$(basename "$keep" .app)」로 이름만 바꿔 남겼습니다${from:+ (실행 폴더: $from)}."
  fi
  make_app() {  # make_app NAME ID SIM_ARG
    local app="$APPS/$1.app"
    rm -rf "$app"
    mkdir -p "$app/Contents/MacOS" "$app/Contents/Resources"
    cat > "$app/Contents/Info.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>CFBundleExecutable</key><string>launcher</string>
<key>CFBundleIdentifier</key><string>$2</string>
<key>CFBundleName</key><string>$1</string>
<key>CFBundleDisplayName</key><string>$1</string>
<key>CFBundleIconFile</key><string>AppIcon</string>
<key>CFBundlePackageType</key><string>APPL</string>
<key>CFBundleShortVersionString</key><string>$ver</string>
<key>CFBundleVersion</key><string>$ver</string>
<key>LSMinimumSystemVersion</key><string>11.0</string>
<key>LSUIElement</key><true/>
</dict></plist>
EOF
    printf '%s\n' "#!/bin/bash" "# $1 (AS50 TCI v$ver), $MARK; program folder: $DEST" \
      "exec \"$DEST/macos/run_bench_mac.command\" --app$3" > "$app/Contents/MacOS/launcher"
    chmod +x "$app/Contents/MacOS/launcher"
    cp "$DEST/macos/as50-tci.icns" "$app/Contents/Resources/AppIcon.icns"
    touch "$app"
    # tell Launchpad/Spotlight about the new or changed app
    /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister \
      -f "$app" >/dev/null 2>&1 || true
  }
  make_app "AS50 TCI 실행" org.as50.tci.run ""
  make_app "AS50 TCI 연습" org.as50.tci.sim " --sim"

  # ---------------------------------------------------------------- check
  say "확인"
  "$VPY" -c "import serial, sys; print('   python', sys.version.split()[0], '/ pyserial', serial.__version__)"
  "$VPY" "$DEST/tci/tci_as50.py" --version | sed 's/^/   /'
  found=0
  for p in /dev/cu.usbserial* /dev/cu.PL2303* /dev/cu.wchusbserial* /dev/cu.SLAB_USBtoUART* /dev/cu.usbmodem*; do
    [[ -e "$p" ]] || continue
    echo "   어댑터: $p"; found=1
  done
  (( found )) || echo "   어댑터: 없음 (USB-RS232 어댑터를 꽂으면 /dev/cu.usbserial-… 로 보입니다)"
  echo
  echo "설치 끝. Launchpad나 Spotlight(⌘+Space)에서 「AS50 TCI 실행」 또는 「AS50 TCI 연습」(가상 펌프)을 고르세요."
  echo "   앱 위치: $APPS (Dock에 끌어다 두면 한 번 클릭으로 실행)"
  echo "터미널에서는: \"$DEST/macos/run_bench_mac.command\"   (연습: --sim)"
  echo "기록: $DEST/tci/logs"
  echo "업데이트: 같은 명령을 다시 실행  ($ONE_LINE)"
}

main "$@"
