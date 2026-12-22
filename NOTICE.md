# NOTICE: 출처와 제3자 라이선스

이 저장소는 MIT 라이선스입니다(`LICENSE`). 영문판은 [NOTICE.en.md](NOTICE.en.md)입니다. 아래 프로젝트에서 가져온 부분은 각자의 MIT 라이선스를 따르며, 그 저작권 표시와 허가문을 아래에 그대로 싣습니다.

## 1. stanpumpR (알고리즘·API)

- 저장소: https://github.com/StevenLShafer/stanpumpR (`DESCRIPTION`: `License: MIT + file LICENSE`)
- 가져온 것: `tci/tci_engine.py`는 stanpumpR의 `R/tci.R` `tciRate()`, `R/tci-api.R` `tciApiCompute()`와 API 규약 `docs/tci-api.md` v1.0을 Python으로 옮긴 것입니다. `tci/tci_as50.py`가 지키는 안전 규칙도 같은 문서 §7을 따릅니다. `tci/tci_pk.py`의 최신 모델(Eleveld 프로포폴·레미펜타닐, Kim, Gepts, Eleveld 2025 레미마졸람)과 약물 라이브러리 값도 stanpumpR에서 왔습니다.
- 알고리즘 원 논문: Shafer SL, Gregg KM. Algorithms to rapidly achieve and maintain stable drug concentrations at the site of drug effect with a computer-controlled infusion pump. J Pharmacokinet Biopharm 1992;20:147-169 (PMID 1629794).
- 라이선스 원문 (2026-12-04 GitHub `LICENSE.md`에서 확인):

```
MIT License

Copyright (c) 2019-2026 Steven L. Shafer and contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## 2. FauxTCI (검증 픽스처·모델 이식)

- 저장소: https://github.com/StevenLShafer/FauxTCI (MIT)
- 가져온 것: `tci/fixtures/`의 `models.json`, `rate-cases.json`, `closed-loop.json`은 FauxTCI `test/fixtures`이고, stanpumpR가 직접 낸 결과입니다. `tci/test_tci_engine.py`가 이 값과 Python 이식을 대조합니다. 라이선스 원문은 `tci/fixtures/LICENSE-FauxTCI.txt`에 같이 둡니다.

```
MIT License

Copyright (c) 2026 Steven L. Shafer

(허가문과 면책 조항은 위 stanpumpR 원문과 같은 표준 MIT 문구입니다. 전문은 tci/fixtures/LICENSE-FauxTCI.txt)
```

## 3. 아산펌프 Asan Pump 2.1.5 (화면 구성·단축키 참고)

- **UI/UX를 차용했습니다.** 상태 화면(`tci/status.html`)의 배치와 조작 구조는 아산펌프 2.1.5를 참고해 만들었습니다: 펌프별 Cp·Ce·목표 그래프와 속도 그래프, 오른쪽 수치 패널(Target, Ce, Cp, Pump Rate, Inf.Rate, Elapsed Time, Total Dose, Ce_awake, Wake up), 아래 단축키 도구막대(F2 약물 정보, F4 펌프 전환, F5 시작, F6 일시정지, F7 정지, F8 해제, Ctrl+E/P 효과처·혈장 목표, Ctrl+S 주사기, Ctrl+B 볼루스, Ctrl+M Cp_max, Ctrl+W Ce_awake, F11 이벤트, F12 기록).
- **가져오지 않은 것:** 아산펌프의 프로그램 코드, 그림·아이콘 같은 자원, 설정(`Setting/*.ini`) 파일은 이 저장소에 없습니다. 화면은 HTML로 새로 그렸고, 인터페이스는 참고 대상으로만 썼습니다.
- **모델 설정 참고:** 고전 모델 가운데 Marsh(Diprifusor ke0 0.26/분)와 Schüttler 2020 레미마졸람의 계수·ke0 선택은 아산펌프 2.1.5 `1% LCT propofol.ini`, `Remimazolam.ini`에 적힌 수식을 기준으로 맞췄습니다. 계수 자체는 출판된 논문 값이며, 각 값의 출처는 `tci/tci_pk.py`와 `tci/README_TCI.md` 「출처」에 있습니다. 아산펌프의 모델 구성 근거: Yi 2019, Acta Anaesthesiol Scand (PMID 30690713).

## 4. Baxter Auto Syringe AS50 매뉴얼

통신 규약과 알람 처리는 Programmer's Manual AS3AB3008, Operator's Manual 07-19-B3-430, Service Manual AS3AB3001의 쪽수를 근거로 적었습니다. **매뉴얼 원문은 Baxter Healthcare Corporation의 저작물이며 MIT 라이선스 대상이 아니므로 이 저장소에 싣지 않습니다.** 쪽수만 인용합니다.

## 5. TIVA PK Simulator v3.4 (시뮬레이터 화면 구성·Rate Solver)

- 저장소: https://github.com/slrmwm/Anesthesia-PKPD-Common-drug (이 저장소와 같은 저자 Juseok Oh의 작업. 파일 머리말에 「Created with Perplexity Computer」라고 적혀 있음). 별도 라이선스 파일이 없는 저장소이며, 저자 본인이 이 저장소에 MIT로 다시 싣는 것입니다.
- **따른 것:** `tci/pkpd.html`의 화면 구성(약물 탭, 투여 방식, 모델 A/B 겹쳐 보기, BIS 패널, Rate Solver, Combined)과 `tci/tci_pkpd.py`의 Rate Solver 세 가지 문제 설정(정한 시점의 속도, 초과 없는 부하 용량, 구간별 속도표).
- **가져오지 않은 것:** 그 페이지의 JavaScript 계산 엔진, BIS 식(propofol Ce50 2.01, remimazolam Emax 56.7: 원 논문 값이 아니어서 제외), Chart.js(CDN), 「Created with Perplexity」 인라인 편집·화면 캡처 스크립트. 시뮬레이터의 곡선은 모두 `tci_pk.py`, `tci_engine.py`, `tci_pd.py`가 계산하고, 화면은 외부 요청 없이 새로 그렸습니다.
- 추가한 모델 값의 논문 근거와 확인 수준: [`docs/pkpd-model-verification.md`](docs/pkpd-model-verification.md).

## 상표와 관계

Baxter, Auto Syringe, AS50은 각 소유자의 상표입니다. 이 프로젝트는 Baxter, stanpumpR·FauxTCI 저자, 아산펌프 개발진과 관계가 없고 이들의 보증을 받지 않았습니다.
