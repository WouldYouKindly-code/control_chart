# CSV Lab — 기능성분 공정·로트 관리도 (Pyodide + pandas + Plotly)

서버 없이 **브라우저에서 Python으로** 원료(CoA·수입검사) → 반제품 → 완제품의 기능성분 함량 관리도를 그립니다.
관리도 계산과 그래프 모양은 `qc_monitor`(Flask 버전)의 `qc` 패키지를 그대로 가져와 브라우저용으로 옮긴 것입니다.

```text
CSV 선택 (여러 개 가능)
  → 브라우저의 Web Worker → Pyodide에서 Python 실행
  → qc.load  : 데이터 명세서 형식 점검, 단위 mg/g(기능성분) 행만 남김
  → qc.spc   : 로트 = 부분군, X̄-R / X-Rs 관리한계, 판정 규칙, 공정능력
  → qc.charts: 관리도(이상점 로트·값 라벨, 규격선, 기준 구간)를 Plotly 그래프로 생성
  → 제품 · 관리도 종류(원료 CoA별 / 원료 수입검사별 / 반제품 검사별 / 완제품 검사별)
    · 관리한계 계산(X̿ ± A₂R̄ / 이동범위) 선택해서 보기
```

CSV는 서버로 보내거나 저장하지 않으며, 새로고침하면 사라집니다.

## 실행

```sh
python -m http.server 8000 --directory web
```

브라우저에서 `http://localhost:8000`을 엽니다. 파일 더블클릭(`file://`)으로는 실행되지 않습니다.
첫 접속에는 Pyodide·pandas·Plotly 다운로드(인터넷 연결)가 필요합니다.

예시 데이터: `web/sample/vitaminC_1000mg_data.csv`, `web/sample/MSM_tablet_data.csv`
처음 열면 비타민C 반제품 관리도가 예시로 바로 보입니다(`app.js`의 `EXAMPLE`). 다른 CSV를 올리면 그 파일로 바뀝니다.
(qc_monitor의 data 폴더 파일에서 기능성분 행을 단계별 n이 같도록 줄인 것: 원료_CoA 1 · 원료_수입검사 2 · 반제품 3 · 완제품 3, sample_no가 큰 측정값부터 삭제)

## 입력 CSV

열은 데이터 명세서와 같습니다.

`date, product, lot, parent_lot, stage, item, sample_no, value, unit, LSL, USL, spec_basis`

- **단위(unit)가 `mg/g`인 행만 기능성분으로 보고 분석합니다.** 수분·경도·중금속·미생물 등은 건너뜁니다.
- 단계(stage)는 `원료_CoA`, `원료_수입검사`, `반제품`, `완제품`.
- 인코딩은 UTF-8(BOM) 또는 CP949. 여러 파일을 한 번에 올릴 수 있습니다(합계 5 MB).
- 형식 오류가 있는 행은 빼고, **입력 데이터 점검** 표에 파일·행 번호와 함께 보여 줍니다.

## 관리도

- 로트 하나 = 부분군 하나. 로트당 측정 횟수 중앙값이 2 이상이면 X̄-R, 1이면 X-Rs.
- X̄-R의 **관리한계 계산 방식은 화면에서 고릅니다** (`spc.analyze(df, method)`):

  | 선택지 | X̄ 관리한계 | Cpk의 σ | 특징 |
  | --- | --- | --- | --- |
  | X̿ ± A₂R̄ (`a2r`, 기본) | X̿ ± A₂R̄ | 군내 σ̂ = R̄/d₂ | 품질경영기사 방식. 로트 안 산포만으로 한계를 정해, 로트 간 차이가 크면 이탈이 많이 나옴 |
  | 이동범위 (`mr`) | X̿ ± 3σ_X̄, σ_X̄ = MR̄/1.128 (로트 평균의 이동범위) | 로트 간 + 로트 내 | qc_monitor 원본 방식. 로트 간 변동을 정상 산포로 인정해 진짜 튀는 로트만 잡음 |

- R 관리도는 두 방식 모두 UCL D₄R̄ · LCL D₃R̄.
- **n 반영**: 로트마다 n이 다르면 σ̂ = 평균(Rᵢ/d₂(nᵢ))로 추정해 로트별 n으로 한계를 계산합니다(계단형). A₂R̄ 방식은 A₂(nᵢ)·R̄ᵢ, 이동범위 방식은 σᵢ = √(σ_b² + σ_w²/nᵢ). n이 모두 같으면 일직선이며 각 방식의 기본 공식과 같습니다.
- X-Rs(원료 CoA): X̄ ± 2.66·R̄s, Rs UCL 3.267·R̄s (두 방식 같음).
- 처음 20개 로트로 한계를 계산해 고정하고, 그 구간에서 한계를 벗어난 로트는 빼고 다시 계산합니다.
- 함량은 음수가 없으므로 LCL이 음수면 0.
- 판정: 관리한계 밖(위험), 연속 9점 한쪽·연속 6점 상승·하강·3점 중 2점 ±2σ 밖(주의), R 관리도 이탈·Cpk 1.33 미만(관찰), 규격 이탈(위험).
- 그래프: 빨간 점 = X̄ 이상 또는 규격 이탈, 주황 점 = R 관리도 이탈. 점에 마우스를 올리면 로트·날짜·n·값과 걸린 판정 규칙이 나옵니다. 규격선이 관리한계보다 훨씬 바깥이면 그래프에 그리지 않고 요약에 표시합니다.
- 그래프 조작: 드래그로 구간 확대, 더블클릭으로 원래 크기, **크게 보기**로 전체 화면(Esc로 닫기).

설정값(기능성분 단위, 기준 로트 수, 목표 Cpk, 판정 규칙 켜고 끄기)은 `web/python/qc/config.py`에서 바꿉니다.

## 코드 구조

```text
project/
├── web/
│   ├── index.html             화면 구조
│   ├── style.css              스타일
│   ├── sample/                예시 CSV (첫 화면에 자동 표시)
│   ├── js/
│   │   ├── app.js             화면 상태·이벤트·분석 요청·크게 보기
│   │   ├── views.js           입력 점검·알람 표·관리도 카드 표시
│   │   ├── analysis-client.js Worker 통신
│   │   └── analysis-worker.js Pyodide 준비, qc 패키지 적재
│   └── python/
│       ├── analysis.py        JavaScript 요청 처리 (load, chart)
│       └── qc/                qc_monitor에서 가져온 분석 패키지
│           ├── config.py      설정값 (qc_monitor와 동일)
│           ├── spc.py         관리도·판정 규칙·공정능력 (A₂R̄ / 이동범위 두 방식, n 반영)
│           ├── load.py        CSV 점검 (폴더 대신 업로드 문자열을 읽도록 수정)
│           └── charts.py      관리도 그리기 (matplotlib PNG → Plotly, 이상점 라벨 박스 대신 마우스 표시)
└── README.md
```

qc_monitor의 보고서 화면, 알람 CSV 내려받기, 원료 CoA·수입검사 비교, 로트 계보(예상 원인)는 아직 옮기지 않았습니다.

## GitHub Pages 배포

배포 주소: https://wouldyoukindly-code.github.io/control_chart/

`.github/workflows/pages.yml`이 `web/` 폴더를 그대로 배포합니다(빌드 없음). `main`에 `web/` 변경을 push하면 자동으로 다시 배포되고, Actions 탭의 **Deploy Pages → Run workflow**로 수동 실행도 됩니다. 저장소 Settings → Pages의 Source는 **GitHub Actions**입니다.
