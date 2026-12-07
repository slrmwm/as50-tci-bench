# AS50 TCI Bench Controller

> **⚠️ 물로만 하는 벤치 시험용입니다. 사람에게 절대 연결하지 마세요.**
> 임상 사용에 대한 검증을 받지 않은 연구용 프로토타입입니다. AS50 Programmer's Manual은 원격 제어 소프트웨어의 검증 책임을 사용자에게 둡니다.
>
> **BENCH / WATER ONLY. NEVER CONNECT TO A PATIENT. Not validated for clinical use.**

Baxter Auto Syringe AS50 시린지 펌프를 Mac에서 RS-232로 제어해 목표농도조절주입(TCI)을 재현하는 컨트롤러입니다. 계산은 [stanpumpR](https://github.com/StevenLShafer/stanpumpR) TCI 알고리즘(Shafer–Gregg 1992)을 Python으로 옮긴 엔진이 하고, 화면 구성과 단축키는 아산펌프 2.1.5를 참고했습니다.

현재 버전: **0.5.1** ([CHANGELOG](CHANGELOG.md)) · [English README](README.en.md)

![프로포폴 Schnider 효과처 TCI: 목표 3에서 2.5 mcg/mL로 낮춤, BIS 기록이 그래프 세로선으로 표시됨](docs/screenshots/01-main-one-pump.png)

## 화면

0.5.1을 가상 펌프(`--sim --speed 20`)로 돌려 1440×900 브라우저 창에서 찍었습니다. 물 시험용 가상 값이며 환자 정보는 없습니다. 맨 위 그림은 프로포폴 Schnider 효과처 목표 3 → 2.5 mcg/mL, LOC·Intubation·BIS 기록, 60분 시간 창입니다.

| | |
|---|---|
| <img src="docs/screenshots/09-two-pumps.png" width="430"><br>**펌프 2대**: 프로포폴 + 레미펜타닐. 펌프마다 그래프와 수치 패널 | <img src="docs/screenshots/03-bis-f9.png" width="430"><br>**BIS 버튼(오른쪽 아래, F9)**: 숫자 → Enter. 펌프 2대면 두 기록지에 각 펌프의 Ce와 같이 |
| <img src="docs/screenshots/02-pump-reset-banner.png" width="430"><br>**펌프 초기화**: 지난 세션의 TVI·속도·VTBI가 남은 펌프를 노란 띠로 알림 | <img src="docs/screenshots/07-time-window.png" width="430"><br>**시간 창 15/30/60분·전체**: ‹ › 버튼으로 지난 기록 보기, 「지금으로」 |
| <img src="docs/screenshots/04-event-f11.png" width="430"><br>**이벤트 기록(F11)**: BIS, 이벤트 종류, 징후·약물·메모 | <img src="docs/screenshots/05-history-f12.png" width="430"><br>**기록 표(F12)**: 기록 순간의 BIS와 모델 Ce, 기록지 CSV |
| <img src="docs/screenshots/06-drug-info-f2.png" width="430"><br>**약물 정보(F2)**: 환자·약물·모델·PK 파라미터·tPeak | <img src="docs/screenshots/08-add-pump-2.png" width="430"><br>**펌프 2 연결**: 실행 중에 두 번째 펌프를 붙임(물만 확인) |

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

또는 Finder에서 `tci/run_bench.command`를 더블클릭합니다.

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
| `tci/sim_as50.py` | 가상 AS50 |
| `tci/test_*.py`, `tci/fixtures/` | stanpumpR 결과 대조, 대기 알람·무응답 시험 |
| `docs/screenshots/` | 상태 화면 캡처(0.5.1, 가상 펌프) |

자세한 사용법, 안전 장치, 실기 결과, 매뉴얼 쪽수 근거는 [`tci/README_TCI.md`](tci/README_TCI.md)에 있습니다.

## 출처와 라이선스

- **라이선스:** MIT ([LICENSE](LICENSE)). stanpumpR와 FauxTCI가 MIT여서 같은 라이선스로 맞췄습니다.
- **알고리즘:** [stanpumpR](https://github.com/StevenLShafer/stanpumpR) (MIT, © 2019-2026 Steven L. Shafer and contributors). `tci_engine.py`는 `R/tci.R`, `R/tci-api.R`의 이식입니다.
- **검증 픽스처:** [FauxTCI](https://github.com/StevenLShafer/FauxTCI) (MIT, © 2026 Steven L. Shafer).
- **UI/UX:** 상태 화면의 배치와 단축키 구조는 **아산펌프(Asan Pump) 2.1.5에서 차용**했습니다. 인터페이스를 참고했을 뿐 아산펌프의 코드·그림·설정 파일은 포함하지 않습니다.
- **AS50 매뉴얼:** 통신 규약과 알람 처리는 Baxter AS50의 Programmer's·Operator's·Service Manual 쪽수를 근거로 적었습니다. 매뉴얼 원문은 Baxter의 저작물로 MIT 라이선스에 들어가지 않으므로 이 저장소에 싣지 않습니다. 쪽수만 인용합니다([NOTICE.md](NOTICE.md) 4절).
- 자세한 내용과 라이선스 원문은 [NOTICE.md](NOTICE.md)에 있습니다. 영문판은 [README.en.md](README.en.md)와 [NOTICE.en.md](NOTICE.en.md)입니다.

이 프로젝트는 Baxter, stanpumpR·FauxTCI 저자, 아산펌프 개발진과 관계가 없습니다.
