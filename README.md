# 대한민국 3D 지도

공공데이터로 동네를 3D 지도로 만들고 웹에서 탐색하는 프로젝트입니다. 요구사항은 [`요구사항정의서.md`](요구사항정의서.md), 설계 결정은 [`docs/adr`](docs/adr), 지도 제작 절차는 [`docs/production-guide`](docs/production-guide)에 있습니다.

지금은 1단계 기본 제작까지 되어 있습니다. 성남시 분당구 구미동의 지형·하천·도로·건물을 전경으로 탐색하고, 건물을 눌러 정보를 볼 수 있습니다.
성남시 44개 동의 도로는 차도·길가로 나뉘고, 도로중심선 속성으로 추정한 중앙선·차선이 그려집니다(ADR-0011, 승인 대기).

## 필요한 것

- Node.js 20 이상 (웹앱, 원자료 받기)
- Python 3.10 이상 (제작 파이프라인)

## 처음 실행

```
npm install
python -m pip install -r pipeline/requirements.lock
python -m pip install -e "./pipeline[dev]"
```

파이프라인 라이브러리 버전은 `pipeline/requirements.lock`으로 고정합니다. 버전이 다르면 같은 입력이라도 산출물 바이트가 달라지므로, 실행 환경(파이썬·라이브러리 버전)이 릴리스 ID와 제작 결과 보고에 함께 기록됩니다(AG-05).

### 1. 원자료 받기

[`docs/data-acquisition.md`](docs/data-acquisition.md)를 따라 브이월드 인증키를 `.env.local`에 넣고 실행합니다.

```
node tools/fetch-vworld.mjs --city regions/_cities/seongnam.json   # 성남시 전체 (동 하나: regions/<동>)
node tools/fetch-vworld.mjs --national                              # 전국 법정동 전체 (이어 받기 가능)
```

지형은 전국 연속수치지형도 등고선을 한 번 받아 `data/raw/seongnam-bundang-gumi/_national/ngii-contour/`에 둡니다(같은 문서 2절).
정밀도로지도가 있는 도로는 동마다 받은 주행경로링크의 높이값에 지형을 맞춥니다(ADR-0017, 따로 받을 것 없음).
가로등·보안등은 재난안전데이터 공유플랫폼에서 전국을 한 번 받습니다(같은 문서 6절, 하루 한도가 있어 며칠에 걸쳐 이어 받기).

```
node tools/fetch-safetydata.mjs --region gumi                       # 가로등·보안등 동별 (--all-regions 는 모든 동)
```

### 2. 지도 만들기

```
python -m mytown_pipeline build --all                                    # 원자료가 있는 모든 동 + 릴리스
python -m mytown_pipeline build --region regions/seongnam-bundang-gumi   # 동 하나 + 릴리스
python -m mytown_pipeline verify
```

산출물은 `data/build/tiles/`에 생깁니다. 동마다 `regions/<동>/<빌드>/`가 생기고, 릴리스(`releases/<릴리스>/`)가
그 빌드들을 묶습니다(ADR-0006). 입력이 바뀌지 않은 동은 다시 만들지 않습니다. 오래 걸리면
`--time-budget 600`처럼 시간을 정해 나눠 실행해도 이어서 합니다. 제작 결과 보고는 `registers/reports/`에 남습니다.

여러 동은 동시에 만듭니다(기본: 코어 수 − 2, 최대 6). 동마다 산출물이 따로라서 차례로 만들 때와 바이트까지 같습니다.
작업 프로세스 하나가 동 하나에 메모리를 많이 쓰므로(기록의 '최대 메모리'), 메모리가 모자라면 `--jobs 2`처럼 줄이고
`--jobs 1`이면 한 프로세스에서 차례로 만듭니다. 코드를 고치는 중에는 전체 대신 `--region`으로 대표 동 몇 개만 만들어 보는
것이 빠릅니다(코드가 바뀌면 모든 동의 빌드 ID가 바뀌어 전부 다시 만든다 — DR-05).

### 3. 웹앱 실행

```
npm run dev
```

브라우저에서 http://localhost:5173 을 엽니다. 개발 서버는 `/tiles/` 요청을 `data/build/tiles/`로 연결합니다.

| 조작 | 마우스·키보드 | 터치 |
| --- | --- | --- |
| 이동 | 왼쪽 끌기, 방향키 | 두 손가락 끌기 |
| 회전·기울기 | 오른쪽 끌기 | 한 손가락 끌기 |
| 확대 | 휠 | 두 손가락 벌리기 |
| 건물·시설 정보 | 건물·정류소·버스 누르기 | 건물·정류소·버스 누르기 |

아래 막대의 **실제 햇빛·날씨** 스위치를 켜면 지금 시각의 해 위치·그림자·날씨(Open-Meteo 구름·안개)·가로등 점등을 반영하고,
끄면 해를 남쪽 위 고정 위치에 두고 그림자·날씨·가로등 없이 밝게 보여 줍니다(날씨도 불러오지 않음). 선택은 브라우저에 저장됩니다.
켠 상태에서 `?time=2026-12-06T22:00`처럼 시각을 정해 볼 수 있습니다.

정류소 표지를 누르고 **노선 불러오기**를 누르면 그 정류소를 지나는 노선이 나옵니다. 노선을 켜면 그 노선의 버스가 실시간 위치를
따라 움직입니다(ADR-0021, 약 45초 늦게). 개발 서버에 붙은 중계 서버가 `.env.local`의 공공데이터포털 인증키로
국토교통부 TAGO 버스위치정보를 부릅니다. 활용신청과 확인 방법은 [`docs/data-acquisition.md`](docs/data-acquisition.md) 8절에 있습니다.
인증키 없이 화면만 보려면 `.env.local`에 `LIVE_BUS_MOCK=1`을 적습니다(시험용 가짜 버스).

## 검사

```
npm run check                       # lint, 타입, 시험, 라이선스
cd pipeline && python -m pytest -q  # 파이프라인 시험 (재현성 포함)
```

## 저장소 구성

| 경로 | 내용 |
| --- | --- |
| `apps/web` | React 웹앱 |
| `apps/relay` | 실시간 버스 중계 서버 (인증키는 여기에만) |
| `packages/engine` | 3D 엔진 (three.js, 3DTilesRendererJS) |
| `packages/schema` | 웹앱·파이프라인 공통 데이터 형식 |
| `pipeline` | Python 제작 파이프라인 |
| `regions` | 지역 설정 |
| `registers` | 자료 대장, 라이선스 대장, 조사 기록, 제작 결과 보고, 제작 상태 |
| `tools` | 원자료 받기, 라이선스 검사 |

## 출처

- 브이월드(국토교통부) 2D 데이터 — 공공누리 제1유형으로 등록, 레이어별 확인 중
- 국토지리정보원 수치표고모델 — 이용 조건 확인 중
- 경기도 경기버스정보 (정류소 조회) — 버스 정류소 위치·이름·경유 노선. 이용허락범위 '제한 없음' 표기, 가공·배포 범위 확인 중
- 국토교통부 TAGO 버스위치정보 — 실시간 버스 위치(화면 표시만, 저장하지 않음). 이용 조건 확인 중
