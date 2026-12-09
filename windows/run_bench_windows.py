"""AS50 bench TCI launcher for Windows. WATER ONLY.

The Start menu entries "AS50 TCI 실행" / "AS50 TCI 연습" run this file with the private venv's python
(windows\\install.ps1 makes both). It runs in one console window (pump communication: status lines,
events, commands) and, once the program is up, opens the control screen http://127.0.0.1:8765/ in the
default browser. No --target: nothing is infused until F5 on the control screen.
  run_bench_windows.py                 real pump on the first USB-RS232 adapter (or %AS50_PORT%)
  run_bench_windows.py --sim           practice with the simulated pump
  run_bench_windows.py --model propofol:eleveld ...   extra options go to tci_as50.py
If the program is already running it only opens the control screen, so two programs never share the
serial port. End the program with Ctrl+C in this window (closing the window ends it abruptly).
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import threading
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TCI = os.path.join(ROOT, "tci")
URL = "http://127.0.0.1:8765/"
TITLE = "AS50 TCI"
# USB-RS232 adapters (same list as linux/install.sh): Prolific PL2303, FTDI, CH340, CP210x
ADAPTERS = {0x067B: "PL2303", 0x0403: "FTDI", 0x1A86: "CH340", 0x10C4: "CP210x"}
DEFAULTS = ["--model", "propofol:schnider", "--conc", "10", "--max-volume", "50",
            "--weight", "70", "--height", "170", "--age", "50", "--sex", "male"]   # as run_bench.command


def set_title(t):
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(t)
        except Exception:
            pass


def finish(msg="", rc=0):
    print()
    try:
        input((msg + " " if msg else "") + "Enter를 누르면 창이 닫힙니다.")
    except (EOFError, KeyboardInterrupt):
        pass
    sys.exit(rc)


def answering(timeout=1.0):
    try:
        urllib.request.urlopen(URL, timeout=timeout).close()
        return True
    except Exception:
        return False


def com_key(name):
    m = re.search(r"(\d+)$", name)
    return (name.rstrip("0123456789"), int(m.group(1)) if m else 0)


def pick_port():
    """%AS50_PORT%, else the first known USB-RS232 adapter, else the first other USB serial port.
    Ports without a USB id (Bluetooth links, built-in COM1) are never picked by themselves."""
    if os.environ.get("AS50_PORT"):
        return os.environ["AS50_PORT"], [], ""
    from serial.tools import list_ports
    ports = sorted(list_ports.comports(), key=lambda p: com_key(p.device))
    known = [p for p in ports if p.vid in ADAPTERS]
    usb = [p for p in ports if p.vid is not None and p.vid not in ADAPTERS]
    for p in known + usb:
        return p.device, ports, f"{p.description} ({ADAPTERS.get(p.vid, 'USB')})"
    return None, ports, ""


def main():
    args = sys.argv[1:]
    for f in (sys.stdout, sys.stderr):     # Korean text never stops the launcher, even if output is redirected
        try:
            f.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    set_title(TITLE)
    os.chdir(TCI)
    if answering(0.5):
        print("AS50 TCI가 이미 실행 중입니다. 상태 화면만 엽니다:", URL)
        webbrowser.open(URL)
        finish()
    try:
        import serial  # noqa: F401
    except ImportError:
        finish("pyserial이 없습니다. 설치 명령(windows\\install.cmd)을 다시 실행하세요.", 1)

    if "--sim" not in args and "--port" not in args:
        port, ports, desc = pick_port()
        if not port:
            print("USB-RS232 어댑터가 보이지 않습니다.")
            if ports:
                print("보이는 COM 포트:")
                for p in ports:
                    print(f"   {p.device}  {p.description}")
                print("이 중 펌프 어댑터가 있으면 명령 프롬프트에서 set AS50_PORT=COM3 처럼 정하고 다시 실행하세요.")
            print("어댑터를 꽂고 다시 실행하세요. 장치 관리자의 「포트(COM & LPT)」에 느낌표가 있으면 드라이버 문제입니다.")
            print("연습만 하려면 「AS50 TCI 연습」(가상 펌프)을 쓰세요.")
            finish("", 1)
        print(f"Serial port: {port}" + (f"  {desc}" if desc else ""))
        args = ["--port", port] + args

    stop = threading.Event()

    def opener():   # the control screen, as soon as the web server answers (after WATER for a real pump)
        for _ in range(600):
            if stop.wait(1):
                return
            if answering():
                webbrowser.open(URL)
                return

    threading.Thread(target=opener, daemon=True).start()
    env = dict(os.environ, PYTHONUTF8="1")     # UTF-8 for the program's files and redirected output
    proc = subprocess.Popen([sys.executable, os.path.join(TCI, "tci_as50.py")] + DEFAULTS + args, cwd=TCI, env=env)
    while True:
        try:
            rc = proc.wait()
            break
        except KeyboardInterrupt:
            # Ctrl+C reaches every process in this console: the program stops the pump and exits by
            # itself; this launcher keeps waiting for it
            continue
    stop.set()
    finish(f"프로그램이 끝났습니다 (exit {rc}).", rc)


if __name__ == "__main__":
    main()
