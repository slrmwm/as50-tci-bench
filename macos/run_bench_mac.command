#!/bin/bash
# AS50 bench TCI launcher for macOS. WATER ONLY.
# Runs in a Terminal window (pump communication: status lines, events, commands) and, once the program is
# up, opens the control screen http://127.0.0.1:8765/ in the default browser. No --target: nothing is
# infused until F5 on the control screen. While the program runs the Mac does not go to sleep by itself
# (caffeinate -i; closing the lid still sleeps a laptop).
#   run_bench_mac.command                real pump on the first USB-RS232 adapter /dev/cu.* (or $AS50_PORT)
#   run_bench_mac.command --sim          practice with the simulated pump (run_sim_mac.command does this)
#   run_bench_mac.command --model propofol:eleveld ...   extra options go to tci_as50.py
#   run_bench_mac.command --app [--sim]  what the "AS50 TCI 실행"/"연습" apps run: opens a Terminal window
#                                        with this launcher, or, if the program is already running, only
#                                        brings Terminal and the control screen forward, so two programs
#                                        never share the serial port
# Python: the private venv that macos/install.sh makes (../venv); in a folder without one, ~/as50venv.
ROOT=$(cd "$(dirname "$0")/.." && pwd -P)
URL="http://127.0.0.1:8765/"
ONE_LINE="curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash"

answering() { curl -s -o /dev/null --max-time 1 "$URL"; }

# ---------------------------------------------------------------- --app: from the apps in ~/Applications
if [[ "${1:-}" == "--app" ]]; then
  shift
  if pgrep -f "[t]ci_as50.py" >/dev/null; then
    open -a Terminal
    answering && open "$URL"
    exit 0
  fi
  cmd="$ROOT/macos/run_bench_mac.command"
  for a in "$@"; do [[ "$a" == "--sim" ]] && cmd="$ROOT/macos/run_sim_mac.command"; done
  exec open -a Terminal "$cmd"
fi

# ---------------------------------------------------------------- in the Terminal window
printf '\033]0;%s\007' "AS50 TCI"
cd "$ROOT/tci" || exit 1
finish() {  # finish [MESSAGE [EXIT_CODE]]: keep the window open until Enter
  echo; [[ -n "${1:-}" ]] && echo "$1"
  read -r -p "Enter를 누르면 창이 닫힙니다." _
  exit "${2:-0}"
}

PY=""
for c in "$ROOT/venv/bin/python" "$HOME/as50venv/bin/python"; do
  [[ -x "$c" ]] && "$c" -c "import serial" 2>/dev/null && { PY=$c; break; }
done
if [[ -z "$PY" ]]; then
  echo "Python 가상환경($ROOT/venv)이 없거나 쓸 수 없습니다."
  echo "(Homebrew로 Python을 올리거나 지웠다면 그럴 수 있습니다.) 설치 명령을 다시 실행하세요:"
  echo "   $ONE_LINE"
  finish "" 1
fi

if pgrep -f "[t]ci_as50.py" >/dev/null; then
  echo "AS50 TCI가 이미 다른 창에서 실행 중입니다. 그 창과 상태 화면($URL)을 쓰세요."
  answering && open "$URL"
  finish
fi

NEED_PORT=1
for a in "$@"; do [[ "$a" == "--sim" || "$a" == "--port" ]] && NEED_PORT=0; done
if (( NEED_PORT )); then
  PORT=${AS50_PORT:-}
  if [[ -z "$PORT" ]]; then
    # Prolific PL2303 and FTDI (Apple's drivers: cu.usbserial-*), CH340, CP210x, then CDC-ACM devices
    for p in /dev/cu.usbserial* /dev/cu.PL2303* /dev/cu.wchusbserial* /dev/cu.SLAB_USBtoUART* /dev/cu.usbmodem*; do
      [[ -e "$p" ]] && { PORT=$p; break; }
    done
  fi
  if [[ -z "$PORT" ]]; then
    echo "USB-RS232 어댑터가 보이지 않습니다 (/dev/cu.usbserial-…)."
    echo "어댑터를 꽂고 다시 실행하세요. 시스템 정보 › USB에 어댑터가 보이는데 /dev/cu.* 가 없으면 드라이버 문제입니다."
    echo "연습만 하려면 「AS50 TCI 연습」(가상 펌프)을 쓰세요."
    finish "" 1
  fi
  [[ -e "$PORT" ]] || { echo "$PORT 가 없습니다."; finish "" 1; }
  echo "Serial port: $PORT"
  set -- --port "$PORT" "$@"
fi

# open the control screen as soon as the program's web server answers (after WATER for a real pump)
( for _ in $(seq 1 600); do
    sleep 1
    if answering; then open "$URL"; break; fi
  done ) &
OPENER=$!
# no idle sleep while this window runs the program (background jobs of this script ignore Ctrl+C)
caffeinate -i -w $$ &
AWAKE=$!

"$PY" tci_as50.py --model propofol:schnider --conc 10 --max-volume 50 \
    --weight 70 --height 170 --age 50 --sex male "$@"
rc=$?
kill "$OPENER" "$AWAKE" 2>/dev/null
wait "$OPENER" "$AWAKE" 2>/dev/null     # (no "Terminated" lines for them)
finish "프로그램이 끝났습니다 (exit $rc)." "$rc"
