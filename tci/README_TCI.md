# AS50 TCI 벤치 컨트롤러 (stanpumpR TCI API 기반)

> **물로만 하는 벤치 시험용입니다. 사람에게 절대 연결하지 마세요.** 임상 사용에 대한 검증을 받지 않았습니다. AS50 프로그래머 매뉴얼에 따르면 원격 제어 소프트웨어의 검증 책임은 사용자에게 있습니다.

화면 캡처는 [`../README.md`의 「화면」](../README.md#화면)과 [`../docs/screenshots/`](../docs/screenshots/)에 있습니다.

## 무엇을 하나

- **계산.** 10초마다 stanpumpR TCI API v1 요청을 하나 만듭니다(STANPUMP·stanpumpR·FauxTCI와 같은 10초, 아래 「계산 주기와 펌프 조회 주기」). 계산한 속도를 AS50 자릿수로 내린 값이 지금 속도와 다를 때만 PRIRATE를 보냅니다. 요청에는 전체 주입 이력, 펌프 한계, 목표 농도가 들어갑니다. 계산하는 쪽(백엔드)은 둘 중 하나를 고릅니다.
  - `--backend local` (기본): `tci_engine.py`가 계산합니다. stanpumpR의 R 코드(`R/tci.R`, `R/tci-api.R`)를 Python으로 옮긴 것으로, R 없이 바로 돌아갑니다. 아산펌프에서 흔히 쓰는 모델도 이 방식으로만 돌릴 수 있습니다.
  - `--backend stanpumpr`: Mac에서 실행 중인 stanpumpR 서버(`http://127.0.0.1:8000`)에 요청합니다. stanpumpR의 기본 모델만 쓸 수 있습니다. 같은 요청을 로컬 엔진으로도 계산해서 두 결과의 차이를 화면에 보여 줍니다.
- **펌프 적용.** 계산 결과는 API 안전 규약(stanpumpR `docs/tci-api.md` §7)을 따라 AS50에 적용합니다.
  - 응답이 요청과 맞는지 확인합니다: requestId, drug, target, units, now.
  - 확인된 응답은 도착하는 즉시 적용합니다.
  - 각 명령은 holdSeconds 동안 유지합니다. 그때까지 새 응답이 없으면 fallback 속도로 최대 maxSeconds 동안 돌리고, 그다음 정지하고 경보를 냅니다.
- **펌프 감시.** 2초마다 STATUS와 TVI를 읽습니다(읽기만 하고 속도는 바꾸지 않습니다). 아래 중 하나라도 생기면 **FAULT**가 걸립니다.
  - 알람 비트: BLOCKED, EMPTY, MOUNT, COMMTIMEOUT, COMMFAIL, BATTFAIL
  - REMOTE(Computer Control) 해제
  - 펌프가 스스로 멈춤
  - 응답 3회 연속 없음
  - 부피 한도 도달
  - 펌프가 명령한 속도를 받지 않음

  FAULT가 걸리면 펌프를 세우고 TCI를 끝냅니다. 다시 하려면 `reset`이 필요합니다.
- **대기 알람(PUMP IS IDLE) 끄기.** 아래 「대기 알람」 참고. 펌프를 일부러 세워 둔 동안에는 SILENCE를 보내 대기 알람을 끄고, 다른 알람은 건드리지 않습니다.
- **터미널.** 몇 초마다 상태 한 줄을 출력하고 명령을 입력받습니다.
- **상태 화면.** `http://127.0.0.1:8765/`. TCI 워크스테이션 배치(펌프별 Cp·Ce·목표 그래프와 속도 그래프, 오른쪽 수치 패널, 아래 단축키 도구막대)이고, 약물·모델·공변량·PK 파라미터를 화면에서 고르고 고칩니다. 아래 「상태 화면과 단축키」 참고.
- **펌프 2대(최대).** 상태 화면 오른쪽 위 **「＋ 펌프 2 연결」**로 프로그램을 켠 채 두 번째 AS50을 붙입니다. USB-RS232 어댑터를 하나 더 꽂고 포트를 고른 뒤 「물만」 확인란을 체크하면 Pump2가 「연결 중」으로 나타나고, 그 펌프에서 REMOTE CONTROL Y + LOCK을 누르면 연결됩니다. 기본 약물은 레미펜타닐(Minto)이니 Pump2를 고른 뒤 F2에서 바꿉니다. Pump2를 기다리는 동안에도 Pump1은 그대로 작동합니다. 연결을 끊으려면 Pump2 머리줄의 「연결 끊기」(정지 상태에서만, STOP을 보내고 기록을 닫음). 시작할 때부터 붙이려면 `--port2`(실제) 또는 `--sim --pumps 2`. 펌프마다 약물·모델·주사기·목표·로그가 따로이고, 두 대일 때는 화면이 위아래로 나뉘고 수치 패널이 3칸씩 줄어듭니다.
- **기록.** `logs/` 폴더에 CSV(1초마다)와 JSONL(계산 주기마다) 파일로 남깁니다.

## 파일

| 파일 | 내용 |
|---|---|
| `tci_as50.py` | 컨트롤러 본체: 펌프 통신, 안전장치, 터미널, 웹 서버 |
| `tci_engine.py` | stanpumpR TCI API 계산의 Python 이식본 (Shafer–Gregg 1992, PMID 1629794) |
| `tci_pk.py` | 약물 모델과 PK 계산(고유값, 계수, tPeak에서 ke0 구하기) |
| `status.html` | 상태 화면 |
| `tci_pd.py` | 예측 BIS(PD) 모델: propofol Eleveld 2018, remimazolam Eleveld 2025 + 대사체 CNS7054. 화면 표시와 로그 전용 |
| `tci_pkpd.py` + `pkpd.html` | PK/PD 시뮬레이터(F3)의 계산과 화면. 계산 전용이며 펌프 쪽 코드를 import하지 않음 |
| `sim_as50.py` | 시뮬레이션 펌프 (하드웨어 없이 시험할 때) |
| `test_tci_engine.py` + `fixtures/` | stanpumpR가 직접 낸 결과와 비교하는 검증 테스트 (FauxTCI 픽스처, MIT, © Steven L. Shafer) |
| `test_pkpd.py` | 논문식 remimazolam 모델, 예측 BIS, 시뮬레이터·Rate Solver, 펌프와의 분리, 화면의 외부 주소 유무 확인 (마지막 줄 ALL OK) |
| `test_idle_alarm.py` | 대기 알람(PUMP IS IDLE), STOP 뒤 RUNNING 지연, fail-safe 무응답, 속도 변경 때 흐름 끊김에 대한 TVI 맞추기를 가상 펌프로 확인 (몇 분, 마지막 줄 ALL IDLE CHECKS OK) |
| `run_bench.command` | 실기 물 시험 실행기: Finder에서 더블클릭하면 Terminal 창(펌프 통신)과 상태 화면이 함께 뜸 |
| `install_launcher.command` | 위 실행기를 누르는 버튼 앱 `~/Applications/AS50 TCI 실행.app`을 만듦(Dock에 끌어다 두면 한 번 클릭으로 실행). 이미 실행 중이면 창만 앞으로 가져옴. 폴더를 옮기면 다시 실행 |
| `../macos/install.sh` | Mac용 원클릭 설치기(한 줄 명령): Python(없으면 받아 둠)·pyserial, `~/Applications`의 「AS50 TCI 실행」·「AS50 TCI 연습」 앱. 실행기는 `../macos/run_bench_mac.command`. 위 두 `.command`와 `~/as50venv`는 건드리지 않음. 자세한 내용은 [README](../README.md) 「Mac에 원클릭 설치」 |
| `../windows/install.ps1` | Windows 10·11 노트북용 원클릭 설치기(한 줄 명령 또는 압축본의 `install.cmd`): Python·pyserial, 시작 메뉴 항목 「AS50 TCI 실행」·「AS50 TCI 연습」. 실행기는 `../windows/run_bench_windows.py`. 자세한 내용은 [README](../README.md) 「Windows 노트북에 원클릭 설치」 |
| `../linux/install.sh` | Linux(Omarchy) 노트북용 원클릭 설치기: pyserial, USB 어댑터 권한, 앱 실행기 항목 「AS50 TCI 실행」·「AS50 TCI 연습」. 실행기는 `../linux/run_bench_linux.sh`. 자세한 내용은 [README](../README.md) 「Linux 노트북에 원클릭 설치」 |
| `logs/serial_<시각>.log` | 실기에서 펌프와 주고받은 모든 메시지(시각, TX/RX/TIMEOUT). fail-safe 직전 통신을 확인할 때 봄. `--no-trace`로 끔 |
| 로그 시각 | `logs/tci_*.csv`·`.jsonl`·`serial_*.log`, 터미널, 상태 화면 기록이 모두 **Mac 현지 시각(KST)**입니다. CSV는 `2026-12-04 12:51:03.123`, jsonl은 `2026-12-04T12:51:03.123+09:00` 형식입니다. 실기 시작 때 인터넷 시간(time.apple.com, 안 되면 time.google.com)과 Mac 시계를 한 번 비교해 결과를 로그 첫 줄 `clock:`에 남기고, 0.5초 이상 어긋나면 모든 기록 시각을 그만큼 보정합니다. 인터넷이 안 되면 Mac 시계를 그대로 씁니다. `--no-clock-check`로 끔. 2026-12-04 12:50 이전 로그는 UTC(Z, 현지 시각 −9시간)입니다. 펌프로 보내는 dosing history는 엔진 규약대로 UTC로 둡니다 |
| `../as50.py` | 기존 AS50 RS-232 드라이버 (한 단계 위 폴더에 있어야 함) |

## 약물 모델

| 키 | 모델 | 근거 |
|---|---|---|
| `propofol:eleveld` | Eleveld 2018, tPeak 1.6분 | Br J Anaesth 2018;120:942, PMID 29661412 (stanpumpR 기본) |
| `remifentanil:eleveld` | Eleveld 2017. BMI ≥30이고 18세 이상이면 Kim 2017 | PMID 28509794, 28509796 (stanpumpR 기본) |
| `sufentanil:gepts` | Gepts 1995, tPeak 5.6분 | PMID 8533912 |
| `remimazolam:eleveld-paper` | Eleveld 2025 **논문식**(p. 211 단순식, 체중 기준, opioid 병용 항). remimazolam 기본값 | Br J Anaesth 2025;135:206, PMID 40312166, PMC12597572 |
| `remimazolam:eleveld` | Eleveld 2025, ke0 0.298/분. stanpumpR 이식본(FFM 기준, opioid 항 없음). `--backend stanpumpr`가 쓰는 모델 | PMID 40312166 |
| `propofol:schnider` | Schnider 1998, ke0 0.456/분 고정 (상용 펌프 방식) | PMID 9605675, ke0: Schnider 1999 PMID 10360845 |
| `propofol:schnider-tpeak` | Schnider 1998, 환자마다 tPeak 1.6분에서 ke0 계산 (STANPUMP/stanpumpR 방식) | 두 방식의 차이: Absalom 2009 PMID 19520702 |
| `propofol:marsh` | modified Marsh: Marsh 약동학에 ke0 1.21/분 (tPeak 1.6분) | Marsh 1991 PMID 1859758. 미세상수는 Miller 10판 Table 23.6, ke0는 Struys 2000 (PMID 10691226) |
| `propofol:marsh-diprifusor` | Marsh 원형(Diprifusor, 아산펌프 [Marsh]): 같은 약동학에 ke0 0.26/분 (tPeak 3.92분) | Miller 10판 Table 23.6, 노규정 3판 p.356 Table 9, 아산펌프 `1% LCT propofol.ini` |
| `remifentanil:minto` | Minto 1997, ke0 = 0.595 − 0.007(나이−40) | PMID 9009935 |
| `remimazolam:schuttler` | Schüttler 2020 (아산펌프 [Schuttler-Eisenried]): V1 4.7 L/75 kg, V2 14.5 L, V3 15.5 L, CL 1.14 / 1.04 / 0.19 L/min, ke0 0.27/분 | PMID 31972655. 계수는 아산펌프 `Remimazolam.ini`, V1은 Miller 10판 Table 23.4 |
| `remimazolam:zhou` | Zhou 2020. **시뮬레이터(F3) 비교 곡선 전용**, 펌프 설정에는 나오지 않음. keo 8.08/h는 BIS 효과처 | J Clin Anesth 2020;66:109899, PMID 32585566 (전문은 직접 확인 못 함) |

아산펌프가 modified Marsh, Schnider, Eleveld를 쓴다는 근거는 Yi 2019 (Acta Anaesthesiol Scand, PMID 30690713)입니다.

Remimazolam의 두 Eleveld 키는 기준 환자(70 kg, 170 cm, 35세 남성)에서 같고, 그 밖에서는 청소율이 달라집니다. 논문식 ÷ FFM 기준이 보통 1.1 안팎이고(예: 60 kg·160 cm·65세 여성 1.17 대 1.02 L/min), 마르고 키 큰 남성(60 kg·180 cm)에서는 0.92, 고도 비만 여성(120 kg·170 cm)에서는 1.41까지 벌어집니다. 각 값의 출처와 확인 수준은 [`../docs/pkpd-model-verification.md`](../docs/pkpd-model-verification.md)에 있습니다.

Marsh와 Schüttler에 대해 알아 둘 점:

- **Marsh 미세상수:** Marsh는 Gepts 모형의 k12 0.114를 0.112로 고쳤습니다(노규정 3판 p.356 Table 9 각주). 아산펌프 ini는 k12 줄에 0.112를 쓰지만 V2와 CL2 줄에는 0.114를 씁니다. 여기서는 Miller와 노규정 표대로 0.112를 썼습니다. 0.114라면 70 kg에서 V2가 32.50 대신 33.08 L가 됩니다.
- **Marsh ke0 0.26:** Diprifusor가 효과처 농도를 보여 주려고 넣은 값입니다. Marsh 모형 자체에는 ke0가 없습니다(노규정 3판 p.356). tPeak가 3.9분으로 길어서 효과처 모드에서는 유도 용량이 크고 도달이 느립니다(70 kg, 목표 3에서 99% 도달 약 4분 20초).
- **Schüttler 2020:** 논문 전문을 열지 못해 집단 모수표를 원문과 직접 대조하지는 못했습니다. 계수는 아산펌프 ini를 따랐고, 초록 값과는 맞습니다(청소율 1.15 L/min, Vss 35.4 L, 말기 반감기 70분: 이 계수로 68분). 초록의 t1/2ke0 2.7분은 ke0 0.257에 해당해 아산의 0.27과 조금 다릅니다. 개발 대상은 건강한 남성 20–38세, 64–99 kg이고 나이·성별 항이 없습니다.
- **레미마졸람 목표 경고:** 목표 경고 기준은 stanpumpR 라이브러리(Eleveld 기준 상한 0.6 µg/mL)를 따릅니다. Schüttler에서 흔한 목표 1 µg/mL 근처에서는 TARGET_HIGH 경고가 뜨지만 주입은 계속됩니다. 3.0 µg/mL(상한의 5배)를 넘으면 거부합니다.

## 검증 결과 (클라우드, 2026-12-03)

`python3 test_tci_engine.py` 결과는 다음과 같습니다.

- **속도 계산:** stanpumpR `tciNextRate()`의 요청·응답 쌍 99개가 모두 일치했습니다. 비교한 항목은 속도, ideal, fallback, 시각, Cp/Ce, 예측, 경고 코드입니다.
- **약물 모델:** 48개 환자×약물 조합이 모두 일치했습니다. V, CL, 고유값, ke0, tPeak를 비교했습니다.
- **폐루프:** 181단계짜리 궤적 8개가 단계마다 모두 일치했습니다.
- **아산펌프 모델:** stanpumpR에 없는 Marsh(ke0 0.26), modified Marsh, Schüttler는 아산펌프 ini 수식으로 계산한 기준값(두 환자, V·CL·ke0·tPeak)과 5/5 세트가 일치했습니다.

시뮬레이션 펌프로 한 시험은 다음과 같습니다.

- 20배속 40분: 목표 3 → 4 → 2 mcg/mL. 목표 4일 때 Ce 최대값은 4.0096으로 0.24% 넘었습니다. 펌프 TVI와 모델로 계산한 부피의 차이는 0.05 mL 이내였습니다.
- 안전 경로: 폐색 알람이 FAULT와 정지로 이어졌습니다. 부피 한도에서는 VTBI로 정지했습니다. 운전 중 PRIRATE가 거부되면 STOP → PRIRATE → PRIST로 우회했습니다.
- stanpumpR HTTP 경로: 모의 서버로 시험했습니다.
- 새 모델 8분 실행(20배속, 70 kg 50세 남): Marsh ke0 0.26 효과처 3 mcg/mL는 263초에 99%, Ce 최대 3.0012. Schüttler 효과처 1 mcg/mL는 172초에 99%, Ce 최대 1.0007, 8분 시점 42.7 mL/h(2.5 mg/mL).

## 1. Mac 준비

한 줄 설치기(`curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash`, [README](../README.md) 「Mac에 원클릭 설치」)를 쓰면 Python·pyserial 설치와 실행 앱 만들기를 알아서 합니다. 그때 Python은 `~/as50_tci/venv/bin/python`입니다. 아래는 손으로 할 때입니다.

macOS 기본 python3에는 pyserial이 없습니다. 그래서 가상환경(venv)을 하나 만들어 씁니다. 이전 AS50 시험에서 만든 venv가 있으면 그것을 써도 됩니다.

```sh
python3 -m venv ~/as50venv && ~/as50venv/bin/pip install pyserial
cd as50_tci/tci                          # 압축을 푼 위치
~/as50venv/bin/python test_tci_engine.py # 마지막 줄이 ALL OK인지 확인
```

아래 예시의 `python3`는 모두 `~/as50venv/bin/python`으로 바꿔 실행하세요.

## 2. 시뮬레이션으로 먼저 실행 (펌프 연결 없이)

```sh
~/as50venv/bin/python tci_as50.py --sim --speed 10 --model propofol:schnider
```

브라우저에서 `http://127.0.0.1:8765/`를 열고 F2로 환자·약물·모델을 정한 뒤 Ctrl+E(효과처 목표) → F5(시작)를 누릅니다. `--target 3`을 주면 화면 없이 바로 시작합니다(예전 방식). 두 펌프는 `--pumps 2 --model2 remifentanil:minto`.

### 상태 화면과 단축키

- 맨 위 배지: 빨간 **● 실제 펌프 · INFUSION** 또는 노란 **SIMULATION x배속 · 펌프 없음**. 그 옆 두 표시는 화면↔프로그램 연결과 **펌프 응답**(초록: 몇 초 전 응답, 노랑: 재시도 중, 빨강: 응답 없음)입니다.
- 펌프가 응답하지 않으면 노란 띠가 뜨고, 모델은 마지막 응답 시점부터 주입 0으로 계산합니다(Cp 상승이 멈춤). Ce는 효과처 평형 때문에 펌프가 멈춘 뒤에도 Cp에 닿을 때까지 조금 더 오르는 것이 정상입니다.
- Cp 칸 아래 **단계 / 다음 계산** 줄을 크게 보여 줍니다.
- 그래프 위로 마우스(트랙패드·손가락)를 밀면 그 시점의 Target·Cp·Ce(지금 이후는 "지금 멈출 때" 예측)와 속도가 그래프 위에 뜹니다.
- 농도 그래프의 주황 일점쇄선은 설정한 Ce_awake 값입니다(오른쪽 끝에 값 표시). Ctrl+W나 F2로 바꾸면 바로 따라 움직이고, 점선 Ce 예측이 이 선과 만나는 시점이 Wake up 시간입니다.
- **그래프 시간 창:** 농도 그래프 오른쪽 위 버튼으로 15분·30분(기본)·60분·전체를 고릅니다. 고른 값은 브라우저에 저장되고 모든 펌프에 같이 적용됩니다. ‹ › 버튼(반 창씩), 트랙패드 가로 스와이프, Shift+휠로 지난 기록을 봅니다. 지난 기록을 보는 동안에는 노란 **「지난 기록 보는 중 · 지금으로」** 버튼이 켜지고, 누르면 실시간으로 돌아옵니다. 오른쪽 수치 패널은 언제나 지금 값입니다.
- **BIS 버튼(오른쪽 아래):** 화면 오른쪽 아래 **BIS** 버튼(또는 F9) → 숫자 → Enter. 버튼에 마지막 BIS 값과 몇 분 전인지가 보입니다. 펌프가 2대면 두 펌프 기록지에 각 펌프의 Cp·Ce와 함께 같이 남깁니다.
- **Decrement time:** 수치 패널의 「Decrement 50%」는 지금 펌프를 멈추면 농도가 지금 값에서 50% 떨어지는 데 걸리는 시간(분)이고, 아래 줄에 70%·80%를 같이 보여 줍니다. 효과처 TCI는 Ce, 혈장 TCI는 Cp 기준입니다(오른쪽 위 Ce/Cp 표시). Wake up은 Ce_awake까지의 시간이고, decrement는 지금 농도에 대한 비율이라는 점이 다릅니다. 500분 넘게 걸리면 >500.
- **펌프 초기화:** 펌프는 전원이 켜져 있는 동안 지난 프로그램(주입 속도 PRIRATE, 부피 한도 PRIVTBI)과 TVI 총량을 그대로 들고 있습니다. 프로그램을 다시 켰을 때 남은 값이 있으면 펌프 칸 위에 노란 띠(「펌프에 이전 값이 남아 있습니다: TVI · 속도 · VTBI」)와 **펌프 초기화** 버튼이 뜹니다. 도구막대의 「⟲ 펌프 초기화」로도 됩니다(TCI가 대기·정지·일시정지일 때만). 누르면 STOP을 확인한 뒤 `RESETMODE`를 보내 프로그램과 총량을 지우고(Programmer's p.29: Standby에서만 받고, 이전 프로그램 값과 총량을 버림; 작동 중이면 REJECT16, p.38), MODE=1·SYRINGE·TMR=10,2를 다시 보낸 뒤 새 증례로 시작합니다. TVI가 남으면 `CLRTVI`(p.22)도 보냅니다. RESETMODE는 REMOTE·MOUNT 등 일부를 빼고 상태 비트를 모두 지우므로(App. B) 대기 알람(IDLE) 표시도 같이 꺼집니다. 남은 값은 `PRIRATE?`·`PRIVTBI?`(p.27)와 `TVI?`(p.33)로 읽습니다. 실기 확인 전입니다.
- **BIS 기록(F11):** F11 창 맨 위 BIS 칸에 커서가 가 있으므로 F11 → 숫자 → Enter로 바로 남깁니다(0–100, 모니터 값을 손으로 입력). BIS만 넣어도 되고 이벤트·징후·약물과 같이 넣어도 됩니다. 기록 순간의 모델 Cp·Ce·Target이 같이 저장되고, 그래프 세로선에 "LOC · BIS 45"처럼 표시됩니다. F12 이벤트 표에 BIS·Ce 열이 있고, F12 오른쪽 위 **기록지 CSV**(`/api/events.csv?pump=N`)로 내려받습니다.

| 키 | 동작 |
|---|---|
| F2 | Drug Information: 환자(ID, 나이, 성별, 체중, 키, 혈청 크레아티닌은 기록용), 펌프별 약물, Inf.Regimen(effect/plasma), PK 모델, Opioid 병용(remimazolam 논문식에서만), PD Model(예측 BIS, 기본 None), PK 파라미터(V1, k10, k12, k13, k21, k31, ke0; 고치면 "사용자 수정"), ke0 adjust by tpeak(Tpeak_obs에서 ke0 계산), Tpeak_calc, 목표, Cp_max, 주사기 종류·크기·농도, Vol.Present, Ce_awake, 부피 상한(시작 옵션 `--max-volume` 이하로만), Save/Load Profile(브라우저에 저장). TCI가 돌고 있으면 적용하지 않습니다(F6/F7 후). 이미 투여한 기록이 있으면 약물은 바꿀 수 없습니다(F8 새 증례). |
| F3 / 「F3 시뮬레이터」 | PK/PD 시뮬레이터를 새 창으로 엶(선택한 펌프의 환자·약물·모델·농도를 가져감). 계산 전용이라 펌프는 움직이지 않음 |
| F4 | 펌프 1/2 전환 (펌프 머리줄을 눌러도 됨). 키와 버튼은 선택한 펌프에 적용 |
| F5 | 시작(준비해 둔 목표로) 또는 일시정지에서 재개 |
| F6 | 일시정지: 펌프를 멈추고 목표는 유지. 모델 농도는 계속 계산 |
| F7 | 정지(목표 0) |
| F8 | FAULT 해제. FAULT가 아니고 멈춰 있으면 새 증례(그래프·이력·총량 초기화, 새 로그 파일) |
| ⟲ 펌프 초기화 | 펌프에 남은 속도·VTBI·TVI를 RESETMODE로 지우고 새 증례(대기·정지·일시정지일 때만) |
| F9 / BIS 버튼 | BIS 빠른 기록(오른쪽 아래). 펌프 2대면 두 기록지에 같이 |
| Ctrl+E / Ctrl+P | 효과처 / 혈장 목표. 대기 상태에서는 목표만 준비하고 F5로 시작 |
| Ctrl+S | 주사기 교체(종류·크기·농도·Vol.Present). TCI를 멈춘 상태에서만. 농도가 바뀌면 이력에 기록하고 그 뒤 계산에 씀 |
| Ctrl+B | 볼루스(mg 또는 mcg): 펌프 최대 속도로 필요한 부피만큼. 끝나면 TCI가 이어서 계산 |
| Ctrl+M | Cp_max: 효과처 TCI에서 다음 주기 끝 Cp가 이 값을 넘지 않게 속도를 낮춤(낮추기만 함). 빈칸이면 해제 |
| Ctrl+W | Ce_awake: 지금 멈추면 Ce가 이 값까지 내려가는 시간을 Wake up에 표시 |
| F11 | 이벤트 기록(BIS 수동 입력, Preoxygenation, LOC, Intubation 등, 징후, 약물·용량, 메모). 기록 순간의 모델 Cp·Ce·Target을 같이 저장. 그래프에 세로선으로 표시, JSONL에 기록 |
| F12 | 기록 보기: 이벤트 표(BIS·Ce 열), 로그, 요약(모델 부피 / TVI / 명령 부피), 펌프별 CSV와 기록지 CSV 내려받기 |
| F10 / 아래 알림 칸 | 터미널 기록: 터미널 창에 나온 알림·경고·명령 결과를 그래프 위 칸에 띄움(펌프 2대면 펌프 이름과 같이). 다시 누르거나 Esc로 닫음. 열고 닫은 상태는 브라우저에 저장 |

수치 패널: Target, Ce, Cp, Pump Rate(mL/h), Inf.Rate(mg/kg/h, ng/mL 약물은 mcg/kg/min), Elapsed Time(첫 시작 뒤), Total Dose, Ce_awake, Wake up, 부피 상한까지 남은 시간(5분 아래면 노란색), Decrement 50%(아래 줄 70%·80%).

Mac에서 F키를 쓰려면 fn을 같이 누르거나 시스템 설정 › 키보드에서 "F1, F2 등의 키를 표준 기능 키로 사용"을 켭니다. F11은 macOS의 "데스크탑 보기"와 겹칠 수 있으니 도구막대 버튼을 눌러도 됩니다. Ctrl 조합은 Mac 브라우저(⌘ 사용)와 겹치지 않습니다.

터미널에서 쓸 수 있는 명령은 다음과 같습니다(선택한 펌프에 적용).

| 명령 | 동작 |
|---|---|
| `t 4` | 목표를 4로 변경 |
| `t 2 plasma` | 혈장 목표 2로 변경 |
| `stop` | 즉시 정지 (목표 0) |
| `reset` | FAULT 해제 / 멈춘 상태면 새 증례 |
| `start`, `pause` | 시작·재개, 일시정지 |
| `bolus 20` | 볼루스 20 mg (ng/mL 약물은 mcg) |
| `p 2` | 펌프 2 선택 |
| `s` | 상세 상태 보기 |
| `q` | 종료 (펌프 정지) |

### PK/PD 시뮬레이터 (F3)와 예측 BIS

**시뮬레이터.** F3 또는 화면 위 「F3 시뮬레이터」를 누르면 `/pkpd`가 새 창으로 열립니다. 「계산 전용 · 펌프를 움직이지 않습니다」라고 표시되며, 실제로 `/api/simulate`와 `/api/plan` 두 요청만 보냅니다. 이 둘은 펌프 객체를 찾기 전에 답하고, 계산 모듈(`tci_pkpd.py`)은 펌프 코드를 import하지 않습니다. 곡선은 모두 이 프로그램의 Python 모델(`tci_pk`, `tci_engine`, `tci_pd`)이 계산하고 화면은 그리기만 합니다.

- 위쪽 환자 값(나이, 성별, 체중, 키)과 표시 시간(15분–12시간)은 모든 탭에 같이 적용됩니다.
- **약물 탭(Propofol, Remifentanil, Remimazolam, Sufentanil):** PK 모델 A(실선)와 비교 모델 B(점선), 투여 계획(연속 주입 / Bolus / Bolus + 주입 / 속도 변경 / TCI 목표), Cp·Ce 그래프, 예측 BIS(모델 A가 PD 모델을 가질 때), 주입 속도, Key values, 파라미터와 출처, 「표로 보기」.
- **Rate Solver:** ① 정한 시점(또는 정상 상태)에 목표가 되는 속도, ② 목표를 넘지 않는 가장 큰 부하 용량과 유지 속도, ③ 구간 끝마다 목표로 돌아오는 단계별 속도표. 「탭에 적용해 곡선 보기」는 시뮬레이터의 투여 계획만 바꿉니다.
- **Combined:** 고른 약물의 곡선을 약물마다 따로 작은 그래프로 나란히 그립니다(단위가 달라 축을 합치지 않음). 약물 사이의 상승 작용은 계산하지 않습니다.
- **주사기 펌프 한 대라는 조건:** 「펌프로 투여」하는 bolus는 bolus 속도(mL/hr)로 그만큼의 시간이 걸리고 유지 주입은 bolus가 끝난 뒤 시작합니다. `--max-rate`(기본 438 mL/hr)를 넘는 속도는 거부합니다. TCI 목표 모드는 컨트롤러와 같은 10초 주기·AS50 속도 눈금으로 계산합니다.
- 화면 구성과 Rate Solver의 문제 설정은 같은 저자의 TIVA PK Simulator v3.4(Anesthesia-PKPD-Common-drug)를 따랐습니다. 그 페이지의 계산 엔진과 BIS 식은 가져오지 않았습니다.

**예측 BIS (PD Model).** F2의 「PD Model」 또는 `--pd auto`로 켭니다(기본은 끔). 켜면 농도 그래프 아래에 예측 BIS 그래프, 수치 패널에 「BIS 예측 (모델)」 줄이 생기고, CSV 마지막 열 `bis_pred`와 F9·F11 기록에 같이 남습니다. F9로 적은 실제 BIS는 같은 그래프에 점으로 겹쳐 보입니다.

| PD 모델 | 같이 쓰는 PK 모델 | 식 |
|---|---|---|
| `propofol:eleveld2018-bis` | `propofol:eleveld` | Ce50 3.08·exp(−0.00635(나이−35)), BIS ke0 0.146·(체중/70)^−0.25 /분, 기저 93.0, γ 1.89(Ce<Ce50)/1.47(Ce>Ce50), 지연 15+exp(0.0517·나이)초 |
| `remimazolam:eleveld2025-bis` | `remimazolam:eleveld-paper`, `remimazolam:eleveld` | BIS ke0 0.145·exp(−0.0106(나이−35)) /분, Ce50 0.982·exp(−0.0164(나이−35)), 기저 93.7, 대사체 CNS7054가 Ca50 8.41 µg/mL로 경쟁, 지연 15초 |

- **표시 전용입니다.** 펌프에 보내는 속도는 예측 BIS를 보지 않습니다. 집단 모델의 전형적 예측이지 측정값이 아닙니다.
- **BIS 효과처는 TCI의 Ce와 다릅니다.** PD 모델은 자기 ke0를 따로 갖습니다. Propofol Eleveld는 펌프의 Ce가 tPeak 1.6분 기준이라 2분 안에 목표에 닿지만, BIS 효과처(ke0 0.146 /분)는 10분 넘게 걸려 따라옵니다. 수치 패널의 「BIS 효과처」가 이 값입니다.
- **Opioid 병용(`--opioids`, F2):** remimazolam 논문식에서만. 청소율 × exp(−0.139)이고, 예측 BIS의 대사체 청소율에도 논문의 opioid 항이 들어갑니다.
- PD 모델은 자기 PK 모델과만 쓸 수 있고, PK 파라미터를 직접 고친 설정에는 쓸 수 없습니다.
- Eleveld 2018의 γ는 논문 안에서 표와 식이 서로 반대로 적혀 있어 Table 3 표기를 따랐습니다(두 방식의 차이 최대 약 5 BIS). 자세한 내용과 아직 원문으로 확인하지 못한 항목은 [`../docs/pkpd-model-verification.md`](../docs/pkpd-model-verification.md).

## 3. 실제 AS50 물 시험 (처음 할 때 순서)

1. 펌프 전원을 껐다 켭니다(MODE=1을 받으려면 필요). 시린지에는 **물**을 채우고 출구는 비커로 향하게 합니다.
2. 프로그램을 **먼저** 실행합니다. 포트는 2026-12-03 시험 때 `/dev/cu.usbserial-10330`이었습니다. 바뀌었으면 `ls /dev/cu.usbserial*`로 확인하세요.
   ```sh
   ~/as50venv/bin/python tci_as50.py --port /dev/cu.usbserial-10330 --model propofol:schnider --target 3 \
       --conc 10 --max-volume 50 --weight 70 --height 170 --age 50 --sex male
   ```
   `WATER`를 입력하면 프로그램이 펌프를 1초마다 폴링하면서 기다립니다.
   - 더 간단한 방법: Finder에서 `run_bench.command`를 더블클릭합니다. 포트를 찾아 위 옵션(`--target` 없음)으로 실행하고, Terminal 창에는 펌프 통신(상태 줄, 이벤트, 명령)이, 브라우저에는 상태 화면 http://127.0.0.1:8765/ 이 뜹니다. 목표가 없으므로 상태 화면에서 F5를 누르기 전에는 주입하지 않습니다. 실행기를 두 번 열면 두 프로그램이 같은 포트를 씁니다. 한 창만 쓰세요.
3. 그 상태에서 펌프의 REMOTE CONTROL을 Y로 하고 LOCK을 겁니다. 펌프는 60초 동안 통신이 없으면 원격 모드를 풉니다(12-03 시험에서 확인). 그래서 프로그램이 먼저 돌고 있어야 합니다.
   - REMOTE가 확인되면 프로그램이 MODE=1, SYRINGE=T,60(35 mL 시험과 같은 값), TMR=10,2를 설정하고 TCI를 시작합니다.
   - 부피 한도(`--max-volume`)는 기본 50 mL입니다(2026-12-04 사용자 요청으로 20 → 50). 60 mL 주사기(SYRINGE=T,60)에 물을 50 mL 넘게 채워 두세요. 그보다 적으면 상한보다 먼저 펌프의 EMPTY 알람이 멈춥니다.
4. 처음 시험할 때 눈으로 확인할 것 (**아직 실제 펌프에서 확인하지 못한 동작**):
   - **운전 중 속도 변경:** 펌프가 돌고 있는 상태에서 PRIRATE를 받는지 봅니다. 거부하면 프로그램이 STOP → PRIRATE → PRIST로 바꿔서 계속합니다. 로그에 `refused`가 찍히는지 확인하세요.
   - **멈춘 뒤 재시작:** STOP 후 PRIST로 다시 출발하는지 봅니다(waitingForPeak 단계에서 생깁니다).
   - **소수 속도:** 10 mL/h 미만 속도(`6.32`)와 1 미만 속도(`.50`)를 받는지 봅니다.
   - **VTBI 재설정:** 재시작할 때 PRIVTBI를 다시 설정할 수 있는지 봅니다. 거부되면 경고만 남기고, 소프트웨어 부피 한도는 그대로 작동합니다.
   - **통신 끊김 시 자동 정지:** 펌프가 돌고 있을 때 터미널에서 Ctrl-Z로 프로그램을 일시정지합니다. 10초 안에 펌프가 스스로 멈추는지(TMR=10,2) 확인하세요. 확인한 뒤 `fg`로 되돌리면 COMMTIMEOUT 때문에 FAULT가 뜨는데, 이것이 정상입니다. 그다음 `q`로 종료합니다.

   **실기 결과 (2026-12-04, 펌프 V7.01.05, 물)**
   - 원격 연결, MODE=1, SYRINGE=T,60, TMR=10,2 설정: 정상.
   - 운전 중 PRIRATE: 받습니다(멈추지 않고 속도가 바뀜). 볼루스도 정상.
   - **STOP 직후 RUNNING 지연:** 펌프가 STOP에 ACK를 보낸 뒤에도 STATUS의 RUNNING 비트가 2–4초 남았습니다. 3.2초에 다시 보낸 STOP은 REJECT07(이미 멈춤)이었고 TVI도 더 늘지 않아, 실제로는 멈췄고 상태 비트만 늦게 바뀐 것으로 봅니다. 처음 버전은 이것을 "pump is running but the controller did not start it" FAULT로 잘못 잡았습니다. 지금은 STOP 뒤 8초까지 RUNNING을 허용하고, 4초가 지나도 남아 있으면 STOP을 한 번 더 보내며, 8초가 지나도 남으면 FAULT를 띄웁니다. STOP 직후 다시 시작할 때는 RUNNING이 꺼질 때까지 기다린 뒤 PRIRATE/PRIST를 보냅니다. 터미널에 `pump: RUNNING cleared x.x s after STOP`이 찍히면 정상입니다. `test_idle_alarm.py`가 지연 3초·5초(FAULT 없음)와 12초(FAULT)를 확인합니다.
   - **덜 들어감:** 펌프가 명령보다 적게 넣습니다. 오전 시험에서 약 7%(11.2 mL 중 0.76 mL), 12:55–13:16 시험(22분)에서 TVI 17.00 mL 대 명령 기준 모델 18.43 mL로 약 8% 적었고, API가 DELIVERY_MISMATCH(`volumeInfused 169 mg vs history 182.891 mg`)를 냈습니다. 유지 단계에서 PRIRATE 한 번마다 약 1–1.4초어치 흐름이 빠지는 것으로 추정하며(추정, 펌프가 새 속도로 바꾸는 동안 모터가 잠깐 서는 것으로 봄), 시작할 때도 약 2초 늦게 나가 시작마다 약 0.25 mL를 모델이 더 셉니다. **0.4.0부터 모델은 펌프 TVI를 따라갑니다**(아래 「안전장치 요약」의 TVI 맞추기). 명령한 속도로 계산한 부피는 CSV `cmd_ml` 열과 F12 요약에 따로 남깁니다.
   - **M016015 재발 없음(1회):** 2초 폴링·0.2초 간격으로 바꾼 뒤 12:55–13:16 시험 22분 동안 M016015가 나지 않았습니다. 한 번의 결과이므로 더 시험해야 합니다.
   - **ERROR M016015 (fail-safe, 11:24–11:49 시험 6번 중 5번):** 시작 후 20초–3분 사이에 펌프가 ERROR M016015를 띄우고 응답을 멈췄습니다. 시작(PRIST) 뒤 10–16초나 STOP 뒤 6–20초에 생긴 경우가 많았습니다. Service Manual §6.4(p.6-9)는 M016015를 "sys task failed to wake up **또는** serial communication overrun"으로 적고, fail-safe가 나면 펌프는 통신을 멈춥니다(Programmer's p.19). 명령 속도는 모두 펌프가 알려 준 MAXRATE 438 mL/h 이하였고(알고리즘의 이상 속도가 더 커도 438로 자름), 12-03에 438 mL/h로 288초를 돌렸을 때는 오류가 없었으므로 최대 속도 초과가 원인일 가능성은 낮습니다. 통신 부담이 원인일 수 있어(추정) 폴링을 1초에서 2초로 늘리고, 메시지 사이에 0.2초 간격을 두며, 모든 송수신을 `logs/serial_*.log`에 남깁니다. 12-03에는 M013055(보조 CPU 통신 시간 초과, p.6-9)도 있었으므로 펌프 디지털 보드 문제일 가능성도 있습니다. 다시 나면 전원을 껐다 켠 직후 키를 누르기 전에 `[EVENT=2,0]`으로 fail-safe 기록 10건을 받을 수 있습니다(Programmer's p.23–24).
   - 아직 확인할 것: 2초 폴링과 메시지 간격으로 M016015가 계속 안 나는지, TVI 맞추기 뒤 DELIVERY_MISMATCH가 사라지는지, 멈춘 뒤 PRIST 재시작, 소수 속도, PRIVTBI 재설정, Ctrl-Z 자동 정지, 대기 알람이 원격 잠금만으로 무음인지와 SILENCE를 받는지.
5. 끝내려면 `q`를 입력합니다. 프로그램은 종료할 때 펌프에 STOP을 보냅니다. 펌프가 아직 원격 모드면 10초 뒤 COMM TIMEOUT 알람이 울립니다(TMR=10,2, 정상). 울리지 않게 하려면 `q` 전에 펌프의 LOCK을 눌러 원격을 풀어 두세요. 그러면 프로그램은 REMOTE 해제로 FAULT를 띄우는데, 이것도 정상입니다.

## 대기 알람 (PUMP IS IDLE)

**무엇인가.** 펌프가 Standby(주입 정지) 상태로 2분 넘게 있거나, 주입을 멈춘 뒤 15초 안에 키 입력이 없으면 PUMP IS IDLE이 뜹니다(Operator's Manual 07-19-B3-430 p.19, p.78, p.81). 공장 설정 IDLE ALARM Y에서는 연속음 알람이고(Service Manual §8.6 p.8-21), N이면 2분마다 15번 울리는 알림입니다(Operator's p.65). 설정으로 완전히 끌 수는 없습니다(Service §8.4.6.1 p.8-17). STATUS의 IDLE 비트(1:1)는 키를 눌러야만 지워집니다(Programmer's App. B p.B-1). TCI는 F5 전 대기, waitingForPeak, F6, F7에서 펌프를 일부러 세우므로 이 알람이 자주 걸립니다.

**프로그램이 하는 일.** 아래가 모두 맞을 때만 `[SILENCE]`를 보냅니다(Programmer's p.30: 지금 울리는 소리를 2분 끄고, 다시 보내면 2분이 새로 시작되며, 그 뒤에 새로 생긴 알람은 다시 울림).
- STATUS에 IDLE과 REMOTE가 있고, 펌프가 멈춰 있고(RUNNING 없음, 볼루스 아님), FAULT가 걸려 있지 않음
- 다른 알람·알림 비트가 하나도 없음(`as50.TONE_FLAGS`: 폐색, EMPTY, 주사기 장착, 배터리, VOLUME LIMIT, COMM TIMEOUT/FAULT 등)

보내는 때는 IDLE을 처음 본 순간, 정지 후 16초와 121초(그 뒤 2분마다, IDLE 비트가 남아 있어도 새 알람을 바로 끄려고), 그리고 30초마다입니다. FAULT일 때는 일부러 끄지 않습니다. 대기음이 "멈춰 있는 펌프를 확인하라"는 알림 역할을 하기 때문입니다. F8로 FAULT를 풀면 다시 끕니다. 끄고 싶지 않으면 `--no-idle-silence`.

화면 상단 줄과 터미널 상태 줄에 `IDLE(무음)` / `IDLE(silenced)`로 표시되고, 처음 보낼 때 로그에 `PUMP IS IDLE while stopped on purpose -> SILENCE`가 남습니다.

**시뮬레이션 확인(2026-12-04).** `sim_as50.py`가 IDLE을 매뉴얼대로 냅니다(연속음, 키패드 잠금 무음 효과는 없는 최악 조건). F5 전 150초 대기, 목표 3→1(펌프 정지 300초), F6 150초, F7 150초를 넣은 시나리오에서 대기음은 SILENCE 없이 약 593초, SILENCE로 12–14초(알람 9번, 한 번에 1.3–1.5초, 1초 폴링 간격)였습니다. IDLE 비트가 남는 경우(`--sim-idle-sticky`)도 14–16초였습니다. `python3 test_idle_alarm.py`로 다시 확인할 수 있습니다. 다른 알람이 있거나 펌프가 돌 때 보낸 SILENCE는 0번, 폐색 알람과 부피 상한 FAULT 뒤에도 0번이었습니다.

**펌프 설정으로 줄이기(선택, 권장).** SILENCE는 원격 모드에서만 됩니다. LOCK을 걸기 전이나 원격이 풀린 뒤에는 펌프 설정이 소리를 정합니다. IDLE ALARM을 N으로 두면 연속음 대신 2분마다 15번 울립니다.
1. 펌프를 켜고 POST(램프 시험)가 끝나면 9 → 8 → 0 → 5를 누릅니다. 키마다 에러음이 나는 것은 정상입니다(Service §8.3.1 p.8-2).
2. 날짜·시간과 소프트웨어 버전이 지나가면 `CONFIG <그룹>`이 차례로 나옵니다(LIBRARY → MODES → SYRINGES → DEFAULTS → MISC → ALERTS, Operator's p.61). ALERTS 전까지는 ▼로 N을 만들고 CONFIRM을 눌러 건너뜁니다(Service §8.3.4 p.8-3).
3. `CONFIG ALERTS`에서 Y 그대로 CONFIRM.
4. `IDLE ALARM`의 깜박이는 Y를 ▼로 N으로 바꾸고 CONFIRM(Service §8.4.6.1 p.8-17).
5. SET NEAR END, BOLUS COMPLETE, DOSE COMPLETE는 그대로 CONFIRM. **VOLUME LIMIT은 Y 그대로 CONFIRM**(PRIVTBI 부피 상한이 이 기능을 씁니다, §8.4.6.5 p.8-18).
6. UPDATING이 뜨는 동안에는 전원을 끄거나 키를 누르지 않습니다(p.8-3). CLOCK, IDENT는 N으로 건너뜁니다. 마지막 UPDATING 뒤 펌프가 POST부터 다시 시작합니다.
7. 확인: 켠 뒤 1 → 2 → 3(설정 보기 모드)에서 VIEW ALERTS → IDLE ALARM N(Service §8.2 p.8-1). 임상용으로 되돌릴 때는 같은 방법으로 Y.

**참고.** 키패드 LOCK이 걸려 있으면 대기 알람은 소리 없이 메시지만 뜬다고 Operator's Manual에 적혀 있습니다(p.58, p.78, p.81). 원격 모드는 키패드를 잠그므로(Programmer's p.17) 원격 중에는 펌프 스스로 조용할 가능성이 높지만, 실기에서 확인하지 못했습니다. SILENCE는 그 경우를 대비한 이중 장치입니다. LOCK 전에 울리면 아무 키나 눌러 끄고(Operator's p.81) REMOTE CONTROL Y + LOCK을 진행하세요.

## 4. (선택) stanpumpR 서버로 계산

R이 필요합니다. https://cran.r-project.org 에서 macOS용으로 설치하세요.

```sh
Rscript -e 'install.packages(c("remotes","plumber"), repos="https://cloud.r-project.org")'
Rscript -e 'remotes::install_github("StevenLShafer/stanpumpR")'
Rscript -e 'stanpumpR::run_tci_api(host = "127.0.0.1", port = 8000)'      # 이 창은 계속 열어 둡니다
curl http://127.0.0.1:8000/tci/v1/health                                    # 다른 터미널에서 확인
python3 tci_as50.py --sim --backend stanpumpr --model propofol:eleveld --target 3
```

화면의 "로컬 대비 차이"는 Python 이식본과 stanpumpR 서버 결과의 속도 차이입니다. 0.01 mL/h를 넘으면 경고가 뜹니다.

## 계산 주기와 펌프 조회 주기

주기가 둘입니다. 섞어 읽지 않도록 따로 적습니다.

| | 주기 | 하는 일 |
|---|---|---|
| 계산·속도 변경 | 10초 (`--interval`) | 속도를 다시 계산하고, 달라졌을 때만 `PRIRATE`를 보냅니다 |
| 펌프 조회 | 2초 (`POLL_S`) | `STATUS?`·`TVI?`를 읽기만 합니다. 알람·REMOTE 해제 감시, TVI 맞추기, TMR=10,2 유지 |

- **10초의 근거.** STANPUMP 원본은 조정 간격 `delta_seconds`가 기본 10초이고, 명령줄로도 10–60초만 받습니다(10 미만이면 10으로 되돌림; stanpumpR 저장소 `Original Stanpump/Stanpump.zip`의 `STANPUMP.C` 148·3397행, `COMMANDS.C` 147–149행). stanpumpR는 `TCI_INTERVAL <- 10 / 60`("10 s, as STANPUMP", `R/constants.R` 677행)이고, API는 1–60초를 받되 10초를 권장하며 30–60초에서는 hand-off 때문에 1–4% 넘친다고 적습니다(`docs/tci-api.md` §5.3). FauxTCI도 기본 10초입니다(`js/pump.js` `interval: 10`, `js/tci.js` `TCI_INTERVAL`). FauxTCI의 250 ms 틱(`js/app.js` `TICK_MS`)은 가상 펌프 시계를 맞추는 것이지 속도 변경이 아닙니다.
- **실기 기록.** 2026-12-04 실기 시리얼 로그 세 개(233회 PRIRATE)에서 속도 변경 간격 중앙값은 10.0초였습니다. 10초보다 짧았던 것은 2번(3.2초, 3.6초)으로, 둘 다 목표를 올린 직후 바로 다시 계산해 438 mL/h로 바꾼 경우입니다(로컬 이벤트는 즉시 다시 묻는 규칙, §7 규칙 6). 이 밖에 API가 피크 시각에 맞춰 다음 요청을 앞당길 수 있지만, 1초보다 짧게 묻지는 않습니다(§7 규칙 5).
- **간격을 늘리면(시뮬레이션, 2026-12-09, `--sim-prirate-gap 1`, 25분).** 프로포폴 Schnider 3 µg/mL에서 10→15→20초로 늘리면 속도 변경이 146→98→73번으로 줄고, 유지기 속도의 주기 간 변화(중앙값)도 7.5→3.2→3.2%로 줍니다. 대신 tPeak가 짧은 약은 넘칩니다. 레미펜타닐 Minto(20세, 100 kg, tPeak 약 1.1분) 4 ng/mL에서 최고 Ce가 10초 4.01, 15초 4.15(+3.6%)였습니다. 그래서 기본값은 10초로 둡니다. 실험하려면 `--interval 15`처럼 줄 수 있고, tPeak/3보다 길면 API가 `INTERVAL_LONG`을 경고합니다.
- **유지기 속도가 10초마다 오르내리는 이유.** 계산은 TVI 맞추기(아래)가 넣은 실제 주입량에서 다시 시작합니다(STANPUMP가 10초마다 펌프에서 주입량을 읽어 모델을 맞추던 방식, `docs/tci-api.md` §1.1). AS50 TVI는 10 mL 이상에서 0.1 mL 단위이고 바뀐 시각은 2초 조회 사이 어딘가라서, 10초 구간의 주입량에 잡음이 생깁니다. 여기에 PRIRATE마다 약 1초어치 흐름이 빠지는 것(추정)이 겹쳐, 다음 10초 속도가 그만큼 보정됩니다. 12-04 실기에서는 주기 간 변화가 중앙값 9–13%였습니다. 같은 시뮬레이션에서 TVI 맞추기를 끄면 0.2%로 매끈하지만 모델이 실제보다 1.8 mL 앞서 나갑니다. 넣은 총량은 TVI와 맞고 Ce는 목표의 약 98%(1초 손실을 넣은 시뮬레이션 2.93–2.95/3, 손실이 없으면 3.00)로 따라가므로 지금은 그대로 둡니다.

## 안전장치 요약

- **펌프 자체 정지:** TMR=10,2를 설정하므로, 프로그램이 멈추거나 죽어도 펌프가 10초 안에 스스로 섭니다.
- **부피 한도:** 두 겹입니다. 첫째, 시작할 때마다 PRIVTBI를 남은 한도의 정수 부분으로 설정합니다. 둘째, 소프트웨어가 TVI와 모델로 계산한 부피 중 큰 값이 한도에 닿으면 정지합니다.
- **속도 상한:** 펌프의 MAXRATE와 `--max-rate` 중 작은 값을 씁니다.
- **속도 반올림:** 속도는 항상 내림합니다(AS50 형식: 100 이상은 정수, 10 이상은 0.1 단위, 그 아래는 0.01 단위). 실제로 들어간 값은 펌프에 다시 물어서 확인합니다.
- **목표를 낮출 때:** 새 목표가 예측 피크보다 낮으면 응답을 기다리지 않고 바로 멈춥니다(§7 규칙 6).
- **응답 문제:** 응답이 없거나, 늦거나, 요청과 맞지 않으면 규칙 4를 따릅니다. 계산 결과로 정한 0 속도(피크 대기)일 때는 hold가 끝나도 정상으로 봅니다.
- **펌프가 응답하지 않을 때:** 첫 무응답부터 모델은 마지막 응답 시점 이후 주입을 0으로 둡니다(fail-safe는 모터를 세움). 펌프가 다시 RUNNING으로 답하면 그동안 늘어난 TVI로 빈 구간을 채웁니다. 3번 연속 무응답이면 FAULT입니다(Programmer's p.19 권고: 최소 3회 재시도). 화면은 마지막 응답 뒤 3.5초가 지나면 바로 주입 0으로 그립니다. `test_idle_alarm.py`의 fail-safe 시나리오가 확인합니다.
- **폴링:** 2초마다 STATUS와 TVI(읽기만), 메시지 사이 0.2초 간격. TMR=10,2이므로 10초 안에 메시지가 꼭 갑니다. 속도 변경은 10초 계산 주기에서만 합니다(위 「계산 주기와 펌프 조회 주기」).
- **TVI 맞추기 (0.4.0):** TVI 값이 바뀔 때마다(최소 10초 간격) 앞 구간에 실제로 들어간 부피를 stanpumpR API의 `delivered` 이력 항목(`{"from","to","delivered","units":"mL"}`)으로 넣어 모델이 펌프 TVI를 따라가게 합니다. 구간 끝은 TVI가 바뀐 두 폴링의 가운데입니다. TVI가 줄면(주사기 교체 등) 경고를 남기고 기준점을 다시 잡습니다. 그래서 API의 DELIVERY_MISMATCH(허용 2% 또는 0.5 mL)가 더는 나지 않아야 하고, 알고리즘은 덜 들어간 만큼을 다음 속도에 반영합니다. 부피 한도는 그대로 TVI와 모델 중 큰 값입니다. `test_idle_alarm.py`가 속도 변경마다 1초씩 흐름이 끊기는 가상 펌프(`--sim-prirate-gap 1`)로 모델−TVI 차이 0.15 mL 미만을 확인합니다.
- **STOP 확인:** STOP ACK 뒤 STATUS가 RUNNING을 8초 넘게 보이면 FAULT입니다(실기에서 정상 지연은 2–4초). 4초째에 STOP을 한 번 더 보냅니다. 위 「실기 결과」 참고.
- **FAULT:** 원인을 확인한 뒤 `reset`(F8)을 해야 다시 시작할 수 있습니다. 해제한 뒤 목표는 0이므로 새로 정해야 합니다.
- **화면에서 바꾸는 값의 한계:** 부피 상한은 화면에서 낮추기만 됩니다(시작 옵션 `--max-volume`이 최대). 설정·주사기 교체는 TCI가 멈춘 상태에서만 반영됩니다. Cp_max는 속도를 낮추기만 합니다. 사용자 PK 파라미터는 `--backend local`에서만 씁니다.
- **시작 순서:** TMR=10,2는 설정의 맨 마지막, 제어 루프가 폴링을 시작하기 직전에 보냅니다(2026-12-04 시뮬레이션 x10에서 시작 직후 COMMTIMEOUT이 한 번 났던 것에 대한 조치). 상태 화면은 펌프 설정 전에 먼저 뜹니다.
- **대기 알람:** 펌프를 일부러 세운 동안 PUMP IS IDLE만 SILENCE로 끕니다. 다른 알람 비트가 있거나, 펌프가 돌거나, FAULT일 때는 보내지 않습니다. 위 「대기 알람」 참고.
- **기본 부피 상한 50 mL:** 2026-12-04 사용자 요청으로 20 mL에서 올렸습니다. 20 mL일 때 70 kg 성인 Schnider 목표 3–4 mcg/mL(10 mg/mL)에서 약 15분에 닿았으므로(시뮬레이션) 50 mL면 대략 그 2.5배입니다(추정). 화면에 남은 시간을 보여 줍니다. 화면(F2)에서는 낮추기만 됩니다.

## 출처

- **알고리즘과 API:** stanpumpR (Steven L. Shafer), https://github.com/StevenLShafer/stanpumpR — `R/tci.R`, `R/tci-api.R`, `docs/tci-api.md`.
- **알고리즘 원 논문:** Shafer SL, Gregg KM. J Pharmacokinet Biopharm 1992;20:147-169.
- **모델 이식과 검증 픽스처:** FauxTCI (MIT, © 2026 Steven L. Shafer). 원문 `fixtures/LICENSE-FauxTCI.txt`.
- **라이선스:** stanpumpR(MIT, © 2019-2026 Steven L. Shafer and contributors)와 FauxTCI가 MIT라서 이 저장소도 MIT입니다. 원문과 자세한 출처는 `../NOTICE.md`.
- **화면 UI/UX:** 상태 화면의 배치(펌프별 그래프, 오른쪽 수치 패널, 아래 단축키 도구막대)와 F키·Ctrl 단축키 구조는 아산펌프 2.1.5에서 차용했습니다. 인터페이스만 참고했고 아산펌프의 코드·그림·설정 파일은 쓰지 않았습니다.
- **아산펌프 모델:** 아산펌프 2.1.5 `Setting/1% LCT propofol.ini`, `Remimazolam.ini`; Miller's Anesthesia 10판 Ch23 Table 23.4(p.644), Table 23.6(p.660); 노규정, 약동학 수식과 목표농도조절주입 3판 p.356 Table 9; Schüttler J et al. Anesthesiology 2020;132:636-651, https://doi.org/10.1097/ALN.0000000000003103 (PubMed 초록).
- **Remimazolam 논문식, 예측 BIS:** Eleveld DJ et al., Br J Anaesth 2025;135(1):206-217, doi 10.1016/j.bja.2025.02.038, PMID 40312166 (PMC12597572): p. 211, Table 1. Eleveld DJ et al., Br J Anaesth 2018;120(5):942-959, doi 10.1016/j.bja.2018.01.018, PMID 29661412: Table 3, p. 948. Zhou J et al., J Clin Anesth 2020;66:109899, doi 10.1016/j.jclinane.2020.109899, PMID 32585566: Table 2–3. 확인 수준은 `../docs/pkpd-model-verification.md`.
- **시뮬레이터 화면 구성:** 같은 저자의 TIVA PK Simulator v3.4 (https://github.com/slrmwm/Anesthesia-PKPD-Common-drug). `../NOTICE.md` 5절.
- **AS50 프로토콜:** Auto Syringe AS50 Programmer's Manual AS3AB3008 Rev.0 (`../as50.py` 참조).
- **AS50 대기 알람·설정:** Auto Syringe AS50 Operator's Manual 07-19-B3-430 (p.19, 58, 61, 65, 78, 81); Service Manual AS3AB3001 Rev.A §8.2–8.6 (p.8-1–8-21).
