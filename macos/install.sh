#!/usr/bin/env bash
# AS50 TCI (bench, WATER ONLY) - one-time macOS installer (macOS 11 or later, Apple silicon or Intel).
# No administrator password is needed.
#
#   straight from GitHub, in Terminal:  curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash
#   from an unpacked release:           bash macos/install.sh
#
# What it does
#   1. copies the program to ~/as50_tci (AS50_HOME=... to change); logs in ~/as50_tci/tci/logs are kept
#   2. Python 3.9+: uses one that is already installed (python.org, Homebrew, Apple's Command Line Tools);
#      if there is none, downloads a standalone CPython 3.14 (python-build-standalone, the build that uv
#      uses; SHA-256 checked) into ~/as50_tci/python, for this user only, no password. If that download
#      fails: Homebrew (if installed), then the python.org installer (asks for the password once).
#   3. pyserial in a private venv: ~/as50_tci/venv
#   4. apps "AS50 TCI 실행" and "AS50 TCI 연습" (simulated pump) in ~/Applications
#      (Launchpad, Spotlight; drag them to the Dock)
# The setup made by hand before this installer is left alone: ~/as50venv, tci/run_bench.command and the
# folder it runs from are not touched. An "AS50 TCI 실행" app made by tci/install_launcher.command is
# renamed "AS50 TCI 실행 (이전)" and keeps working (a Dock icon for it follows the rename).
# Run it again to update; it skips steps that are already done.
# AS50_SRC_URL=<tar.gz URL> installs another archive (a test build) instead of the v$VERSION tag.
# AS50_PYTHON_FROM=standalone|brew|python.org skips the search for an installed Python and installs it
# that way (used to test those paths).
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
  find_python() {
    local c cands=()
    [[ -n "${AS50_PYTHON:-}" ]] && cands+=("$AS50_PYTHON")
    cands+=("$DEST/python/bin/python3")
    # python.org installs, newest first
    for c in $(ls -d /Library/Frameworks/Python.framework/Versions/3.* 2>/dev/null | sort -t. -k3,3nr); do
      cands+=("$c/bin/python3")
    done
    cands+=(/opt/homebrew/bin/python3 /usr/local/bin/python3)
    c=$(command -v python3 || true)
    [[ -n "$c" && "$c" != /usr/bin/python3 ]] && cands+=("$c")
    # Apple's /usr/bin/python3 is only a stub that opens a "install the command line developer tools"
    # dialog until the Command Line Tools (or Xcode) are installed
    xcode-select -p >/dev/null 2>&1 && cands+=(/usr/bin/python3)
    for c in "${cands[@]}"; do
      if py_ok "$c"; then echo "$c"; return 0; fi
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

  # python.org macOS installer: the newest 3.14.x folder that has one, else a known good one. It installs
  # into /Library/Frameworks, so it needs the administrator password (asked once by sudo).
  install_python_org() {
    local v vers url
    vers=$(curl -fsSL https://www.python.org/ftp/python/ 2>/dev/null |
           sed -n 's/.*href="\(3\.14\.[0-9][0-9]*\)\/".*/\1/p' | sort -t. -k3,3nr | head -4 || true)
    for v in $vers 3.14.11; do
      url="https://www.python.org/ftp/python/$v/python-$v-macos11.pkg"
      curl -fsSL -o "$TMP/python.pkg" "$url" 2>/dev/null || continue
      say "python.org Python $v 설치: 관리자 비밀번호를 한 번 묻습니다."
      sudo installer -pkg "$TMP/python.pkg" -target / || return 1
      py_ok /Library/Frameworks/Python.framework/Versions/3.14/bin/python3 &&
        NEWPY=/Library/Frameworks/Python.framework/Versions/3.14/bin/python3
      return
    done
    return 1
  }

  # ---------------------------------------------------------------- 2-3. Python and pyserial (venv)
  # a working venv from an earlier run is kept as it is, so an update downloads nothing
  VPY=$DEST/venv/bin/python
  if [[ -z "${AS50_PYTHON_FROM:-}" && -x "$VPY" ]] && "$VPY" -c "import serial" 2>/dev/null; then
    echo "   venv: $DEST/venv (그대로 씀: $("$VPY" -c 'import sys, serial; print("python", sys.version.split()[0], "/ pyserial", serial.__version__)'))"
  else
    PY="" NEWPY=""
    case ${AS50_PYTHON_FROM:-} in
      "")         PY=$(find_python || true) ;;
      standalone) install_standalone || true ;;
      brew)       install_brew || true ;;
      python.org) install_python_org || true ;;
      *)          die "AS50_PYTHON_FROM은 standalone, brew, python.org 중 하나입니다." ;;
    esac
    if [[ -z "$PY" && -z "${AS50_PYTHON_FROM:-}" ]]; then
      say "설치된 Python 3.9 이상이 없어서 설치합니다."
      install_standalone || install_brew || install_python_org || true
    fi
    [[ -n "$PY" ]] || PY=$NEWPY
    [[ -n "$PY" ]] && py_ok "$PY" ||
      die "Python을 설치하지 못했습니다. https://www.python.org/downloads/macos/ 에서 Python을 설치한 뒤 이 명령을 다시 실행하세요."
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
