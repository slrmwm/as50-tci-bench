#!/usr/bin/env bash
# AS50 TCI (bench, WATER ONLY) — one-time Linux installer. Made for Omarchy/Arch; Debian/Ubuntu and
# Fedora work on a best-effort basis.
#
#   from an unpacked release:  bash linux/install.sh
#   straight from GitHub:      curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/linux/install.sh | bash
#
# What it does
#   1. copies the program to ~/as50_tci (AS50_HOME=... to change); logs in ~/as50_tci/tci/logs are kept
#   2. once, with sudo (one password prompt):
#      - python + pyserial from the distribution (pacman python-pyserial / apt python3-serial / dnf python3-pyserial)
#      - udev rule /etc/udev/rules.d/70-as50-tci-serial.rules: the logged-in user may open USB-RS232
#        adapters (Prolific PL2303, FTDI, CH340, CP210x) without re-login
#      - adds you to the serial group (uucp on Arch, dialout elsewhere) as a fallback
#   3. app entries "AS50 TCI 실행" and "AS50 TCI 연습" (simulated pump) for the app launcher (Omarchy: Super+Space)
# Run it again to update; it skips steps that are already done.
# AS50_SRC_URL=<tar.gz URL> installs from another archive (a test build) instead of the v$VERSION tag.
set -euo pipefail

# Everything runs inside main(), called on the last line, so that `curl ... | bash` has read the whole
# script before anything runs (a half-downloaded script does nothing).
main() {
  VERSION=0.6.0
  REPO=slrmwm/as50-tci-bench
  DEST=${AS50_HOME:-$HOME/as50_tci}
  RULE=/etc/udev/rules.d/70-as50-tci-serial.rules
  APPS=${XDG_DATA_HOME:-$HOME/.local/share}/applications
  ICONS=${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps

  say() { printf '\033[1m==> %s\033[0m\n' "$*"; }
  die() { printf '\033[31m오류: %s\033[0m\n' "$*" >&2; exit 1; }

  [[ $(id -u) -ne 0 ]] || die "root가 아닌 평소 사용자로 실행하세요 (필요할 때 sudo를 묻습니다)."

  # ---------------------------------------------------------------- 1. source and copy
  SRC=""
  if [[ -n "${BASH_SOURCE[0]:-}" && -f "${BASH_SOURCE[0]}" ]]; then
    cand=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)
    [[ -f "$cand/tci/tci_as50.py" ]] && SRC=$cand
  fi
  TMP=""
  if [[ -z "$SRC" ]]; then
    command -v curl >/dev/null || die "curl이 필요합니다."
    TMP=$(mktemp -d)
    trap 'rm -rf "$TMP"' EXIT
    say "AS50 TCI v$VERSION 내려받는 중 (github.com/$REPO)"
    curl -fsSL "${AS50_SRC_URL:-https://github.com/$REPO/archive/refs/tags/v$VERSION.tar.gz}" | tar -xz -C "$TMP"
    SRC=$(find "$TMP" -mindepth 1 -maxdepth 1 -type d | head -1)
    [[ -f "$SRC/tci/tci_as50.py" ]] || die "내려받은 파일에 tci/tci_as50.py가 없습니다."
  fi
  ver=$(sed -n 's/^__version__ = "\([^"]*\)".*/\1/p' "$SRC/tci/tci_as50.py")

  if [[ "$(readlink -f "$SRC")" != "$(readlink -f "$DEST" 2>/dev/null || echo "$DEST")" ]]; then
    say "프로그램 복사: $DEST (v$ver)"
    mkdir -p "$DEST"
    tar -C "$SRC" --exclude=.git --exclude=.git.nosync --exclude=.git-rewrite --exclude='tci/logs' \
        --exclude='__pycache__' --exclude='.DS_Store' -cf - . | tar -C "$DEST" -xf -
  else
    say "설치 폴더에서 실행 중: $DEST (v$ver)"
  fi
  chmod +x "$DEST/linux/"*.sh

  # ---------------------------------------------------------------- 2. system part (one sudo)
  if getent group uucp >/dev/null; then GRP=uucp; elif getent group dialout >/dev/null; then GRP=dialout; else GRP=""; fi

  # the rule text starts at column 0 on purpose (it is written to the file as is)
  RULE_TEXT='# AS50 TCI bench: the logged-in user may open USB-RS232 adapters (installed by as50_tci/linux/install.sh)
SUBSYSTEM=="tty", ATTRS{idVendor}=="067b", TAG+="uaccess"
SUBSYSTEM=="tty", ATTRS{idVendor}=="0403", TAG+="uaccess"
SUBSYSTEM=="tty", ATTRS{idVendor}=="1a86", TAG+="uaccess"
SUBSYSTEM=="tty", ATTRS{idVendor}=="10c4", TAG+="uaccess"'

  root_steps=()
  pkg_note=""
  if ! python3 -c "import serial" 2>/dev/null; then
    if command -v pacman >/dev/null; then
      root_steps+=("pacman -S --needed --noconfirm python python-pyserial"); pkg_note="python-pyserial"
    elif command -v apt-get >/dev/null; then
      root_steps+=("apt-get install -y python3 python3-serial"); pkg_note="python3-serial"
    elif command -v dnf >/dev/null; then
      root_steps+=("dnf install -y python3 python3-pyserial"); pkg_note="python3-pyserial"
    fi
  fi
  if [[ "$(cat "$RULE" 2>/dev/null)" != "$RULE_TEXT" ]]; then
    root_steps+=("printf '%s\n' \"\$AS50_RULE\" > $RULE && chmod 644 $RULE && udevadm control --reload && udevadm trigger --subsystem-match=tty --action=change")
  fi
  if [[ -n "$GRP" ]] && ! id -nG "$USER" | tr ' ' '\n' | grep -qx "$GRP"; then
    root_steps+=("usermod -aG $GRP $USER")
  fi

  if (( ${#root_steps[@]} )); then
    say "관리자 비밀번호를 한 번 묻습니다. 할 일:"
    [[ -n "$pkg_note" ]] && echo "   - 패키지 설치: $pkg_note"
    printf '%s\n' "${root_steps[@]}" | grep -q udevadm && echo "   - USB-RS232 어댑터 권한 규칙: $RULE"
    printf '%s\n' "${root_steps[@]}" | grep -q usermod && echo "   - $USER 를 $GRP 그룹에 추가 (다음 로그인부터)"
    script=$(printf '%s\n' "set -e" "${root_steps[@]}")
    sudo env AS50_RULE="$RULE_TEXT" bash -c "$script" || die "sudo 단계가 실패했습니다."
  else
    say "시스템 설정은 이미 되어 있습니다."
  fi

  # pyserial still missing (unknown distribution or offline package install): private venv + pip
  if [[ -x "$DEST/venv/bin/python" ]] && "$DEST/venv/bin/python" -c "import serial" 2>/dev/null; then
    :
  elif ! python3 -c "import serial" 2>/dev/null; then
    say "배포판 패키지로 pyserial을 못 넣어서 $DEST/venv 에 설치합니다 (인터넷 필요)."
    python3 -m venv "$DEST/venv" && "$DEST/venv/bin/pip" install --quiet pyserial || die "pyserial 설치 실패"
  fi

  # ---------------------------------------------------------------- 3. app entries
  mkdir -p "$APPS" "$ICONS"
  cp "$DEST/linux/as50-tci.svg" "$ICONS/as50-tci.svg"
  entry() {  # file name comment args
    printf '%s\n' "[Desktop Entry]" "Type=Application" "Version=1.0" "Name=$2" "Comment=$3" \
      "Exec=\"$DEST/linux/run_bench_linux.sh\"$4" "Icon=as50-tci" "Terminal=false" \
      "Categories=Science;MedicalSoftware;" "Keywords=AS50;TCI;Baxter;pump;propofol;" \
      "StartupNotify=false" > "$APPS/$1"
  }
  entry as50-tci.desktop "AS50 TCI 실행" "Baxter AS50 벤치 TCI (물 시험 전용, 환자 사용 금지)" ""
  entry as50-tci-sim.desktop "AS50 TCI 연습" "가상 펌프(시뮬레이터)로 AS50 TCI 연습, 펌프 없이" " --sim"
  command -v update-desktop-database >/dev/null && update-desktop-database "$APPS" >/dev/null 2>&1 || true
  command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q -t "${ICONS%/scalable/apps}" 2>/dev/null || true

  # ---------------------------------------------------------------- check
  say "확인"
  PY=python3  # same choice as run_bench_linux.sh: the distribution's python if it has pyserial, else the venv
  python3 -c "import serial" 2>/dev/null || PY="$DEST/venv/bin/python"
  "$PY" -c "import serial, sys; print('   python', sys.version.split()[0], '/ pyserial', serial.__version__)"
  "$PY" "$DEST/tci/tci_as50.py" --version | sed 's/^/   /'
  for p in /dev/ttyUSB* /dev/ttyACM*; do
    [[ -e "$p" ]] || continue
    if [[ -r "$p" && -w "$p" ]]; then echo "   어댑터 $p: 열 수 있음"; else echo "   어댑터 $p: 아직 권한 없음 (어댑터를 뽑았다 꽂거나 다시 로그인)"; fi
  done
  echo
  echo "설치 끝. 앱 실행기(Omarchy: Super+Space)에서 「AS50 TCI 실행」 또는 「AS50 TCI 연습」(가상 펌프)을 고르세요."
  echo "터미널에서는: $DEST/linux/run_bench_linux.sh   (연습: --sim)"
  echo "로그: $DEST/tci/logs"
}

main "$@"
