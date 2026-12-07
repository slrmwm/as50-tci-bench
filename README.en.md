# AS50 TCI Bench Controller

> **⚠️ For bench testing with water only. Never connect this to a patient.**
> This is an unvalidated research prototype. The AS50 Programmer's Manual places responsibility for validating remote-control software on the user.
>
> **BENCH / WATER ONLY. NEVER CONNECT TO A PATIENT. Not validated for clinical use.**

A controller that reproduces target-controlled infusion (TCI) with a Baxter Auto Syringe AS50 pump, driven from a Mac over RS-232. The calculation is a Python port of the [stanpumpR](https://github.com/StevenLShafer/stanpumpR) TCI algorithm (Shafer & Gregg 1992). The status-screen layout and shortcut keys borrow from Asan Pump 2.1.5.

Current version: **0.5.1** ([CHANGELOG](CHANGELOG.md)) · [한국어 README](README.md) · [Detailed guide (Korean)](tci/README_TCI.md)

![Propofol Schnider effect-site TCI: target lowered from 3 to 2.5 mcg/mL, BIS records shown as vertical lines](docs/screenshots/01-main-one-pump.png)

## Screens

The screenshots were taken from the simulator (`--sim --speed 20`) in a 1440×900 browser window. The values are simulated water-test values; there is no patient data.

| | |
|---|---|
| <img src="docs/screenshots/09-two-pumps.png" width="430"><br>**Two pumps**: propofol + remifentanil, each with its own graphs and value panel | <img src="docs/screenshots/03-bis-f9.png" width="430"><br>**BIS button (bottom right, F9)**: type the number and press Enter. With two pumps, the record goes to both record sheets with each pump's Ce |
| <img src="docs/screenshots/02-pump-reset-banner.png" width="430"><br>**Pump reset**: a pump still holding TVI, rate and VTBI from an earlier session shows a banner | <img src="docs/screenshots/07-time-window.png" width="430"><br>**Time window 15 / 30 / 60 min or whole case**: ‹ › to look back, "back to now" |
| <img src="docs/screenshots/04-event-f11.png" width="430"><br>**Event record (F11)**: BIS, event, signs, drug, amount, note | <img src="docs/screenshots/05-history-f12.png" width="430"><br>**Record table (F12)**: BIS and model Ce at each record, record-sheet CSV |
| <img src="docs/screenshots/06-drug-info-f2.png" width="430"><br>**Drug information (F2)**: patient, drug, model, PK parameters, tPeak | <img src="docs/screenshots/08-add-pump-2.png" width="430"><br>**Add pump 2** while running (water check) |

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
| `tci/sim_as50.py` | Simulated AS50 |
| `tci/test_*.py`, `tci/fixtures/` | Checks against stanpumpR results; idle-alarm and no-reply tests |
| `docs/screenshots/` | Status-screen captures (0.5.1, simulated pump) |

Manual page numbers are cited in the code and documents. The AS50 manuals themselves are Baxter's copyright and are not included in this repository.

## Sources and license

- **License:** MIT ([LICENSE](LICENSE)). stanpumpR and FauxTCI are MIT as well, so this project uses the same license.
- **Algorithm:** [stanpumpR](https://github.com/StevenLShafer/stanpumpR) (MIT, © 2019–2026 Steven L. Shafer and contributors). `tci/tci_engine.py` ports `R/tci.R` and `R/tci-api.R`.
- **Validation fixtures:** [FauxTCI](https://github.com/StevenLShafer/FauxTCI) (MIT, © 2026 Steven L. Shafer).
- **UI / UX:** the status-screen layout and shortcut structure borrow from **Asan Pump 2.1.5**. No Asan Pump code, images or settings files are included; the screen was redrawn in HTML.
- **AS50 manuals:** Baxter Healthcare Corporation's copyright, not covered by MIT. Not included; page numbers are cited only.
- Full notices and license texts: [NOTICE.en.md](NOTICE.en.md) (English) and [NOTICE.md](NOTICE.md) (Korean).

This project is not affiliated with Baxter, the stanpumpR or FauxTCI authors, or the Asan Pump developers, and it is not endorsed by them.
