#!/bin/zsh
# AS50 bench TCI launcher (WATER ONLY). Double-click in Finder, or: open run_bench.command
# Opens this Terminal window (pump communication: status lines, events, commands) and, once the
# program is up, the control screen http://127.0.0.1:8765/ in the default browser.
# No --target: nothing is infused until F5 on the control screen. Extra options are passed through,
# e.g.  ./run_bench.command --model propofol:eleveld
cd "${0:A:h}" || exit 1
PORT=${AS50_PORT:-$(ls /dev/cu.usbserial* 2>/dev/null | head -1)}
if [[ -z "$PORT" ]]; then
  echo "No /dev/cu.usbserial* device: check the USB-RS232 adapter."; read -k1 "?Press any key to close"; exit 1
fi
echo "Serial port: $PORT"
# open the control screen as soon as the program's web server answers (it starts after WATER)
( for i in {1..600}; do
    sleep 1
    if curl -s -o /dev/null --max-time 1 http://127.0.0.1:8765/; then open "http://127.0.0.1:8765/"; break; fi
  done ) &!
~/as50venv/bin/python tci_as50.py --port "$PORT" --model propofol:schnider --conc 10 --max-volume 50 \
    --weight 70 --height 170 --age 50 --sex male "$@"
echo
read -k1 "?Program ended. Press any key to close this window."
