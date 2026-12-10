# 공통 지침

반드시 답변은 한글로 한다.

# 에이전트 작업 지침

이 저장소는 대한민국 3D 지도(반응형 웹앱 + 지도 제작 파이프라인)다. 근거 문서:

- `요구사항정의서.md` — 요구사항 ID(FR, DR, PR, DT, AG, ST, MB, SE, LC, QA)의 원본
- `docs/adr/` — 설계 결정. 바꾸려면 새 ADR을 쓰고 사람 승인을 받는다
- `docs/production-guide/` — 지도 제작 지침(버전 문서, AG-02)

## 구조

| 경로 | 내용 |
| --- | --- |
| `apps/web` | React 웹앱. UI만 둔다 |
| `packages/engine` | 3D 엔진(three.js, 3DTilesRendererJS). React에 의존하지 않는다 |
| `packages/schema` | 웹앱·파이프라인이 공유하는 데이터 형식 |
| `pipeline/` | Python 제작 파이프라인 (`python -m mytown_pipeline`) |
| `regions/<id>/region.json` | 지역 설정. 지역마다 다른 내용은 지침이 아니라 여기에 |
| `registers/` | 자료 대장, 라이선스 대장, 조사 기록, 제작 결과 보고, 제작 상태 |
| `tools/` | 원자료 받기(사용자 PC에서 실행), 라이선스 검사 |
| `data/raw`, `data/build` | 원자료와 산출물. Git에 올리지 않는다(원자료는 `manifest.json`과 건축물대장 `title.json`만, ADR-0026). 동별 원자료는 `data/raw/<시도>/<시군구>/<구>/<동>/`, 여러 동이 함께 쓰는 자료는 `data/raw/_shared/` (ADR-0025) |

## 변경 전후에 반드시 실행

```
npm run check                      # lint, typecheck, test, 라이선스 검사
cd pipeline && python -m pytest -q # 파이프라인 시험 (재현성 포함)
```

## 지켜야 할 것

- **의존성**: 새 라이브러리는 꼭 필요할 때만 추가한다(UR-05). 런타임 의존성은 MIT·BSD·Apache-2.0·ISC 등 허용 목록만(LC-02). 추가하면 `tools/check-licenses.mjs`의 `REASONS`에 채택 사유를 적는다.
- **근거 없는 생성 금지**: 출처 자료나 대조 근거가 없는 지물·간판·시설을 만들지 않는다. 계산·판단한 값은 `basis: "estimated"`로 표시한다(CN-05, AG-06).
- **재현성**: 파이프라인 산출물은 같은 입력이면 바이트 단위로 같아야 한다(AG-05). 시각·난수·딕셔너리 순서에 의존하지 말 것.
- **영상**: 저장이 허용되지 않은 거리뷰·항공뷰 이미지를 저장소나 산출물에 두지 않는다(PR-08).
- **형식 변경**: `packages/schema`를 바꾸면 `SCHEMA_VERSION`과 파이프라인을 함께 바꾸고 ADR에 남긴다.
- **등고선 잠금 (운영자 지시, ADR-0018)**: 아래 참고.

## 등고선(지형 표고)은 잠겨 있다 — 운영자 지시 (ADR-0018)

지금 만든 등고선 지형(릴리스 `rc42696c8c7`이 쓴 표고 블록 77개, `registers/contour-lock.json`)은 **다른 지도 작업 중에 절대 바꾸지 않는다.**

- 운영자가 먼저 요청하지 않는 한, 도로·건물·시설·웹앱 등 어떤 작업을 하더라도 등고선이 바뀌면 안 된다.
- 작업 중 등고선을 고쳐야 한다고 판단되면 **고치기 전에 반드시 운영자에게 묻고**, 승인받은 뒤에만 고친다. 묻지 않고 우회하지 않는다.
- 등고선 변경으로 보는 것: `contours.py`·`contourlock.py`·`roadheights.py`·`terrain.py`의 지형 높이·보간·고정점 로직, `GridParams`,
  지형 메시 간격(`terrain_step_m`·`root_terrain_step_m`·`far_terrain_step_m`·`mid_terrain_steps_m`, `region.json` 덮어쓰기 포함),
  표고 선택(`choose_dem`), 잠금 기록·보관본(`data/contour-lock/`)·등고선 캐시·원자료, `--contours none`,
  `--contour-lock none`, `python -m mytown_pipeline contour-lock`.
- 파이프라인은 잠근 블록을 보관본 그대로 쓴다. 제작 로그·보고서에 `dem.contourLock.inputsChanged`가 생기면
  (정밀도로지도가 늘었거나 보간 입력이 바뀜) 지형은 그대로지만 운영자에게 알리고 바꿀지 묻는다.
- `.claude/hooks/protect-contours.mjs` 훅이 위 파일·명령을 건드리면 확인을 요청한다. 훅을 끄거나 피하지 않는다.

## 사람이 맡는 일

설계 결정 승인, 등고선(지형) 변경 승인, 실기기 측정, 현장 촬영, 동별 공개 승인, 법무 검토, 국내 공공데이터 내려받기(에이전트 환경에서 접속 불가).
