#!/usr/bin/env bash
# AS50 bench TCI launcher for Linux (Omarchy/Hyprland and other desktops). WATER ONLY.
# The "AS50 TCI 실행" app entry runs this. It opens one terminal window (pump communication: status lines,
# events, commands) and, once the program is up, the control screen http://127.0.0.1:8765/ in the browser.
# No --target: nothing is infused until F5 on the control screen.
#   run_bench_linux.sh                 real pump on the first /dev/ttyUSB* or /dev/ttyACM* (or $AS50_PORT)
#   run_bench_linux.sh --sim           practice with the simulated pump
#   run_bench_linux.sh --model propofol:eleveld ...   extra options go to tci_as50.py
# If the program is already running it only brings the windows forward, so two programs never share
# the serial port.
ROOT=$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)
URL="http://127.0.0.1:8765/"
APP_ID="org.as50.tci"
TITLE="AS50 TCI"

# Hyprland (Omarchy): focus the first window whose class or title matches, via its address, as
# omarchy-launch-or-focus does. Hyprland 0.57 window rules need the whole title, so match in Python.
hypr_focus() {  # hypr_focus class|title PREFIX
  command -v hyprctl >/dev/null || return 1
  local a
  a=$(hyprctl clients -j 2>/dev/null | python3 -c 'import json, sys
k, p = sys.argv[1], sys.argv[2]
print(next((c["address"] for c in json.load(sys.stdin) if c.get(k, "").startswith(p)), ""))' "$1" "$2" 2>/dev/null)
  [[ -n "$a" ]] || return 1
  hyprctl dispatch "hl.dsp.focus({ window = \"address:$a\" })" >/dev/null 2>&1 ||
    hyprctl dispatch focuswindow "address:$a" >/dev/null 2>&1
}
# control screen: bring an open "AS50 TCI Monitor" browser window forward (it reconnects by itself),
# otherwise open it in the default browser
show_screen() { hypr_focus title "AS50 TCI Monitor" || xdg-open "$URL" >/dev/null 2>&1; }

# ---------------------------------------------------------------- outer: open the terminal window
if [[ "${1:-}" != "--inner" ]]; then
  if pgrep -f "[t]ci_as50.py" >/dev/null; then
    hypr_focus class "$APP_ID"
    show_screen
    exit 0
  fi
  self=$(readlink -f "${BASH_SOURCE[0]}")
  if command -v xdg-terminal-exec >/dev/null; then
    exec xdg-terminal-exec --app-id="$APP_ID" --title="$TITLE" -e "$self" --inner "$@"
  fi
  for t in ghostty alacritty kitty foot wezterm gnome-terminal konsole xfce4-terminal xterm; do
    command -v "$t" >/dev/null || continue
    case $t in
      ghostty)        exec ghostty --class="$APP_ID" --title="$TITLE" -e "$self" --inner "$@" ;;
      alacritty)      exec alacritty --class "$APP_ID" --title "$TITLE" -e "$self" --inner "$@" ;;
      kitty)          exec kitty --class "$APP_ID" --title "$TITLE" "$self" --inner "$@" ;;
      foot)           exec foot --app-id="$APP_ID" --title="$TITLE" "$self" --inner "$@" ;;
      wezterm)        exec wezterm start --class "$APP_ID" -- "$self" --inner "$@" ;;
      gnome-terminal) exec gnome-terminal --title="$TITLE" -- "$self" --inner "$@" ;;
      *)              exec "$t" -T "$TITLE" -e "$self" --inner "$@" ;;
    esac
  done
  # no terminal found: run here
  exec "$self" --inner "$@"
fi
shift

# ---------------------------------------------------------------- inner: runs in the terminal window
printf '\033]0;%s\007' "$TITLE"
cd "$ROOT/tci" || exit 1
finish() { echo; read -r -p "$1 Enter를 누르면 창이 닫힙니다." _; exit "${2:-0}"; }

# the distribution's python with its pyserial package first (kept up to date by the package manager),
# else the private venv that install.sh makes when the package could not be installed
PY=""
for c in python3 "$ROOT/venv/bin/python"; do
  command -v "$c" >/dev/null && "$c" -c "import serial" 2>/dev/null && { PY=$c; break; }
done
[[ -n "$PY" ]] || finish "pyserial이 없습니다. linux/install.sh를 다시 실행하세요." 1

SIM=0
for a in "$@"; do [[ "$a" == "--sim" ]] && SIM=1; done
if (( ! SIM )); then
  PORT=${AS50_PORT:-}
  if [[ -z "$PORT" ]]; then
    for p in /dev/ttyUSB* /dev/ttyACM*; do [[ -e "$p" ]] && { PORT=$p; break; }; done
  fi
  if [[ -z "$PORT" ]]; then
    echo "USB-RS232 어댑터가 보이지 않습니다 (/dev/ttyUSB*, /dev/ttyACM*)."
    echo "어댑터를 꽂고 다시 실행하세요. 연습만 하려면 「AS50 TCI 연습」(가상 펌프)을 쓰세요."
    finish "" 1
  fi
  if [[ ! -r "$PORT" || ! -w "$PORT" ]]; then
    ls -l "$PORT"
    echo "$PORT 를 열 권한이 없습니다."
    echo "linux/install.sh를 실행했는데도 그렇다면 로그아웃 후 다시 로그인하세요 (uucp/dialout 그룹)."
    finish "" 1
  fi
  echo "Serial port: $PORT"
  set -- --port "$PORT" "$@"
fi

# open the control screen as soon as the program's web server answers (after WATER for a real pump)
( for _ in $(seq 1 600); do
    sleep 1
    if "$PY" -c "import urllib.request as u; u.urlopen('$URL', timeout=1)" 2>/dev/null; then
      show_screen; break
    fi
  done ) &
OPENER=$!

"$PY" tci_as50.py --model propofol:schnider --conc 10 --max-volume 50 \
    --weight 70 --height 170 --age 50 --sex male "$@"
rc=$?
kill "$OPENER" 2>/dev/null
finish "프로그램이 끝났습니다 (exit $rc)." "$rc"
