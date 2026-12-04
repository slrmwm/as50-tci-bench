# CHANGELOG

버전 형식은 [Semantic Versioning](https://semver.org/lang/ko/)을 따릅니다. 실기 검증을 마치지 않은 벤치 시험용이라 0.x로 둡니다. 버전 번호는 `tci/tci_as50.py`의 `__version__`에 있고, 터미널 첫 줄, 상태 화면 제목줄, 로그 첫 줄(`version`)에 찍힙니다.

## [Unreleased]

- `docs/manuals/`에 Baxter AS50 Programmer's·Operator's·Service Manual 추가(Baxter 저작물, 비공개 참고용, MIT 대상 아님).

## [0.3.0] - 2026-12-04

실기 물 시험(Mac Studio, AS50 펌웨어 V7.01.05)에서 나온 문제를 고친 판입니다.

### 펌프 통신과 안전
- **대기 알람(PUMP IS IDLE):** 원격 제어 중 대기 알람음은 펌프가 멈춰 있고 다른 알람이 하나도 없을 때만 `SILENCE`로 끕니다. 폐색, EMPTY, COMM TIMEOUT 등 다른 알람은 그대로 둡니다(Operator's p.19, 58; Programmer's App. B).
- **STOP 뒤 지연:** STOP 뒤에도 펌프가 2–4초 동안 RUNNING을 보고해서 생기던 거짓 FAULT를 없앴습니다. STOP을 확인할 때까지 기다립니다.
- **ERROR M016015 대응:** 시험 6번 중 5번이 펌프 fail-safe M016015로 끝났습니다("sys task failed to wake up OR serial communication overrun", Service Manual §6.4 p.6-9). 명령 유속은 모두 MAXRATE 438 mL/h 이하였으므로 유속 초과는 원인이 아닙니다. 통신 부담을 줄이려고 폴링을 1초에서 2초로 늘렸고, 메시지 사이에 최소 0.2초를 두며(`as50.AS50(min_gap=0.2)`), 모든 송수신을 `logs/serial_*.log`에 남깁니다. 실기 확인 전입니다.
- **무응답 시 모델:** 펌프가 응답하지 않으면 마지막 응답 시점부터 주입을 0으로 계산하고(3.5초부터 화면에 경고), 펌프가 RUNNING으로 돌아오면 TVI로 맞춥니다. 3번 연속 무응답이면 FAULT입니다. TMR=10,2 자동 정지는 그대로입니다.
- **기본 부피 상한 50 mL**(이전 20 mL).

### 화면 (status.html)
- 모드 배지("● 실제 펌프 · INFUSION" / "SIMULATION"), 화면 연결·펌프 응답 표시(연결됨 · N초 전 응답 / 재시도 / 응답 없음).
- 단계와 다음 계산을 Cp 아래 큰 글씨 줄로 옮김.
- 그래프 위에 마우스를 올리면 그 시각의 Target·Cp·Ce·속도 표시(지금 이후는 "지금 멈출 때" 예측).
- 농도 그래프에 설정한 Ce_awake 가로줄(주황 일점쇄선).
- 제목줄에 버전 표시.

### 로그와 실행
- 모든 로그 시각을 Mac 현지 시각(KST)으로 기록(CSV `2026-12-04 12:51:03.123`, jsonl은 `+09:00`). 실기 시작 때 인터넷 시간(time.apple.com)과 비교해 0.5초 이상 어긋나면 보정합니다(`--no-clock-check`로 끔). 이전 로그는 UTC입니다.
- `run_bench.command`: 더블클릭으로 Terminal(펌프 통신)과 상태 화면을 함께 띄움.
- `install_launcher.command`: Dock에 둘 수 있는 실행 버튼 `~/Applications/AS50 TCI 실행.app`을 만듦.
- `test_idle_alarm.py`: 대기 알람, STOP 지연, fail-safe 무응답을 가상 펌프로 확인.
- `--version`, `--sim-stop-lag`, `--sim-failsafe-after`, `--no-trace`, `--no-clock-check` 옵션.

## [0.2.0] - 2026-12-04 (오전)

- 상태 화면을 TCI 워크스테이션 배치로 바꿈: 펌프별 Cp·Ce·목표 그래프와 속도 그래프, 오른쪽 수치 패널, 아래 단축키 도구막대. 배치와 단축키 구조는 아산펌프 2.1.5를 참고했습니다(`NOTICE.md` 3절).
- F2 약물 정보(환자·약물·모델·PK 파라미터·tPeak로 ke0 조정·주사기·Ce_awake·부피 상한, 프로필 저장), F5–F8 시작·일시정지·정지·해제, Ctrl+E/P/S/B/M/W, F11 이벤트, F12 기록과 CSV 내려받기.
- 펌프 2대(`--port2`, `--sim --pumps 2`).
- TMR=10,2를 설정 맨 끝, 제어 루프 시작 직전에 보내도록 순서 변경.

## [0.1.0] - 2026-12-04 (새벽)

- stanpumpR TCI API v1 계산을 Python으로 옮긴 `tci_engine.py`(Shafer–Gregg 1992). stanpumpR 결과와 속도 99/99, 모델 48/48, 폐루프 8/8 일치(FauxTCI 픽스처).
- 아산펌프 계열 고전 모델 추가(Schnider ke0 0.456 고정과 tPeak 방식, modified Marsh, Marsh/Diprifusor, Minto, Schüttler 2020). 아산펌프 ini 수식 기준값 5/5 일치.
- `tci_as50.py` 컨트롤러: API §7 안전 규칙, 백엔드 `local`/`stanpumpr`, 가상 펌프 `sim_as50.py`, 기본 상태 화면.
- `as50.py`: AS50 RS-232 드라이버(9600 8N1, CRC-16/XMODEM, Programmer's Manual AS3AB3008).
