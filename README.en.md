# AS50 TCI Bench Controller

> **⚠️ For bench testing with water only. Never connect this to a patient.**
> This is an unvalidated research prototype. The AS50 Programmer's Manual places responsibility for validating remote-control software on the user.
>
> **BENCH / WATER ONLY. NEVER CONNECT TO A PATIENT. Not validated for clinical use.**

A controller that reproduces target-controlled infusion (TCI) with a Baxter Auto Syringe AS50 pump, driven from a Mac, Linux or Windows laptop over RS-232. The calculation is a Python port of the [stanpumpR](https://github.com/StevenLShafer/stanpumpR) TCI algorithm (Shafer & Gregg 1992). The status-screen layout and shortcut keys borrow from Asan Pump 2.1.5.

Current version: **0.9.0** ([CHANGELOG](CHANGELOG.md)) · [한국어 README](README.md) · [Detailed guide (Korean)](tci/README_TCI.md)

![Propofol Schnider effect-site TCI: target lowered from 3 to 2.5 mcg/mL, BIS records shown as vertical lines](docs/screenshots/01-main-one-pump.png)

## Screens

The screenshots were taken from the simulator (`--sim --speed 20`) in a 1440×900 browser window. The values are simulated water-test values; there is no patient data.

| | |
|---|---|
| <img src="docs/screenshots/09-two-pumps.png" width="430"><br>**Two pumps**: propofol + remifentanil, each with its own graphs and value panel | <img src="docs/screenshots/03-bis-f9.png" width="430"><br>**BIS button (bottom right, F9)**: type the number and press Enter. With two pumps, the record goes to both record sheets with each pump's Ce |
| <img src="docs/screenshots/02-pump-reset-banner.png" width="430"><br>**Pump reset**: a pump still holding TVI, rate and VTBI from an earlier session shows a banner | <img src="docs/screenshots/07-time-window.png" width="430"><br>**Time window 15 / 30 / 60 min or whole case**: ‹ › to look back, "back to now" |
| <img src="docs/screenshots/04-event-f11.png" width="430"><br>**Event record (F11)**: BIS, event, signs, drug, amount, note | <img src="docs/screenshots/05-history-f12.png" width="430"><br>**Record table (F12)**: BIS and model Ce at each record, record-sheet CSV |
| <img src="docs/screenshots/06-drug-info-f2.png" width="430"><br>**Drug information (F2)**: patient, drug, model, PK parameters, tPeak | <img src="docs/screenshots/08-add-pump-2.png" width="430"><br>**Add pump 2** while running (water check) |
| <img src="docs/screenshots/10-pkpd-simulator.png" width="430"><br>**PK/PD simulator (F3)**: model A/B overlay, predicted BIS, infusion rate, Rate Solver. Calculation only; it never moves the pump | <img src="docs/screenshots/11-predicted-bis.png" width="430"><br>**Predicted BIS (PD Model in F2)**: a BIS strip under the concentration graph and a "BIS 예측 (모델)" line. Display only |

## One-click install on a Mac

For macOS 11 or later (Apple silicon or Intel). No administrator password is needed. Paste one line into Terminal (⌘+Space → Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash
```

Without internet, copy the archive from [Releases](https://github.com/slrmwm/as50-tci-bench/releases), unpack it and run `bash macos/install.sh` (the first install downloads Python and pyserial, so do it where there is internet).

What the installer does. Running it again updates the program; records in `tci/logs` stay.

1. Copies the program to `~/as50_tci`.
2. Puts a Python 3.14 of its own in `~/as50_tci/python` (about 24 MB): a pinned [python-build-standalone](https://github.com/astral-sh/python-build-standalone) build (the standalone CPython that uv uses), checked against its SHA-256 and only unpacked, so no administrator password is needed, any Python already on the Mac is left alone, and Homebrew upgrades do not change it. So every Mac gets the Python that was tested. Only if that download fails does it use a Python 3.9+ already on the Mac (Homebrew, python.org, Xcode Command Line Tools), else `brew install python`.
3. Installs pyserial in `~/as50_tci/venv`.
4. Creates the apps "AS50 TCI 실행" (real pump) and "AS50 TCI 연습" (simulated pump) in `~/Applications`. Find them in Launchpad or Spotlight; drag them to the Dock for one-click start.

"AS50 TCI 실행" opens a Terminal window for pump communication and, once the program is up, the status screen in the default browser. Defaults match `tci/run_bench.command` (propofol Schnider, 10 mg/mL, 50 mL), and with no target nothing is infused before F5. If the program is already running, the app only brings Terminal and the status screen forward. While the program runs the Mac does not go to sleep by itself (`caffeinate -i`; closing a laptop lid still sleeps it). The first `/dev/cu.usbserial-*` (PL2303, FTDI) is used, and CH340 and CP210x names are found too; pick another with `AS50_PORT=/dev/cu.usbserial-XXXX ~/as50_tci/macos/run_bench_mac.command`. Do not close the Terminal window; to end, release the pump LOCK and press `q` there. Remove the apps with `bash ~/as50_tci/macos/uninstall.sh`.

- **An existing hand-made Mac setup stays as it is:** `~/as50venv`, `tci/run_bench.command` and its folder are not touched. An "AS50 TCI 실행" app made by `tci/install_launcher.command` is renamed "AS50 TCI 실행 (이전)" and kept; a Dock icon follows the rename, so it still runs that folder.
- Checked on GitHub's Macs (macOS 26 Apple silicon, macOS 15 Intel): one-line install, running it again (records kept, nothing downloaded again), the old app kept, clicking "AS50 TCI 연습" → Terminal with the simulated pump → status screen, a second click starts nothing, the messages for no adapter and a broken venv, the engine tests, installing from an unpacked copy and removing the apps. Besides its own Python 3.14.11, installing with Homebrew, python.org and an existing Python was checked (0.8.0). Not yet tried with a real adapter and pump or on a real Mac.

## One-click install on a Linux laptop (Omarchy)

Made for Omarchy 4.0 (Arch Linux, Hyprland). Installing, the app-launcher entries, the simulator and PL2303 adapter detection were checked in an Omarchy virtual machine. Debian/Ubuntu and Fedora should work with the same installer but are untested.

Paste one line into a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/linux/install.sh | bash
```

Without internet, copy the archive from [Releases](https://github.com/slrmwm/as50-tci-bench/releases), unpack it and run `bash linux/install.sh`.

The installer asks for the administrator password once. Running it again updates the program and skips steps already done.

1. Copies the program to `~/as50_tci`. Records in `tci/logs` survive updates.
2. Installs Python and pyserial from the distribution (Omarchy/Arch: `python-pyserial`).
3. Adds the udev rule `/etc/udev/rules.d/70-as50-tci-serial.rules` so the logged-in user can open USB-RS232 adapters (PL2303, FTDI, CH340, CP210x) without logging in again.
4. Adds "AS50 TCI 실행" (real pump) and "AS50 TCI 연습" (simulated pump) to the app launcher (Omarchy: Super+Space).

"AS50 TCI 실행" opens a terminal window for pump communication and, once the program is up, the status screen in the browser. Defaults match the Mac `run_bench.command` (propofol Schnider, 10 mg/mL, 50 mL), and with no target nothing is infused before F5. If the program is already running, the entry brings its windows forward instead of starting a second one. The first `/dev/ttyUSB*` or `/dev/ttyACM*` is used; pick another with `AS50_PORT=/dev/ttyUSB1 ~/as50_tci/linux/run_bench_linux.sh`. Remove the entries with `bash ~/as50_tci/linux/uninstall.sh`.

**One screen:** the notices, warnings and command results the terminal window prints are also on the status screen. Click the message box at the right of the toolbar ("▲ 터미널 기록") or press F10 to open the terminal record panel over the chart; click again or press Esc to close it. So the status screen alone can fill the display. Do not close the terminal window: the program runs there and ends with it. On Omarchy, Super+Alt+S moves the terminal to the scratchpad and Super+S brings it back; Super+F shows the status screen full screen. With a real pump, type the WATER confirmation in the terminal first.

## One-click install on a Windows laptop

For Windows 10 and 11, no administrator rights needed. Paste one line into the Command Prompt or PowerShell (Windows key → cmd or powershell). It is the Windows counterpart of the Linux `curl … | bash`.

```bat
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072; irm https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/windows/install.ps1 | iex"
```

Without internet, copy the archive from [Releases](https://github.com/slrmwm/as50-tci-bench/releases), unpack it and double-click `windows\install.cmd` (Python and pyserial must already be there).

The installer does the following. Run it again to update; logs (`tci\logs`) are kept.

1. Copies the program to `%USERPROFILE%\as50_tci`.
2. Finds an installed Python 3.9+ (py launcher, python.org install). If there is none, installs Python 3.14 for this user, without administrator rights: with winget when it is there, otherwise (or if winget fails) by downloading the python.org installer and running it silently. No separate Python install is needed.
3. Installs pyserial into `as50_tci\venv`.
4. Makes Start menu entries "AS50 TCI 실행" (real pump) and "AS50 TCI 연습" (simulated pump) in an "AS50 TCI" folder: press the Windows key and type AS50.

"AS50 TCI 실행" opens a console window for pump communication and, once the program is up, the status screen in the default browser. Defaults and behaviour match Mac and Linux; if the program is already running it only opens the status screen. The COM port of the first USB-RS232 adapter (PL2303, FTDI, CH340, CP210x) is used; pick another with `set AS50_PORT=COM5` in a Command Prompt, then run `%USERPROFILE%\as50_tci\venv\Scripts\python.exe %USERPROFILE%\as50_tci\windows\run_bench_windows.py`. Do not close the console window; end the program with Ctrl+C there. Remove the Start menu entries with `%USERPROFILE%\as50_tci\windows\uninstall.cmd`.

- **Adapter driver:** the adapter must show up with a COM number under Device Manager › "Ports (COM & LPT)". Windows Update usually installs the driver. Old PL2303 chips (PL2303HXA and similar) are refused by current Prolific drivers (warning sign, code 10); use an older driver or another adapter.
- Tested on a GitHub-hosted Windows machine (English Windows, PowerShell 5.1): one-line install, update, Start menu entries, simulated pump, both test suites, install from an unpacked copy. With every Python hidden, both the winget and the python.org install paths were checked too (0.7.1). Not yet tried: a real adapter and pump, a Korean Windows laptop.

## Quick start

Python 3.9+ and `pyserial` are needed for a real pump only. The simulator uses the standard library.

Run these from the `tci/` folder:

```bash
cd tci
python3 tci_as50.py --sim --speed 10 --model propofol:schnider
```

Status screen: http://127.0.0.1:8765/ (F2 settings, Ctrl+E target, F5 start)

Real pump (water only, pump in REMOTE / LOCK):

```bash
python3 tci_as50.py --port /dev/cu.usbserial-XXXX --model propofol:schnider --conc 10 --max-volume 50 --age 50 --weight 70 --height 170 --sex male
```

Tests:

```bash
python3 test_tci_engine.py
python3 test_idle_alarm.py
```

## Files

| Path | Contents |
|---|---|
| `as50.py` | AS50 RS-232 driver (9600 8N1, CRC-16/XMODEM) |
| `tci/tci_as50.py` | Controller: safety rules, pump control, logs, status-screen server |
| `tci/tci_engine.py` | Python port of the stanpumpR TCI API v1 calculation |
| `tci/tci_pk.py` | Drug models (Eleveld, Schnider, Marsh, Minto, Gepts, remimazolam) |
| `tci/status.html` | Status screen |
| `tci/tci_pd.py` | Predicted BIS (PD): propofol Eleveld 2018, remimazolam Eleveld 2025 with CNS7054. Display only |
| `tci/tci_pkpd.py`, `tci/pkpd.html` | PK/PD simulator (F3): what-if dosing curves, model comparison, Rate Solver. Calculation only |
| `tci/sim_as50.py` | Simulated AS50 |
| `macos/` | Mac installer (`install.sh`), launchers (`run_bench_mac.command`, `run_sim_mac.command` for practice), icon, `uninstall.sh` |
| `linux/` | Linux installer (`install.sh`), launcher (`run_bench_linux.sh`), icon, `uninstall.sh` |
| `windows/` | Windows installer (`install.ps1`, `install.cmd` for an unpacked release), launcher (`run_bench_windows.py`), icon, `uninstall.cmd` |
| `tci/test_*.py`, `tci/fixtures/` | Checks against stanpumpR results; idle-alarm and no-reply tests; PK/PD model and simulator tests |
| `docs/screenshots/` | Status-screen captures (0.5.1, simulated pump; 10 and 11 show the simulator and predicted BIS) |
| `docs/pkpd-model-verification.md` | Where each added PK/PD value comes from (table, page) and how far it was checked (Korean) |

Manual page numbers are cited in the code and documents. The AS50 manuals themselves are Baxter's copyright and are not included in this repository.

## Sources and license

- **License:** MIT ([LICENSE](LICENSE)). stanpumpR and FauxTCI are MIT as well, so this project uses the same license.
- **Algorithm:** [stanpumpR](https://github.com/StevenLShafer/stanpumpR) (MIT, © 2019–2026 Steven L. Shafer and contributors). `tci/tci_engine.py` ports `R/tci.R` and `R/tci-api.R`.
- **Validation fixtures:** [FauxTCI](https://github.com/StevenLShafer/FauxTCI) (MIT, © 2026 Steven L. Shafer).
- **UI / UX:** the status-screen layout and shortcut structure borrow from **Asan Pump 2.1.5**. No Asan Pump code, images or settings files are included; the screen was redrawn in HTML.
- **PK/PD simulator:** the layout and the Rate Solver follow the same author's [TIVA PK Simulator v3.4](https://github.com/slrmwm/Anesthesia-PKPD-Common-drug); every curve is calculated by this repository's Python models. Sources of the model values: [`docs/pkpd-model-verification.md`](docs/pkpd-model-verification.md).
- **AS50 manuals:** Baxter Healthcare Corporation's copyright, not covered by MIT. Not included; page numbers are cited only.
- Full notices and license texts: [NOTICE.en.md](NOTICE.en.md) (English) and [NOTICE.md](NOTICE.md) (Korean).

This project is not affiliated with Baxter, the stanpumpR or FauxTCI authors, or the Asan Pump developers, and it is not endorsed by them.
