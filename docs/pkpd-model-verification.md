# PK/PD 모델 검증 기록 (시뮬레이터와 예측 BIS)

**BENCH / WATER ONLY.** 이 문서는 PK/PD 시뮬레이터와 함께 추가한 모델과 예측 BIS가 어느 논문의 어느 표·쪽에서 왔는지, 무엇을 원문으로 직접 확인했고 무엇은 못 했는지를 적은 것입니다. 여기 나오는 값은 집단 모델의 전형적 예측이며, 물 시험용 프로그램의 화면 표시와 가상 곡선에만 씁니다.

확인 수준은 세 가지로 나눠 적습니다.

- **원문 확인**: 논문 전문을 직접 읽고 값·식을 대조함.
- **2차 확인**: 원문 PDF는 열지 못했고, 논문 표를 옮겨 적은 독립된 자료 둘 이상이 서로 일치함.
- **가정**: 논문에 명시되지 않아 이 프로그램이 정한 것.

## 1. 한눈에 보기

| 항목 | 키 | 출처 | 확인 수준 |
|---|---|---|---|
| Remimazolam PK (논문식) | `remimazolam:eleveld-paper` | Eleveld 2025, Br J Anaesth 135(1):206–217, [doi:10.1016/j.bja.2025.02.038](https://doi.org/10.1016/j.bja.2025.02.038), PMID 40312166, PMC12597572. p. 211 「simplified equations」, Table 1 | 원문 확인 |
| Remimazolam PK (stanpumpR 이식, 기존) | `remimazolam:eleveld` | 같은 논문. stanpumpR가 FFM(제지방량) 기준으로 옮긴 것 | 기존 값 그대로, FauxTCI 픽스처와 일치 |
| Remimazolam PK (비교용) | `remimazolam:zhou` | Zhou 2020, J Clin Anesth 66:109899, [doi:10.1016/j.jclinane.2020.109899](https://doi.org/10.1016/j.jclinane.2020.109899), PMID 32585566. Table 2–3 | 2차 확인 (전문 못 읽음) |
| Remimazolam BIS + CNS7054 | `remimazolam:eleveld2025-bis` | Eleveld 2025 Table 1, Methods의 BIS 식 | 표 값: 원문 확인. 보충자료 NONMEM 세부: 2차 확인 |
| Propofol BIS | `propofol:eleveld2018-bis` | Eleveld 2018, Br J Anaesth 120(5):942–959, [doi:10.1016/j.bja.2018.01.018](https://doi.org/10.1016/j.bja.2018.01.018), PMID 29661412 (정오표 121(2):519). Table 3, p. 948 식 | 2차 확인 (전문 못 읽음) |

2차 확인에 쓴 자료: stanpumpR 저장소의 논문 요약 `papers/digests/PMID_29661412.md`, `PMID_40312166.md`, `PMID_32585566.md`(논문 PDF의 표를 쪽 이미지로 읽어 옮긴 것, MIT), 그리고 서로 독립된 공개 구현들(아래 각 절에 적음).

## 2. Remimazolam Eleveld 2025: 논문식 PK (`remimazolam:eleveld-paper`)

논문 p. 211의 TCI용 단순식 그대로입니다(기준: 70 kg, 35세, 남성, opioid 없음, 간 기능 정상).

```
VSIZ = WGT/70                      CSIZ = (WGT/70)^0.75
KAV3 = 0.00730817 (AGE − 35)       KSV3 = 0.287037 (여성)
KSCL = 0.162802 (여성)             KOCL = −0.139340 (opioid 병용)
V1 = VSIZ · 4.30730    V2 = VSIZ · 12.2994    V3 = VSIZ · 18.6411 · exp(KAV3 + KSV3)
CL = CSIZ · 1.11977 · exp(KSCL + KOCL)
Q2 = VSIZ^0.75 · 1.45260           Q3 = (V3/18.6411)^0.75 · 0.297838
ke0 = 0.298269 /min   (MOAA/S 효과처. TCI가 따라가는 Ce)
```

기준 환자에서 V1 4.31 L, V2 12.3 L, V3 18.6 L, CL 1.12 L/min, Q2 1.45, Q3 0.298 L/min로 Table 1과 세 자리까지 같고, 이 ke0에서 tPeak는 2.39분입니다(논문 Discussion은 「약 2.5분」).

**기존 `remimazolam:eleveld`와의 차이.** 기존 키는 stanpumpR 이식본으로, 부피와 청소율을 체중이 아니라 FFM(70 kg·170 cm·35세 남성 대비)으로 조정하고 opioid 항이 없습니다. 논문은 체중으로 조정합니다(키 자료가 일부 없어 FFM을 시험하지 않았다고 적음). 기준 환자에서는 두 값이 같고, 그 밖에서는 달라집니다. 청소율의 비(논문식 ÷ FFM 기준)는 보통 1.1 안팎이며, 20–80세·45–120 kg 범위에서 0.92(60 kg·180 cm 남성)부터 1.41(120 kg·170 cm 여성)까지입니다.

| 환자 | 논문식 V1 / V3 / CL | FFM 기준 V1 / V3 / CL | CL 비 (논문식 ÷ FFM) | Ce 0.5 µg/mL 유지 속도 (논문식 / FFM, mg/kg/h) |
|---|---|---|---|---|
| 70 kg, 170 cm, 35세 남 | 4.31 / 18.64 / 1.120 | 4.31 / 18.60 / 1.120 | 1.00 | 0.480 / 0.480 |
| 50 kg, 155 cm, 80세 여 | 3.08 / 24.65 / 1.024 | 2.67 / 21.29 / 0.919 | 1.11 | 0.614 / 0.552 |
| 60 kg, 160 cm, 65세 여 | 3.69 / 26.51 / 1.174 | 3.06 / 21.92 / 1.020 | 1.15 | 0.587 / 0.510 |
| 100 kg, 175 cm, 40세 남 | 6.15 / 27.62 / 1.463 | 5.34 / 23.91 / 1.315 | 1.11 | 0.439 / 0.395 |

(부피 L, 청소율 L/min. `tci/test_pkpd.py`가 기준값과 성별·나이·체중·opioid 계수를 확인합니다.)

- **기본값:** F2의 remimazolam 목록에서 논문식이 맨 위(기본)입니다. `--backend stanpumpr`는 stanpumpR 서버가 실제로 돌리는 `remimazolam:eleveld`만 받습니다.
- **Opioid 병용:** F2의 「Opioid 병용」 또는 `--opioids`. 청소율에 exp(−0.139340) = 0.870배. 논문식에서만 켤 수 있습니다.
- **넣지 않은 것:** Child–Pugh > 8일 때 V3 × exp(0.824).

## 3. Remimazolam Zhou 2020 (`remimazolam:zhou`, 시뮬레이터 비교 전용)

펌프 설정(F2, `--model`)에는 나오지 않고 시뮬레이터의 비교 곡선으로만 그립니다. 펌프 모델로 넣으면 거부합니다.

| 값 | 이 프로그램 | 근거 |
|---|---|---|
| CL | 61.6 L/h/70 kg, 여성 +11 %, 지수 0.75 | Table 2 |
| V1 | 2.92 L/70 kg, 지수 1 | Table 2 |
| 빠른 구획 | Q 69.6 L/h, V 9.81 L | Table 2 |
| 느린 구획 | Q 22.9 L/h, V 19.1 L | Table 2 |
| keo | 8.08 /h = 0.1347 /min, BMI > 25이면 × 1.17 | Table 3. **BIS 효과처** (MOAA/S 아님) |

- **확인 수준: 2차.** 논문 전문을 열지 못했습니다. stanpumpR 요약(`PMID_32585566.md`)과 vitaldb/tivatci 구현의 값이 서로 같고, 사용자의 TIVA PK Simulator v3.4의 `zhouParams`와도 같습니다(V2·V3 이름만 서로 바뀌어 있음). 12-14 계획서에서 미확인으로 남겼던 ke0 0.134/min과 allometric 지수 0.75/1은 이 두 자료로 맞는 것을 확인했습니다.
- **넣지 않은 것:** keo의 「Asian」 계수 × 0.520(요약 기준. 설정에 인종 항목이 없어 적용하지 않음. 적용하면 keo 0.070/min으로 효과처가 훨씬 느려짐), ASA 3의 V1·V2 항, 체외순환 항, 시간에 따른 CL 감소(IT50 31.5 h. 6시간에 약 1 %, 12시간에 약 6 %. 선형 엔진으로는 못 넣음).
- 그래서 Zhou 곡선의 **Ce는 참고만** 하십시오. Cp 비교가 이 곡선의 용도입니다.

## 4. Remimazolam 예측 BIS와 대사체 CNS7054 (`remimazolam:eleveld2025-bis`)

Eleveld 2025 Table 1과 Methods의 식입니다.

```
BIS 효과처 ke0 = 0.145 · exp(−0.0106 (AGE − 35)) /min     (TCI의 ke0 0.298과 다른 효과처)
Ce50 = 0.982 · exp(−0.0164 (AGE − 35)) µg/mL
BIS = 93.7 · (1 − (Ce/Ce50) / (1 + Ce/Ce50 + Ca/Ca50)),   Ca50 = 8.41 µg/mL,   지연 15초
```

- **γ = 1.** 논문의 BIS 식에는 γ가 없습니다(추정하지 않음). 보충자료 NONMEM 코드의 식 `BPRED = BASE − BASE·PEFFB`에도 지수가 없습니다(2차 확인).
- **CNS7054(Ca)는 경쟁적 길항으로 들어갑니다.** 주입이 길어져 Ca가 쌓이면 같은 Ce에서 예측 BIS가 올라갑니다. 예: 70 kg·35세, 0.2 mg/kg + 1 mg/kg/h 2시간 뒤 Ce 0.98, Ca 7.5 µg/mL, 예측 BIS 61 (대사체가 없다면 46).
- **CNS7054 모델 (Table 1):** 제거된 remimazolam 전량이 depot(Kdepot 0.215 /min)을 거쳐 2구획 모델로 들어감. V1 6.85 L, V2 5.12 L, CL 0.0665 L/min, Q2 0.141 L/min, 크기 (WGT/70)^0.518, opioid 병용 시 CL × exp(−0.328), 나이에 따라 Q2 × exp(0.0157 (AGE − 35)).
- **보충자료에서 온 세부 (2차 확인, 원문 직접 못 읽음):** depot로 가는 양에 분자량 비 425.3/439.3, CL에 크기^0.75, Kdepot에 크기^−0.25, 효과처는 동맥 중심 구획 농도로 구동.
- **가정:** Q2에도 크기^0.75를 적용했습니다(모약물과 같은 규칙. 요약에 명시가 없었음).
- **넣지 않은 것:** 말기 신부전·간 기능 항.
- **계산:** 수치 적분 없이 닫힌 식으로 계산합니다(대사체는 지수항 6개의 합). `test_pkpd.py`가 Cp·Ca·BIS 효과처를 4차 Runge–Kutta 적분과 5·30·90·150분에서 비교합니다(상대 오차 2×10⁻⁵ 이내).

나이에 따른 값(체중 70/70/60/50 kg): 35세 Ce50 0.982·ke0 0.145, 50세 0.768·0.124, 65세 0.600·0.106, 80세 0.469·0.090.

## 5. Propofol 예측 BIS (`propofol:eleveld2018-bis`)

```
Ce50 = 3.08 · exp(−0.00635 (AGE − 35)) µg/mL          (θ1, θ7)
BIS 효과처 ke0 = 0.146 · (WGT/70)^−0.25 /min, 동맥      (θ2)
기저 BIS = 93.0                                        (θ3)
γ = 1.89 (Ce < Ce50), 1.47 (Ce > Ce50)                 (θ9, θ4)
지연 = 15 + exp(0.0517 · AGE) 초                        (θ6)
BIS = 93.0 · Ce50^γ / (Ce50^γ + Ce^γ)
```

**확인 수준: 2차.** 원문 PDF를 열지 못해 stanpumpR 요약(`PMID_29661412.md`)과 공개 구현들로 확인했습니다.

**γ에 대한 논문의 불일치 (해결 못 함).** 요약에 따르면 Table 3은 θ4(1.47)를 「Ce > Ce50」, θ9(1.89)를 「Ce < Ce50」로 표기하는데, p. 948의 식은 반대로 적혀 있습니다. 공개 구현도 갈립니다.

| 읽는 방식 | 따르는 구현 |
|---|---|
| Table 3 표기 (Ce50 아래 1.89, 위 1.47) **← 이 프로그램** | ysuzuki1978/propofol-tci-simulator, ManuMerlo/AReS, izabirs/PK-PD-blueprints, u9401066(lean), seazuma/pkpd |
| p. 948 식 (아래 1.47, 위 1.89) | jarretrt/tci (R 패키지), wahlquisty/tci-variability |

두 방식의 차이는 Ce50에서 0이고, 그 밖에서 최대 약 5 BIS입니다(35세 기준).

| Ce (µg/mL) | 1.0 | 1.5 | 2.0 | 3.08 | 4.0 | 5.0 | 6.0 |
|---|---|---|---|---|---|---|---|
| Table 3 표기 | 83.1 | 74.0 | 64.5 | 46.5 | 37.7 | 30.6 | 25.4 |
| p. 948 식 | 78.1 | 69.0 | 60.8 | 46.5 | 35.2 | 26.6 | 20.5 |

BIS 50이 되는 Ce는 2.84와 2.78로 거의 같습니다. 보충자료의 NONMEM 코드를 보면 어느 쪽인지 확정할 수 있습니다. 확정되면 `tci/tci_pd.py`의 `_propofol_eleveld2018` 두 숫자만 바꾸면 됩니다.

**펌프의 Ce와 BIS 효과처는 다릅니다.** 펌프의 `propofol:eleveld`는 stanpumpR 방식대로 tPeak 1.6분에서 ke0를 구합니다(50세·70 kg에서 0.687 /min). 논문의 BIS 효과처 ke0는 0.146 /min(t½ 4.7분)이라, 효과처 TCI로 Ce가 목표에 닿은 뒤에도 예측 BIS는 10분 넘게 천천히 내려갑니다. 화면에는 이 값을 「BIS 효과처」로 따로 표시합니다. 예측 BIS는 논문의 PD 식을 그대로 따른 것이고, 펌프 속도 계산에는 쓰지 않습니다.

## 6. PD 모델을 묶는 규칙

- PD 모델은 그것을 추정한 PK 모델과만 씁니다: `propofol:eleveld2018-bis` ↔ `propofol:eleveld`, `remimazolam:eleveld2025-bis` ↔ `remimazolam:eleveld-paper`(와 같은 논문의 FFM 이식본 `remimazolam:eleveld`). Schnider, Marsh, Schüttler, Zhou에는 예측 BIS가 없습니다.
- F2에서 PK 파라미터를 직접 고친 설정에는 PD 모델을 거부합니다. tPeak로 ke0만 조정한 경우는 허용합니다(PD는 자기 효과처를 따로 가짐).
- 약물 사이의 상승 작용(propofol–remifentanil 등)은 계산하지 않습니다. 예측 BIS는 한 약물 단독 모델의 값입니다.
- 예측 BIS는 화면·CSV(`bis_pred`)·기록지에만 나오고, 펌프에 보내는 속도는 이 값을 보지 않습니다.

## 7. TIVA PK Simulator v3.4에서 가져오지 않은 값

같은 저자의 [Anesthesia-PKPD-Common-drug](https://github.com/slrmwm/Anesthesia-PKPD-Common-drug) 저장소에서 화면 구성과 Rate Solver의 문제 설정은 가져왔지만, 계산 엔진과 다음 값은 옮기지 않았습니다.

| v3.4의 값 | 옮기지 않은 이유 |
|---|---|
| Propofol BIS 「Eleveld 2018」: Ce50 2.01, 기준 나이 53세 | Eleveld 2018 Table 3의 값(3.08, 기준 35세)이 아님 |
| Remimazolam BIS: Emax 56.7 | Eleveld 2025에 없는 값(논문은 기저 93.7에서 0까지 내려가는 식, 대사체 경쟁 포함) |
| 「Created with Perplexity」 인라인 편집·화면 캡처 스크립트 | 외부 요청을 만드는 코드라 넣지 않음 |
| Chart.js CDN | 이 프로그램은 외부 요청 없이 동작해야 함(자체 canvas 그리기) |
| Rocuronium (Kleijn/Wierda) | 이번 범위 밖 |

## 8. 시험

`tci/test_pkpd.py` (하드웨어·네트워크 불필요, 마지막 줄 `ALL OK`):

1. 논문식 PK: p. 211 계수, Table 1 세 자리 값, 성별·나이·체중·opioid 계수, tPeak, FFM 이식본이 그대로인지.
2. Zhou 2020: 표 값(독립적으로 다시 적은 값과 대조), 여성 +11 %, BMI 계수, 지수.
3. PD: propofol(Ce50, ke0, 지연, γ 양쪽, Ce50에서 46.5), remimazolam(식, 대사체 계수, 초기값 0·기울기 0·AUC = 비/CL), 닫힌 식과 Runge–Kutta 적분 비교, 묶음 규칙.
4. 시뮬레이터·Rate Solver: 곡선을 엔진의 상태 전파와 비교, 푼 속도가 목표에 닿는지, 부하 용량이 0.2 % 넘게 초과하지 않는지, 일정표가 구간 끝마다 목표로 돌아오는지, 잘못된 요청 거부.
5. 펌프와의 분리: `tci_pkpd.py`가 모델 모듈만 import하는지, `/api/simulate`·`/api/plan` 호출 전후로 펌프 설정·목표·상태가 그대로인지, 토큰 없이는 거부되는지.
6. `status.html`·`pkpd.html`에 외부 주소가 없는지.

기존 `test_tci_engine.py`(stanpumpR 픽스처 대조)와 `test_idle_alarm.py`는 그대로 통과합니다.

## 9. 아직 남은 확인

- Eleveld 2018 원문과 보충자료(NONMEM 코드): γ 방향 확정, Table 3 값 직접 대조.
- Eleveld 2025 보충자료: CNS7054의 크기 지수(CL, Q2, Kdepot)와 분자량 비 직접 대조.
- Zhou 2020 원문: Table 2–3 직접 대조, 「Asian」 계수의 정의.
