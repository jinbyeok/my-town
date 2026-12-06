# 제작 결과 보고 — seongnam-bundang-jeongja (41135103)

- 빌드: `bf7ae7a2b40` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `f7ae7a2b403633f5…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-baekhyeon/title.json` sha256 `3e675eb22366…`
- `building-register/seongnam-bundang-bundang/title.json` sha256 `222d8f08f00d…`
- `building-register/seongnam-bundang-geumgok/title.json` sha256 `54b3b108988a…`
- `building-register/seongnam-bundang-gumi/title.json` sha256 `28bcf1c50132…`
- `building-register/seongnam-bundang-gungnae/title.json` sha256 `b8c5ca428699…`
- `building-register/seongnam-bundang-jeongja/title.json` sha256 `06cf2e89a45a…`
- `building-register/seongnam-bundang-seohyeon/title.json` sha256 `2e24f172b5f0…`
- `building-register/seongnam-bundang-sunae/title.json` sha256 `2bf41babf0a5…`
- `ngii-contour/blocks` sha256 `4eab870a7c72…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `cdc6aa6143aa…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `7408caca67da…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `08c0fcdf994a…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `fe433a6cc874…`
- `vworld/LT_C_SPBD.geojson` sha256 `9ec470781b24…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `ee476708c141…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `787f52a6aac2…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `e3670936151f…`
- `vworld/LT_L_SPRD.geojson` sha256 `6a8edb3de9e2…`
- `vworld/boundary.geojson` sha256 `7065f58bd1ee…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 1597동 (원자료에서 읽은 수 3421, 식별자 없음 0)
- 높이 근거: 건축물대장 1296 · 대장 면적 대조 55 · 브이월드 높이 0 · 층수 기반 추정 101 · 1층 가정 145
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 3377, "polygons": 0, "width_source": 3377, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 18, "sidewalkPolygons": 69, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"divided": 238, "junctionGaps": 901, "marked": 2006, "oneway": 230, "overWaterRemovedM": 1959, "segments": 3377, "skip:odd-lanes": 213, "skip:one-lane": 1112, "skip:unpaved": 46}, "lineLengthM": {"white_dash": 87988.4, "yellow": 75909.6}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 26101}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 18, "forest:갈색약건산림토양": 57, "forest:경작지": 7, "forest:제지": 9, "forest:주거지": 1, "parking": 0, "parks:grass_artificial": 37, "parks:grass_natural": 1, "parks:paved": 5, "parks:미집행": 10, "parks:칠하지 않음": 23}, "available": true, "areaInRegionM2": {"field": 3864, "forest_mixed": 1321423, "grass_artificial": 107011}}
- 근경 타일 34개 (512 m), 중간 단계 17개, 지형 칸 76705개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 101동, 1층 가정 145동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 55동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
