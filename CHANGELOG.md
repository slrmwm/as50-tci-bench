# CHANGELOG

버전 형식은 [Semantic Versioning](https://semver.org/lang/ko/)을 따릅니다. 실기 검증을 마치지 않은 벤치 시험용이라 0.x로 둡니다. 버전 번호는 `tci/tci_as50.py`의 `__version__`에 있고, 터미널 첫 줄, 상태 화면 제목줄, 로그 첫 줄(`version`)에 찍힙니다.

## [0.9.0] - 2026-12-22

PK/PD 시뮬레이터(F3)와 예측 BIS를 넣은 판입니다. **펌프 제어 루프와 속도 계산은 바뀌지 않았습니다.** 예측 BIS와 시뮬레이터는 화면 표시·가상 곡선 전용이고 펌프에 보내는 속도에 쓰이지 않습니다.

### 추가
- **PK/PD 시뮬레이터 (`tci/pkpd.html`, `tci/tci_pkpd.py`, F3):** 상태 화면에서 F3 또는 「F3 시뮬레이터」를 누르면 새 창으로 열립니다. 약물 탭(Propofol, Remifentanil, Remimazolam, Sufentanil), 모델 A/B 겹쳐 보기, 투여 방식(연속 주입, Bolus, Bolus + 주입, 속도 변경, TCI 목표), Cp·Ce·예측 BIS·주입 속도 그래프, Key values, 표로 보기, Rate Solver(정한 시점의 속도, 초과 없는 부하 용량, 구간별 속도표), Combined(약물별 작은 그래프). 표시 시간 15분–12시간.
  - 계산은 모두 Python 모델이 하고(`POST /api/simulate`, `/api/plan`, `GET /api/meta`), 화면은 그리기만 합니다. 두 요청은 펌프 객체를 찾기 전에 답하며 `tci_pkpd.py`는 펌프 코드를 import하지 않습니다. 외부 요청·CDN 없음.
  - 주사기 펌프 한 대 조건을 반영: 펌프로 주는 bolus는 bolus 속도로 시간이 걸리고 유지 주입은 그 뒤에 시작, `--max-rate`를 넘는 속도는 거부, TCI 목표 모드는 10초 주기와 AS50 속도 눈금.
  - 화면 구성과 Rate Solver의 문제 설정은 같은 저자의 TIVA PK Simulator v3.4를 따랐습니다(`NOTICE.md` 5절). 그 페이지의 계산 엔진, BIS 식, Chart.js, Perplexity 스크립트는 가져오지 않았습니다.
- **예측 BIS (`tci/tci_pd.py`, F2의 「PD Model」, `--pd auto`):** 기본은 끔. 켜면 농도 그래프 아래 BIS 그래프, 수치 패널 「BIS 예측 (모델)」·「BIS 효과처」 줄, CSV 마지막 열 `bis_pred`, F9·F11 기록과 기록지 CSV의 `bis_pred`.
  - `propofol:eleveld2018-bis` (Eleveld 2018, PMID 29661412, Table 3): `propofol:eleveld`와만.
  - `remimazolam:eleveld2025-bis` (Eleveld 2025, PMID 40312166, Table 1): 대사체 CNS7054의 경쟁 포함. `remimazolam:eleveld-paper`, `remimazolam:eleveld`와만.
  - PK 파라미터를 직접 고친 설정에는 쓸 수 없습니다. 수치 적분 없이 닫힌 식으로 계산합니다.
- **`remimazolam:eleveld-paper`:** Eleveld 2025 p. 211의 TCI용 단순식 그대로(체중 기준, 「Opioid 병용」 항: F2 체크 또는 `--opioids`). F2 remimazolam 목록의 기본값이 됩니다.
- **`remimazolam:zhou`:** Zhou 2020 (PMID 32585566). 시뮬레이터의 비교 곡선 전용이고 펌프 모델로는 거부합니다.
- `docs/pkpd-model-verification.md`: 추가한 값의 논문 표·쪽, 확인 수준(원문 확인 / 2차 확인 / 가정), 가져오지 않은 값.
- `tci/test_pkpd.py`: 243개 항목(논문식 계수, Zhou 값, PD 식, 닫힌 식과 Runge–Kutta 비교, 시뮬레이터·Rate Solver, 펌프와의 분리, 화면의 외부 주소 유무).

### 바뀜
- **설치기 세 개가 모두 0.9.0을 받습니다.** `macos/install.sh`(0.8.0에서), `windows/install.ps1`(0.7.2에서), `linux/install.sh`(0.6.1에서)의 고정 버전을 0.9.0으로 올렸습니다. 설치기와 실행기 자체는 바뀌지 않았고, 다시 실행하면 업데이트됩니다(기록은 남음).
- `remimazolam:eleveld`의 이름표가 「Remimazolam Eleveld 2025 (FFM 기준)」으로 바뀌었습니다. 계산 값은 그대로이고(stanpumpR 이식본, FauxTCI 픽스처와 일치) `--backend stanpumpr`는 계속 이 모델을 씁니다. `--model remimazolam:eleveld`로 시작하던 명령은 그대로 동작합니다.
- 펌프별 CSV에 마지막 열 `bis_pred`가 추가됐습니다(PD Model을 끄면 빈칸). 기존 열의 순서는 그대로입니다.
- 상태 화면 제목 줄에 「F3 시뮬레이터」 버튼, F2에 「PD Model」과 「Opioid 병용」, F12 기록 표에 「BIS 예측」 열.

### 알아 둘 점
- **Eleveld 2018의 γ:** 논문의 Table 3 표기와 p. 948 식이 서로 반대라는 것을 2차 자료로 확인했고 원문·보충자료는 아직 직접 보지 못했습니다. Table 3 표기(Ce50 아래 1.89, 위 1.47)를 따랐습니다. 두 방식의 차이는 최대 약 5 BIS입니다.
- **Propofol의 Ce와 BIS 효과처:** 펌프의 `propofol:eleveld`는 tPeak 1.6분으로 ke0를 구하고(stanpumpR 방식), 논문의 BIS 효과처는 ke0 0.146/분입니다. 그래서 Ce가 목표에 닿은 뒤에도 예측 BIS는 천천히 내려갑니다.
- Eleveld 2018과 Zhou 2020은 원문 PDF를 열지 못해 논문 표를 옮긴 독립 자료들로 확인했습니다(`docs/pkpd-model-verification.md` 9절).

### 시험
- `test_pkpd.py` ALL OK(243), `test_tci_engine.py` ALL OK, `test_idle_alarm.py` ALL IDLE CHECKS OK. 앞의 둘은 Python 3.9.25, 3.13.18, 3.14.6에서 각각 통과(Linux).
- 가상 펌프(`--sim`): propofol Eleveld + 예측 BIS 20분, 펌프 2대(remimazolam 논문식 + opioid 병용 + 예측 BIS, remifentanil Minto) 15분 정상 종료. `--backend stanpumpr`에 논문식 모델, `--model remimazolam:zhou`, 맞지 않는 `--pd`·`--opioids`는 시작 전에 거부.
- 헤드리스 Chrome으로 상태 화면과 시뮬레이터의 모든 탭을 밝은·어두운 화면에서 확인: 콘솔 오류 없음, 외부 요청 없음.
- 아직: 실제 펌프에서 예측 BIS를 켠 물 시험(펌프에 보내는 명령은 그대로라 통신에는 영향이 없을 것으로 봄). Windows·Linux 설치기는 고정 버전만 바뀌었고 이 판으로 실제 PC에서 설치해 보지는 않았습니다(`windows/`는 0.7.2, `linux/`는 0.6.1 이후 그대로).

## [0.8.0] - 2026-12-11

Mac에서도 한 줄로 설치하고 Launchpad·Dock에서 누르면 바로 뜨게 한 판입니다. 펌프 제어와 TCI 계산은 바뀌지 않았습니다.

### 추가
- **`macos/install.sh`**: macOS 11 이상(Apple silicon, Intel)용 원클릭 설치기. 터미널에서 `curl -fsSL https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/macos/install.sh | bash` 한 줄로 실행합니다. 관리자 비밀번호가 필요 없습니다.
  - 프로그램을 `~/as50_tci`에 복사(`AS50_HOME`으로 바꿈). 다시 실행하면 업데이트, `tci/logs`·`venv`·`python`은 남김.
  - Python: 전용 CPython 3.14.11을 `~/as50_tci/python`에 받음([python-build-standalone](https://github.com/astral-sh/python-build-standalone) 20261210, uv가 쓰는 독립 실행형 빌드, 릴리스의 SHA256SUMS 값으로 확인, 약 24 MB). 이 Mac의 다른 Python은 건드리지 않고 Homebrew 업그레이드에도 바뀌지 않습니다. 내려받기가 안 되면 이미 있는 Python 3.9+(Homebrew, python.org, Xcode Command Line Tools; `/usr/bin/python3`는 Command Line Tools가 있을 때만), 그것도 없으면 `brew install python`.
  - pyserial은 `~/as50_tci/venv`에. 다시 실행할 때 venv가 멀쩡하면 아무것도 받지 않습니다.
  - `~/Applications`에 「AS50 TCI 실행」(실제 펌프)과 「AS50 TCI 연습」(가상 펌프) 앱, 아이콘 `macos/as50-tci.icns`(Linux 아이콘에서 만듦). Launchpad·Spotlight에 바로 나오게 등록합니다.
  - **이전 Mac 설정은 건드리지 않음:** `~/as50venv`, `tci/run_bench.command`와 그 폴더는 그대로입니다. `tci/install_launcher.command`가 만든 「AS50 TCI 실행」 앱은 지우지 않고 「AS50 TCI 실행 (이전)」으로 이름만 바꿉니다(Dock 아이콘은 이름이 바뀐 앱을 따라감).
  - 받은 압축본에서 실행할 때 붙는 격리(quarantine) 표시를 설치된 사본에서 지웁니다(안 지우면 터미널이 `.command`를 열지 않음).
- **`macos/run_bench_mac.command`**: Mac 실행기. 앱이 누르면 터미널 창에서 이것을 열고, 이미 실행 중이면 터미널과 상태 화면만 앞으로 가져옵니다(두 프로그램이 한 포트를 쓰지 않게). 포트는 `AS50_PORT` 또는 처음 보이는 `/dev/cu.usbserial*`(PL2303·FTDI), 그다음 `cu.PL2303*`·`cu.wchusbserial*`(CH340)·`cu.SLAB_USBtoUART*`(CP210x)·`cu.usbmodem*`. 기본값은 `tci/run_bench.command`와 같습니다. 프로그램이 도는 동안 `caffeinate -i`로 Mac이 저절로 잠들지 않게 하고, 끝나면 풉니다. venv가 깨졌으면(예: Homebrew Python을 지움) 설치 명령을 다시 실행하라고 알립니다. `macos/run_sim_mac.command`는 같은 실행기를 `--sim`으로.
- `macos/uninstall.sh`(이 설치기가 만든 앱 두 개만 지움), README 「Mac에 원클릭 설치」 절(한국어·영어), `tci/README_TCI.md` 「Mac 준비」에 한 줄 설치 안내.

### 고침 (`tci_as50.py`)
- **상태 화면 서버가 켜질 때 최대 35초 멈추던 것:** Python 표준 `http.server`는 서버를 열 때 주소의 이름을 역방향으로 조회합니다(`socket.getfqdn('127.0.0.1')`). GitHub의 Mac에서 이 조회가 python.org Python 3.14.10·3.15.2와 Homebrew 3.14.10에서 35.0초 걸렸고(같은 Mac의 Homebrew 3.15.2, python-build-standalone 3.14.11, Xcode 3.9.6은 0.02초), 이 서버는 펌프 설정 전에 열리므로 그동안 펌프와 통신이 없습니다. 가상 펌프(20배속)는 이 사이에 통신 시간 초과로 빠져 시작하지 못했습니다. 이제 `StatusServer`가 그 조회를 건너뜁니다. 이름은 CGI 헤더에만 쓰이는 값이라 동작은 같습니다. 실제 Mac에서 이 지연이 있었는지는 확인하지 않았습니다.

### 시험
- GitHub Actions의 Mac 두 대(macOS 26.7.2 Apple silicon, macOS 15.8.3 Intel), macOS 기본 `/bin/bash` 3.2로 확인했습니다.
  - `curl … | bash` 한 줄 설치: 전용 Python 3.14.11 내려받기와 SHA-256 확인, venv·pyserial 3.5, 앱 두 개(Info.plist 검사, 아이콘, 실행 파일), `AS50 TCI 0.8.0`.
  - `tci/install_launcher.command`로 미리 만든 「AS50 TCI 실행」 앱은 「AS50 TCI 실행 (이전)」으로 바뀌고 내용은 그대로, `~/as50venv`도 그대로.
  - 다시 실행(업데이트): venv를 그대로 쓰고 아무것도 받지 않음, `tci/logs` 유지, 이전 앱을 두 번 바꾸지 않음.
  - 「AS50 TCI 연습」 앱을 `open`으로 누름 → 터미널 창에서 가상 펌프 → 상태 화면이 4–5초 만에 응답, `caffeinate` 작동. 두 번째로 연습·실행 앱을 눌러도 프로그램은 하나. 프로그램이 끝나면 `caffeinate`도 끝남.
  - 실행기로 가상 펌프 1분(20배속) 끝까지 4초, exit 0. 어댑터가 없으면 안내 후 exit 1. venv가 없으면 설치 명령을 알려 주고 exit 1.
  - `test_tci_engine.py` ALL OK. 압축본에서 다른 폴더로 설치(원본의 `tci/logs`·`venv`는 복사 안 함)와 `macos/uninstall.sh`(이 설치기가 만든 앱 두 개만 지우고 이전 앱은 남김).
  - Python 경로: Homebrew(`brew install python`), 이미 있는 Python(Apple silicon·Intel), python.org 3.14.10(`AS50_PYTHON`)으로도 설치와 가상 펌프 실행 통과. 위 고침 전에는 python.org Python에서 가상 펌프가 시작하지 못했고, 고친 뒤 5초에 끝났습니다.
- `test_idle_alarm.py`는 GitHub의 Mac에서 「idle tone not kept short」로 실패합니다(대기음 한 번 평균, 기준 3.0초 미만: 40배속 ON 3.44초, 10배속 ON 3.14초). 0.7.2 코드도 같은 Mac에서 똑같이 실패(40배속 ON 3.94초)하므로 이번 변경 때문이 아닙니다. 이 시험은 가상 펌프를 실제보다 빠르게 돌리는데, 이 가상머신은 7.5 ms 잠들기가 약 26 ms 걸려(Python 종류와 무관하게 측정) 명령마다 가상 시간이 더 흐르는 것으로 보입니다. Linux에서는 통과합니다(ON 1.88초). 실제 속도(1배속)의 Mac에서는 이 시험으로 확인하지 않았습니다.
- 아직: 실제 Mac, 실제 USB-RS232 어댑터와 펌프.

## [0.7.2] - 2026-12-09

속도 조절 주기를 문서로 바로잡은 판입니다. 프로그램 동작은 바뀌지 않았습니다.

### 바뀜
- **문서:** `tci_as50.py` 머리말과 `tci/README_TCI.md`의 「펌프 감시」가 아직 "1초마다 STATUS·TVI"로 적혀 있던 것을 실제 값(2초, `POLL_S`)으로 고쳤습니다. 2초 조회는 읽기만 하고, 속도 변경(PRIRATE)은 10초 계산 주기에서 값이 달라질 때만 한다는 점을 같이 적었습니다.
- **`tci/README_TCI.md` 「계산 주기와 펌프 조회 주기」 추가:** 10초의 출처(STANPUMP `delta_seconds` 10초·10–60초만 허용, stanpumpR `TCI_INTERVAL`, FauxTCI `interval: 10`), 12-04 실기 로그의 속도 변경 간격(중앙값 10.0초), 10·15·20초 시뮬레이션 비교(간격을 늘리면 변경 횟수는 줄지만 레미펜타닐 Minto에서 15초에 최고 Ce +3.6%), 유지기 속도가 10초마다 오르내리는 이유(TVI 맞추기 잡음과 PRIRATE마다 약 1초 흐름 손실).

### 시험
- `test_tci_engine.py` ALL OK, `test_idle_alarm.py` 통과(동작 변경 없음 확인).

## [0.7.1] - 2026-12-09

Windows 한 줄 설치가 Python이 없는 PC에서도 Python까지 깔게 한 판입니다. `windows/install.ps1`만 바뀌었고 프로그램은 그대로입니다.

### 바뀜
- **Python 자동 설치:** 설치된 Python이 없으면 winget으로 Python 3.14(안 되면 3.13)를 이 사용자에게만 설치하고(`--source winget`), winget이 없거나 실패하면 python.org에서 가장 새 3.14.x Windows 설치 파일(새 버전 폴더에 설치 파일이 아직 없으면 그 전 것, 마지막으로 3.14.11)을 받아 조용히 설치합니다(`/quiet InstallAllUsers=0 PrependPath=1`, py 런처 포함, 관리자 권한 없이). ARM64 Windows는 arm64 설치 파일을 씁니다.
- `AS50_NO_WINGET=1`: winget을 건너뛰고 python.org 설치 파일로 설치(시험용).

### 시험
- GitHub Actions Windows 컴퓨터(Windows Server 2025, PowerShell 5.1)에서 Python을 모두 숨기고(PATH의 Python, `py.exe`; Microsoft Store 자리표시자 `python.exe`만 남김) 한 줄 설치를 돌렸습니다.
  - winget 경로: winget이 Python 3.14.10을 이 사용자에게 설치, venv·pyserial 3.5, 바로가기 두 개, `AS50 TCI 0.7.1`.
  - python.org 경로(`AS50_NO_WINGET=1`): Python 3.14.11 설치 파일을 받아 조용히 설치, 같은 확인 통과. 자리표시자 `python.exe`는 건너뜀.
  - 0.7.0의 전체 시험(한 줄 설치, 업데이트, 한글 바로가기, 가상 펌프, 엔진·대기 알람 시험, 압축본 설치와 지우기)도 다시 통과.
- 아직: 실제 USB-RS232 어댑터와 펌프, 한국어 Windows 노트북.

## [0.7.0] - 2026-12-09

Windows 노트북에서도 한 줄로 설치하고 시작 메뉴에서 누르면 바로 뜨게 한 판입니다. 펌프 제어와 TCI 계산, 상태 화면은 바뀌지 않았습니다.

### 추가
- **`windows/install.ps1`**: Windows 10·11용 원클릭 설치기. 명령 프롬프트나 PowerShell에서 `powershell -NoProfile -ExecutionPolicy Bypass -Command "…; irm https://raw.githubusercontent.com/slrmwm/as50-tci-bench/main/windows/install.ps1 | iex"` 한 줄로 실행합니다(Linux `curl … | bash`에 해당). 관리자 권한이 필요 없습니다.
  - 프로그램을 `%USERPROFILE%\as50_tci`에 복사(`AS50_HOME`으로 바꿈). 다시 실행하면 업데이트, `tci\logs`는 남김.
  - 설치된 Python 3.9+를 찾고(py 런처, python.org 설치; Microsoft Store 자리표시자는 건너뜀), 없으면 winget으로 이 사용자에게만 Python 3.13(안 되면 3.12)을 설치.
  - pyserial은 `as50_tci\venv`에.
  - 시작 메뉴 「AS50 TCI」 폴더에 「AS50 TCI 실행」(실제 펌프)과 「AS50 TCI 연습」(가상 펌프), 아이콘 `windows/as50-tci.ico`. 바로가기는 셸의 IShellLinkW로 만들어 한국어가 아닌 Windows에서도 한글 이름을 씁니다(WScript.Shell은 경로를 ANSI 코드 페이지로 바꿔 영어 Windows에서 「AS50 TCI 실행.lnk」를 저장하지 못했습니다). Add-Type이 막힌 PC에서는 WScript.Shell로 영문 이름에 만든 뒤 이름을 바꿉니다.
  - 스크립트 전체를 한 블록에 두어 `irm | iex`에서 끝까지 받은 뒤에만 실행하고, 사용자의 PowerShell 창을 닫지 않습니다. 파일은 BOM 없는 UTF-8이고, 압축본용 `windows\install.cmd`는 UTF-8로 읽어 실행합니다(Windows PowerShell 5.1이 한글을 ANSI로 읽지 않게).
- **`windows/run_bench_windows.py`**: Windows 실행기. 처음 보이는 USB-RS232 어댑터(PL2303, FTDI, CH340, CP210x)의 COM 포트를 고르고(`AS50_PORT`로 바꿈, Bluetooth 등 USB가 아닌 포트는 스스로 고르지 않음), 웹 서버가 응답하면 기본 브라우저로 상태 화면을 엽니다. 이미 실행 중이면 상태 화면만 엽니다. Ctrl+C는 프로그램이 펌프를 멈추고 끝내게 두고 실행기는 기다립니다.
- `windows/uninstall.cmd`(시작 메뉴 항목 삭제), README 「Windows 노트북에 원클릭 설치」 절(한국어·영어).

### 고침 (`tci_as50.py`, 펌프 제어 코드는 그대로)
- **펌프 2 연결 창의 포트 목록(Windows):** USB id가 있는 COM 포트를 pyserial `list_ports`로 찾습니다. 같은 어댑터인지는 macOS·Linux에서는 실제 경로, Windows에서는 COM 이름으로 비교합니다(`port_key()`).
- **기록 파일 인코딩:** 증례 CSV와 JSONL을 UTF-8로 엽니다. 전에는 시스템 기본값을 따라 한국어 Windows에서는 CP949로 저장될 수 있었습니다. macOS·Linux에서는 전과 같은 바이트입니다. `test_tci_engine.py`도 fixture를 UTF-8로 읽습니다.

### 시험
- GitHub Actions의 Windows 컴퓨터(Windows Server 2025, 영어, Windows PowerShell 5.1, Python 3.15.2)에서 확인했습니다.
  - 명령 프롬프트에서 한 줄 설치(`irm | iex`): 한글 메시지, 복사, venv와 pyserial 3.5, 바로가기 두 개(이름과 설명이 한글 유니코드, 대상·인수·아이콘·작업 폴더).
  - 다시 실행(업데이트): venv를 다시 쓰고 `tci\logs`를 남김.
  - 실행기 + 가상 펌프(목표 3): 상태 화면 응답, `/api/state` 작동 중, `/api/ports` 응답, 두 번째 실행은 상태 화면만 열고 끝남.
  - 어댑터가 없을 때(USB가 아닌 COM2만 있음): COM2를 고르지 않고 안내 후 exit 1.
  - `test_tci_engine.py` ALL OK, `test_idle_alarm.py` ALL IDLE CHECKS OK.
  - 압축본 설치(`install.cmd`, 다른 폴더)와 `uninstall.cmd`(시작 메뉴 항목 삭제).
- 시험하지 못한 것: Python이 없는 PC에서 winget 설치, 실제 USB-RS232 어댑터와 펌프, 한국어 Windows 노트북.

## [0.6.1] - 2026-12-08

Linux 노트북에서 터미널 창과 상태 화면을 한 화면에 같이 보기 어려웠던 점을 고친 판입니다. 상태 화면(`tci/status.html`)만 바뀌었고, 펌프 제어, 계산, 설치기 동작은 그대로입니다(설치기는 받을 버전 번호만 0.6.1).

### 추가
- **상태 화면 「터미널 기록」 칸:** 터미널 창에 나온 알림·경고·명령 결과(프로그램의 `say()` 줄, 펌프마다 최근 80줄)를 상태 화면 안에서 봅니다. 도구막대 오른쪽 알림 칸을 누르거나 F10으로 열고, 다시 누르거나 Esc·「닫기」로 닫습니다. 그래프 칸 위에 떠서 오른쪽 수치 패널을 가리지 않고, 맨 아래를 보고 있으면 새 줄을 따라 내려갑니다. 펌프 2대면 시간순으로 섞고 펌프 이름을 붙입니다. 열고 닫은 상태는 브라우저에 저장합니다(처음에는 닫힘). 몇 초마다 나오는 상태 줄은 수치 패널과 같은 내용이라 넣지 않았습니다.
- README 「한 화면으로 보기」: 상태 화면만 띄워 두는 법과 Omarchy 창 단축키(Super+Alt+S 스크래치패드, Super+S, Super+F).

### 확인
- 가상 펌프로 1440×900, 1280×720, 940×1050, 700×880 창에서 칸 위치, 열기·닫기(F10, Esc, 클릭)를 확인했습니다. Linux 노트북에서는 아직 보지 않았습니다.
- 0.6.0 설치 뒤 노트북에서 난 에러는 펌프를 꽂기만 하고 켜지 않았을 때 난 것으로 보여 이번 판에서 고치지 않았습니다.

## [0.6.0] - 2026-12-08

Linux 노트북(Omarchy)에서 한 번에 설치하고 앱 실행기에서 누르면 바로 뜨게 한 판입니다. 펌프 제어, 계산, 상태 화면은 바뀌지 않았습니다. Omarchy 4.0 가상머신(Try Omarchy 1.5.0, aarch64, Hyprland 0.57.2, Python 3.14)에서 설치(관리자 단계 포함: `python-pyserial` 설치, udev 규칙으로 `/dev/ttyUSB0`에 사용자 ACL `rw-`), 앱 실행기, 연습 모드를 시험했습니다.

### 추가
- **`linux/install.sh`**: 원클릭 설치기. `curl -fsSL …/linux/install.sh | bash` 한 줄이나 압축을 푼 폴더의 `bash linux/install.sh`로 실행합니다. 관리자 비밀번호는 한 번만 묻습니다.
  - 프로그램을 `~/as50_tci`에 복사(`AS50_HOME`으로 바꿈). 다시 실행하면 업데이트, `tci/logs`는 남김.
  - 배포판 패키지로 Python과 pyserial 설치(pacman `python-pyserial`, apt `python3-serial`, dnf `python3-pyserial`). 패키지로 못 넣으면 `~/as50_tci/venv`에 pip로.
  - udev 규칙 `/etc/udev/rules.d/70-as50-tci-serial.rules`: 로그인한 사용자가 USB-RS232 어댑터(PL2303 `067b`, FTDI `0403`, CH340 `1a86`, CP210x `10c4`)를 다시 로그인하지 않고 열 수 있게 `uaccess` 태그를 붙입니다. 예비로 uucp(Arch)·dialout(Debian, Fedora) 그룹에도 넣습니다.
  - 앱 실행기 항목 「AS50 TCI 실행」(실제 펌프)과 「AS50 TCI 연습」(가상 펌프), 아이콘.
  - 스크립트 전체를 `main()` 안에 두어 `curl | bash`에서 끝까지 받은 뒤에만 실행합니다.
- **`linux/run_bench_linux.sh`**: Mac `run_bench.command`의 Linux판. 터미널 창(xdg-terminal-exec, 없으면 ghostty·alacritty·kitty·foot 등)에서 프로그램을 띄우고, 웹 서버가 응답하면 상태 화면을 엽니다. 포트는 `AS50_PORT` 또는 처음 보이는 `/dev/ttyUSB*`·`/dev/ttyACM*`, 열 권한이 없으면 이유를 알려 줍니다. 이미 실행 중이면 두 번째 프로그램을 띄우지 않고, Hyprland에서는 터미널 창과 열려 있는 상태 화면 창을 앞으로 가져옵니다(새 탭을 늘리지 않음).
- `linux/uninstall.sh`(앱 항목과 아이콘 삭제, 나머지 지우는 법 안내), `linux/as50-tci.svg`.
- README 「Linux 노트북에 원클릭 설치」 절(한국어, 영어).

### 고침
- **펌프 2 연결 창의 포트 목록(Linux):** `/api/ports`가 macOS 이름(`/dev/cu.*`)만 찾아서 Linux에서는 목록이 비었습니다. `/dev/ttyUSB*`·`/dev/ttyACM*`도 찾고, 같은 어댑터를 두 이름으로 열지 않도록 실제 경로로 비교합니다(`tci_as50.py`의 `serial_ports()`). 펌프 제어 코드는 그대로입니다.

## [0.5.1] - 2026-12-07

상태 화면(`tci/status.html`)을 읽기 쉽게 다시 꾸민 판입니다. 펌프 제어, 계산, API, 단축키는 바뀌지 않았습니다.

### 바뀜
- **상태 화면 디자인:** UI/UX Pro Max 지침(접근성, 대비, 아이콘 규칙)에 맞춰 다시 꾸몄습니다.
  - 색: slate 바탕에 청록 강조색. 밝은 모드와 어두운 모드 모두 글자 대비 4.5:1 이상. 작동·경고·오류 같은 상태색은 정해 둔 토큰으로만 씁니다.
  - 글자: 가장 작은 글자 12px. 시스템 글꼴만 써서 인터넷 없이도 같게 보입니다.
  - 아래 단축키 막대: 이모지 대신 SVG 아이콘, 키 이름은 키캡 모양.
  - Target·Ce·Cp·Pump Rate·Ce_awake 칸 왼쪽에 그래프 선과 같은 색 띠. 범례 견본도 선 모양(실선, 점선, 쇄선)대로 그립니다. 그래프 선 색의 뜻(Cp 파랑, Ce 빨강, Target 검은 점선, 속도 초록, Ce_awake 주황)은 그대로입니다.
  - 그래프: 축 글자 12px, 이벤트와 Ce_awake 글자에 바탕판, 툴팁을 크게.
  - 키보드 포커스 테두리, 대화상자 입력칸과 라벨 연결, 경고 띠 `role="alert"`, 동작 줄이기 설정(prefers-reduced-motion) 존중.
  - 창 폭이 1100px보다 좁아도 수치 패널이 가려지지 않습니다.
- `docs/screenshots/` 9장을 새 화면(0.5.1)으로 다시 찍었습니다.
- 공개 저장소로 전환하면서 git 기록을 다시 썼습니다. 매뉴얼 원문을 모든 커밋에서 지웠고, 커밋 메시지의 모델 이름 줄을 뺐습니다. 커밋 해시가 모두 바뀌었습니다. 태그 v0.3.0·v0.4.0·v0.5.0은 같은 내용의 커밋을 가리키도록 다시 붙였습니다.

### 추가
- `docs/screenshots/`: 상태 화면 캡처 9장(가상 펌프, 1440×900)과 README 「화면」 절.
- 영문 `README.en.md`, `NOTICE.en.md`. README에 stanpumpR 링크.

### 고침
- 그래프 x축 마지막 시간 글자("30 min" 등)가 오른쪽 끝에서 잘리던 것.
- BIS(F9)·이벤트(F11)·펌프 2 연결 창이 넓은 화면에서 한 줄짜리 안내문 때문에 화면 폭 가까이 늘어나던 것. 안내문 폭을 520px로 묶었습니다.

## [0.5.0] - 2026-12-04

사용자 요청 네 가지(BIS 버튼, 펌프 초기화, decrement time, 펌프 2대)를 넣은 판입니다. 화면 배치는 아산펌프를 따르지 않아도 된다는 요청에 맞춰 두 펌프용 배치를 새로 짰습니다.

### 추가
- **BIS 버튼(오른쪽 아래, F9):** 숫자 → Enter로 BIS를 남깁니다. 버튼에 마지막 값과 경과 시간. 펌프 2대면 두 기록지에 각 펌프의 Cp·Ce와 함께.
- **펌프 초기화:** 펌프가 지난 세션의 주입 속도·VTBI·TVI를 들고 있으면 시작할 때 노란 띠와 버튼으로 알려 줍니다. 누르면 `RESETMODE`(Programmer's p.29, Standby에서만, 프로그램과 총량을 버림)로 지우고 MODE=1·SYRINGE·TMR=10,2를 다시 보낸 뒤 새 증례로 시작합니다. TVI가 남으면 `CLRTVI`(p.22). TCI 작동 중에는 거부합니다. 실기 확인 전입니다.
- **Decrement time:** 지금 멈추면 농도(효과처 TCI는 Ce)가 50%·70%·80% 떨어지는 시간. 「Effect(PD 없음)」 칸을 대신합니다.
- **펌프 2대를 화면에서:** 「＋ 펌프 2 연결」로 실행 중에 두 번째 AS50을 붙이고(포트 선택, 물만 확인), 「연결 끊기」로 뗍니다. Pump2가 REMOTE를 기다리는 동안이나 연결에 실패해도 Pump1은 계속 작동합니다(`--port2`로 시작할 때도 같음). 두 대일 때는 화면을 위아래로 나누고 수치 패널을 3칸씩 배치합니다.
- 가상 펌프 `--sim-residual`(지난 세션 값이 남은 펌프), `RESETMODE`·`CLRTVI` 처리. `test_idle_alarm.py`에 펌프 초기화와 decrement 시나리오.

### 바뀜
- 시리얼 기록 파일은 Pump2 이상이면 이름 끝에 `_p2`.
- 그래프가 낮으면 y축 눈금 수를 줄입니다.

## [0.4.0] - 2026-12-04

12:55–13:16 실기 물 시험(22분)에서 나온 DELIVERY_MISMATCH를 고치고, 기록지 BIS와 그래프 시간 창을 넣은 판입니다.

### 고침
- **DELIVERY_MISMATCH:** 펌프가 명령보다 약 8% 적게 넣어(TVI 17.00 mL 대 모델 18.43 mL, `volumeInfused 169 mg vs history 182.891 mg`) API가 경고를 냈습니다. 유지 단계에서 PRIRATE마다 약 1–1.4초어치 흐름이 빠지고(추정), 시작할 때 약 2초 늦게 나갑니다. 이제 TVI가 바뀔 때마다(최소 10초 간격) 실제로 들어간 부피를 stanpumpR API의 `delivered` 이력 항목으로 넣어 모델이 TVI를 따라갑니다. 명령 속도로 계산한 부피는 CSV `cmd_ml` 열과 F12 요약에 남깁니다.
- **FAULT 이유:** 펌프가 명령을 거부하면 STATUS를 읽어 알람 이름(폐색, EMPTY 등)이나 원격 모드 해제를 FAULT 문구에 적습니다. 명령에 응답이 없으면 fail-safe 가능성으로 보고 무응답 처리(주입 0 계산)를 합니다.

### 추가
- **BIS 수동 기록:** F11 창 맨 위 BIS 칸(0–100). F11 → 숫자 → Enter. 기록 순간의 모델 Cp·Ce·Target을 같이 저장하고, 그래프 세로선에 "LOC · BIS 45"처럼 표시합니다. F12 이벤트 표에 BIS·Ce 열.
- **기록지 CSV:** F12의 「기록지 CSV」(`/api/events.csv?pump=N`, 시각·경과·이벤트·BIS·징후·약물·용량·메모·Cp·Ce·Target, Excel용 UTF-8 BOM).
- **그래프 시간 창:** 15분·30분·60분·전체, ◀▶·트랙패드 가로 스와이프·Shift+휠로 지난 기록 보기, 「지금으로」 버튼. 고른 시간 창은 브라우저에 저장. 오래된 그래프 점은 버리지 않고 솎아서 보관하므로 「전체」에서 증례 전체가 보입니다.
- Baxter AS50 Programmer's·Operator's·Service Manual 쪽수를 근거로 적었습니다(매뉴얼 원문은 Baxter 저작물이라 저장소에 싣지 않습니다).
- 가상 펌프 `--sim-prirate-gap`(운전 중 속도 변경 때 흐름이 끊기는 시간), `test_idle_alarm.py` 흐름 끊김 시나리오.

### 실기 확인
- 2초 폴링·0.2초 메시지 간격으로 바꾼 뒤 22분 시험에서 ERROR M016015가 나지 않았습니다(1회).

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
