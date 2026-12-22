# AS50 TCI Bench Controller

> **⚠️ 물로만 하는 벤치 시험용입니다. 사람에게 절대 연결하지 마세요.**
> 임상 사용에 대한 검증을 받지 않은 연구용 프로토타입입니다. AS50 Programmer's Manual은 원격 제어 소프트웨어의 검증 책임을 사용자에게 둡니다.
>
> **BENCH / WATER ONLY. NEVER CONNECT TO A PATIENT. Not validated for clinical use.**

Baxter Auto Syringe AS50 시린지 펌프를 Mac, Linux, Windows 노트북에서 RS-232로 제어해 목표농도조절주입(TCI)을 재현하는 컨트롤러입니다. 계산은 [stanpumpR](https://github.com/StevenLShafer/stanpumpR) TCI 알고리즘(Shafer–Gregg 1992)을 Python으로 옮긴 엔진이 하고, 화면 구성과 단축키는 아산펌프 2.1.5를 참고했습니다.

현재 버전: **0.9.0** ([CHANGELOG](CHANGELOG.md)) · [English README](README.en.md)

![프로포폴 Schnider 효과처 TCI: 목표 3에서 2.5 mcg/mL로 낮춤, BIS 기록이 그래프 세로선으로 표시됨](docs/screenshots/01-main-one-pump.png)

## 화면

0.5.1을 가상 펌프(`--sim --speed 20`)로 돌려 1440×900 브라우저 창에서 찍었습니다. 물 시험용 가상 값이며 환자 정보는 없습니다. 맨 위 그림은 프로포폴 Schnider 효과처 목표 3 → 2.5 mcg/mL, LOC·Intubation·BIS 기록, 60분 시간 창입니다.

| | |
|---|---|
| <img src="docs/screenshots/09-two-pumps.png" width="430"><br>**펌프 2대**: 프로포폴 + 레미펜타닐. 펌프마다 그래프와 수치 패널 | <img src="docs/screenshots/03-bis-f9.png" width="430"><br>**BIS 버튼(오른쪽 아래, F9)**: 숫자 → Enter. 펌프 2대면 두 기록지에 각 펌프의 Ce와 같이 |
| <img src="docs/screenshots/02-pump-reset-banner.png" width="430"><br>**펌프 초기화**: 지난 세션의 TVI·속도·VTBI가 남은 펌프를 노란 띠로 알림 | <img src="docs/screenshots/07-time-window.png" width="430"><br>**시간 창 15/30/60분·전체**: ‹ › 버튼으로 지난 기록 보기, 「지금으로」 |
| <img src="docs/screenshots/04-event-f11.png" width="430"><br>**이벤트 기록(F11)**: BIS, 이벤트 종류, 징후·약물·메모 | <img src="docs/screenshots/05-history-f12.png" width="430"><br>**기록 표(F12)**: 기록 순간의 BIS와 모델 Ce, 기록지 CSV |
| <img src="docs/screenshots/06-drug-info-f2.png" width="430"><br>**약물 정보(F2)**: 환자·약물·모델·PK 파라미터·tPeak | <img src="docs/screenshots/08-add-pump-2.png" width="430"><br>**펌프 2 연결**: 실행 중에 두 번째 펌프를 붙임(물만 확인) |
| <img src="docs/screenshots/10-pkpd-simulator.png" width="430"><br>**PK/PD 시뮬레이터(F3)**: 모델 A/B 비교, 예측 BIS, 주입 속도, Rate Solver. 계산 전용이라 펌프는 움직이지 않음 | <img src="docs/screenshots/11-predicted-bis.png" width="430"><br>**예측 BIS(F2의 PD Model)**: 농도 그래프 아래 BIS 그래프와 「BIS 예측 (모델)」 줄. 표시 전용 |

## Mac에 원클릭 설치

macOS 11 이상(Apple silicon, Intel)용입니다. 관리자 비밀번호는 필요 없습니다. 「터미널」(⌘+Space → 터미널)에 한 줄을 붙여 넣습니다.

```bash
curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash
```

인터넷이 없는 곳에서는 [Releases](https://github.com/slrmwm/as50-tci-bench/releases)의 압축 파일을 옮겨 풀고 `bash macos/install.sh`를 실행합니다(Python과 pyserial을 받아야 하므로, 처음 설치는 인터넷이 되는 곳에서 하세요).

설치기가 하는 일입니다. 다시 실행하면 업데이트되고, 기록(`tci/logs`)은 남습니다.

1. 프로그램을 `~/as50_tci`에 복사합니다.
2. 프로그램 전용 Python 3.14를 `~/as50_tci/python`에 받아 둡니다(약 24 MB). [python-build-standalone](https://github.com/astral-sh/python-build-standalone)(uv가 쓰는 독립 실행형 CPython)의 고정 판을 SHA-256으로 확인한 뒤 풀기만 하므로 관리자 비밀번호가 필요 없고, 이 Mac에 있던 Python은 건드리지 않으며, Homebrew 업그레이드에도 바뀌지 않습니다. 테스트한 것과 같은 Python이 모든 Mac에 깔리는 셈입니다. 내려받기가 안 될 때만 이 Mac에 있는 Python 3.9 이상(Homebrew, python.org, Xcode Command Line Tools)을 쓰고, 그것도 없으면 `brew install python`을 합니다.
3. `~/as50_tci/venv`에 pyserial을 설치합니다.
4. `~/Applications`에 「AS50 TCI 실행」(실제 펌프)과 「AS50 TCI 연습」(가상 펌프) 앱을 만듭니다. Launchpad나 Spotlight에서 찾고, Dock에 끌어다 두면 한 번 클릭으로 실행합니다.

「AS50 TCI 실행」을 누르면 터미널 창(펌프 통신)이 뜨고, 프로그램이 준비되면 기본 브라우저에 상태 화면이 열립니다. 기본값은 `tci/run_bench.command`와 같고(프로포폴 Schnider, 10 mg/mL, 50 mL), 목표가 없으니 F5 전에는 주입하지 않습니다. 이미 실행 중이면 새로 띄우지 않고 터미널과 상태 화면만 앞으로 가져옵니다. 프로그램이 도는 동안 Mac이 저절로 잠들지 않습니다(`caffeinate -i`, 노트북 덮개를 닫으면 잠듦). 포트는 처음 보이는 `/dev/cu.usbserial-*`(PL2303·FTDI; 이 프로젝트의 PL2303은 `/dev/cu.usbserial-10330`)를 쓰고, CH340·CP210x 이름도 찾습니다. 다른 포트는 `AS50_PORT=/dev/cu.usbserial-XXXX ~/as50_tci/macos/run_bench_mac.command`로 고릅니다. 터미널 창은 닫지 말고, 끝낼 때는 펌프 LOCK을 풀고 그 창에서 `q`를 누릅니다. 앱 지우기: `bash ~/as50_tci/macos/uninstall.sh`.

- **이미 쓰던 Mac 설정은 그대로입니다:** `~/as50venv`, `tci/run_bench.command`와 그 폴더는 건드리지 않습니다. `tci/install_launcher.command`로 만든 「AS50 TCI 실행」 앱이 있으면 「AS50 TCI 실행 (이전)」으로 이름만 바꿔 남깁니다. Dock에 둔 아이콘은 이름이 바뀐 앱을 따라가므로 전처럼 그 폴더를 실행합니다.
- GitHub의 Mac(macOS 26 Apple silicon, macOS 15 Intel)에서 한 줄 설치, 다시 실행(기록 유지, 아무것도 다시 받지 않음), 이전 실행 앱 보존, 「AS50 TCI 연습」 앱 클릭 → 터미널과 가상 펌프 → 상태 화면, 두 번째 클릭은 새로 띄우지 않음, 어댑터가 없을 때와 venv가 깨졌을 때 안내, 엔진 시험, 압축본 설치와 앱 지우기를 확인했습니다. Python은 전용 3.14.11 말고도 Homebrew, python.org, 이미 있는 Python으로 설치되는 경로를 확인했습니다(0.8.0). 실제 어댑터와 펌프, 실제 Mac에서는 아직 시험하지 않았습니다.

## Linux 노트북에 원클릭 설치 (Omarchy)

Omarchy 4.0(Arch Linux, Hyprland)에 맞춰 만들고 Omarchy 가상머신에서 설치, 앱 실행기, 연습 모드, PL2303 어댑터 인식을 확인했습니다. Debian/Ubuntu·Fedora 계열도 같은 설치기로 깔리게 해 두었지만 시험하지는 않았습니다.

터미널에 한 줄을 붙여 넣습니다.

```bash
curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/linux/install.sh | bash
```

인터넷이 없는 곳에서는 [Releases](https://github.com/slrmwm/as50-tci-bench/releases)의 압축 파일을 USB로 옮겨 풀고 `bash linux/install.sh`를 실행합니다.

설치기는 관리자 비밀번호를 한 번만 묻고 다음을 합니다. 다시 실행하면 업데이트되고, 이미 된 단계는 건너뜁니다.

1. 프로그램을 `~/as50_tci`에 복사합니다. 기록(`tci/logs`)은 업데이트해도 남습니다.
2. 배포판 패키지로 Python과 pyserial을 설치합니다(Omarchy·Arch: `python-pyserial`).
3. USB-RS232 어댑터(PL2303, FTDI, CH340, CP210x)를 로그인한 사용자가 바로 열 수 있게 udev 규칙 `/etc/udev/rules.d/70-as50-tci-serial.rules`를 넣습니다. 다시 로그인할 필요가 없습니다.
4. 앱 실행기(Omarchy: Super+Space)에 「AS50 TCI 실행」(실제 펌프)과 「AS50 TCI 연습」(가상 펌프)을 만듭니다.

「AS50 TCI 실행」을 고르면 터미널 창(펌프 통신)이 뜨고, 프로그램이 준비되면 브라우저에 상태 화면이 열립니다. Mac의 `run_bench.command`와 같은 기본값(프로포폴 Schnider, 10 mg/mL, 50 mL)이고, 목표가 없으니 F5 전에는 주입하지 않습니다. 이미 실행 중이면 새로 띄우지 않고 창만 앞으로 가져옵니다. 어댑터는 처음 보이는 `/dev/ttyUSB*`·`/dev/ttyACM*`를 쓰고, 다른 포트는 `AS50_PORT=/dev/ttyUSB1 ~/as50_tci/linux/run_bench_linux.sh`로 고릅니다. 앱 항목 지우기: `bash ~/as50_tci/linux/uninstall.sh`.

**한 화면으로 보기:** 터미널 창에 나오는 알림·경고·명령 결과는 상태 화면에서도 봅니다. 도구막대 오른쪽 알림 칸(「▲ 터미널 기록」)을 누르거나 F10을 누르면 그래프 위에 「터미널 기록」 칸이 열리고, 다시 누르거나 Esc로 닫습니다. 그래서 상태 화면만 크게 띄워 두면 됩니다. 터미널 창은 프로그램이 도는 곳이라 닫으면 안 됩니다(닫으면 프로그램이 끝남). Omarchy에서는 Super+Alt+S로 터미널 창을 스크래치패드로 치워 두고 Super+S로 다시 불러오고, 상태 화면은 Super+F로 전체 화면으로 볼 수 있습니다. 실제 펌프로 시작할 때는 물 확인(WATER) 입력을 터미널에서 먼저 합니다.

## Windows 노트북에 원클릭 설치

Windows 10·11용입니다. 관리자 권한은 필요 없습니다. 「명령 프롬프트」나 「PowerShell」(Windows 키 → cmd 또는 powershell)에 한 줄을 붙여 넣습니다. Linux의 `curl … | bash`에 해당합니다.

```bat
powershell -NoProfile -ExecutionPolicy Bypass -Command "[Net.ServicePointManager]::SecurityProtocol=[Net.ServicePointManager]::SecurityProtocol -bor 3072; irm https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/windows/install.ps1 | iex"
```

인터넷이 없는 곳에서는 [Releases](https://github.com/slrmwm/as50-tci-bench/releases)의 압축 파일을 옮겨 풀고 `windows\install.cmd`를 더블클릭합니다(Python과 pyserial은 미리 있어야 합니다).

설치기가 하는 일입니다. 다시 실행하면 업데이트되고, 기록(`tci\logs`)은 남습니다.

1. 프로그램을 `%USERPROFILE%\as50_tci`(예: `C:\Users\이름\as50_tci`)에 복사합니다.
2. 설치된 Python 3.9 이상을 찾습니다(py 런처, python.org 설치). 없으면 Python 3.14를 이 사용자에게만 설치합니다(관리자 권한 없이). winget이 있으면 winget으로, 없거나 실패하면 python.org 설치 파일을 받아 조용히 설치합니다. 그래서 Python을 따로 깔 필요가 없습니다.
3. `as50_tci\venv`에 pyserial을 설치합니다.
4. 시작 메뉴 「AS50 TCI」 폴더에 「AS50 TCI 실행」(실제 펌프)과 「AS50 TCI 연습」(가상 펌프)을 만듭니다. Windows 키를 누르고 AS50을 치면 나옵니다.

「AS50 TCI 실행」을 누르면 검은 창(펌프 통신)이 뜨고, 프로그램이 준비되면 기본 브라우저에 상태 화면이 열립니다. 기본값과 동작은 Mac·Linux와 같고, 이미 실행 중이면 상태 화면만 엽니다. 포트는 처음 보이는 USB-RS232 어댑터(PL2303, FTDI, CH340, CP210x)의 COM 포트를 쓰고, 다른 포트는 명령 프롬프트에서 `set AS50_PORT=COM5` 뒤 `%USERPROFILE%\as50_tci\venv\Scripts\python.exe %USERPROFILE%\as50_tci\windows\run_bench_windows.py`로 고릅니다. 검은 창은 닫지 말고, 끝낼 때는 그 창에서 Ctrl+C를 누릅니다. 시작 메뉴 항목 지우기: `%USERPROFILE%\as50_tci\windows\uninstall.cmd`.

- **어댑터 드라이버:** 장치 관리자 › 「포트(COM & LPT)」에 어댑터가 COM 번호로 보여야 합니다. 대개 Windows Update가 드라이버를 넣습니다. PL2303 어댑터는 칩이 오래된 것(PL2303HXA 등)이면 최신 Prolific 드라이버가 거부해 느낌표(코드 10)가 뜰 수 있고, 그때는 예전 드라이버나 다른 어댑터가 필요합니다.
- GitHub의 Windows 시험 컴퓨터(영어 Windows, PowerShell 5.1)에서 한 줄 설치, 업데이트, 시작 메뉴 항목, 가상 펌프, 시험 두 개, 압축본 설치를 확인했습니다. Python을 숨긴 상태에서 winget 설치와 python.org 설치도 확인했습니다(0.7.1). 실제 어댑터와 펌프, 한국어 Windows 노트북으로는 아직 시험하지 않았습니다.

## 빠른 시작

Python 3.9+와 `pyserial`이 필요합니다(실기만). 시뮬레이션은 표준 라이브러리만 씁니다.

```bash
cd tci
python3 tci_as50.py --sim --speed 10 --model propofol:schnider
```

상태 화면: http://127.0.0.1:8765/ (F2로 설정, Ctrl+E로 목표, F5로 시작)

실기(물만, 펌프는 REMOTE/LOCK):

```bash
python3 tci_as50.py --port /dev/cu.usbserial-XXXX --model propofol:schnider --conc 10 --max-volume 50 --age 50 --weight 70 --height 170 --sex male
```

또는 Finder에서 `tci/run_bench.command`를 더블클릭합니다(한 줄 설치를 했다면 「AS50 TCI 실행」 앱). Linux 포트 이름은 `/dev/ttyUSB0` 꼴입니다.

검증 테스트:

```bash
python3 test_tci_engine.py
```

```bash
python3 test_idle_alarm.py
```

## 파일

| 경로 | 내용 |
|---|---|
| `as50.py` | AS50 RS-232 드라이버 (9600 8N1, CRC-16/XMODEM) |
| `tci/tci_as50.py` | 컨트롤러: 안전 규칙, 펌프 제어, 로그, 상태 화면 서버 |
| `tci/tci_engine.py` | stanpumpR TCI API v1 계산의 Python 이식 |
| `tci/tci_pk.py` | 약물 모델 (Eleveld, Schnider, Marsh, Minto, Gepts, 레미마졸람) |
| `tci/status.html` | 상태 화면 |
| `tci/tci_pd.py` | 예측 BIS(PD): propofol Eleveld 2018, remimazolam Eleveld 2025 + CNS7054. 표시 전용 |
| `tci/tci_pkpd.py`, `tci/pkpd.html` | PK/PD 시뮬레이터(F3): 가상 투여 곡선, 모델 비교, Rate Solver. 계산 전용 |
| `tci/sim_as50.py` | 가상 AS50 |
| `tci/test_*.py`, `tci/fixtures/` | stanpumpR 결과 대조, 대기 알람·무응답 시험, PK/PD 모델·시뮬레이터 시험 |
| `macos/` | Mac 설치기(`install.sh`), 실행기(`run_bench_mac.command`, 연습용 `run_sim_mac.command`), 아이콘, `uninstall.sh` |
| `linux/` | Linux 설치기(`install.sh`), 실행기(`run_bench_linux.sh`), 아이콘, `uninstall.sh` |
| `windows/` | Windows 설치기(`install.ps1`, 압축본용 `install.cmd`), 실행기(`run_bench_windows.py`), 아이콘, `uninstall.cmd` |
| `docs/screenshots/` | 상태 화면 캡처(0.5.1, 가상 펌프. 10·11번은 시뮬레이터와 예측 BIS) |
| `docs/pkpd-model-verification.md` | 추가한 PK/PD 모델 값의 논문 표·쪽 근거와 확인 수준 |

자세한 사용법, 안전 장치, 실기 결과, 매뉴얼 쪽수 근거는 [`tci/README_TCI.md`](tci/README_TCI.md)에 있습니다.

## 출처와 라이선스

- **라이선스:** MIT ([LICENSE](LICENSE)). stanpumpR와 FauxTCI가 MIT여서 같은 라이선스로 맞췄습니다.
- **알고리즘:** [stanpumpR](https://github.com/StevenLShafer/stanpumpR) (MIT, © 2019-2026 Steven L. Shafer and contributors). `tci_engine.py`는 `R/tci.R`, `R/tci-api.R`의 이식입니다.
- **검증 픽스처:** [FauxTCI](https://github.com/StevenLShafer/FauxTCI) (MIT, © 2026 Steven L. Shafer).
- **UI/UX:** 상태 화면의 배치와 단축키 구조는 **아산펌프(Asan Pump) 2.1.5에서 차용**했습니다. 인터페이스를 참고했을 뿐 아산펌프의 코드·그림·설정 파일은 포함하지 않습니다.
- **PK/PD 시뮬레이터:** 화면 구성과 Rate Solver는 같은 저자의 [TIVA PK Simulator v3.4](https://github.com/slrmwm/Anesthesia-PKPD-Common-drug)를 따랐고, 계산은 이 저장소의 Python 모델이 합니다. 모델 값의 근거는 [`docs/pkpd-model-verification.md`](docs/pkpd-model-verification.md).
- **AS50 매뉴얼:** 통신 규약과 알람 처리는 Baxter AS50의 Programmer's·Operator's·Service Manual 쪽수를 근거로 적었습니다. 매뉴얼 원문은 Baxter의 저작물로 MIT 라이선스에 들어가지 않으므로 이 저장소에 싣지 않습니다. 쪽수만 인용합니다([NOTICE.md](NOTICE.md) 4절).
- 자세한 내용과 라이선스 원문은 [NOTICE.md](NOTICE.md)에 있습니다. 영문판은 [README.en.md](README.en.md)와 [NOTICE.en.md](NOTICE.en.md)입니다.

이 프로젝트는 Baxter, stanpumpR·FauxTCI 저자, 아산펌프 개발진과 관계가 없습니다.
