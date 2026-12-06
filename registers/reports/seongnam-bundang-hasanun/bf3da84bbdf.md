# 제작 결과 보고 — seongnam-bundang-hasanun (41135118)

- 빌드: `bf3da84bbdf` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `f3da84bbdf2ce64b…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-baekhyeon/title.json` sha256 `3e675eb22366…`
- `building-register/seongnam-bundang-daejang/title.json` sha256 `5d37adb3f973…`
- `building-register/seongnam-bundang-hasanun/title.json` sha256 `254a3198642e…`
- `building-register/seongnam-bundang-pangyo/title.json` sha256 `8f6b40c7faa4…`
- `building-register/seongnam-bundang-unjung/title.json` sha256 `8d7de6655472…`
- `ngii-contour/blocks` sha256 `920643391cee…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `6f31021e739a…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `522453ef3aa8…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `79e48cbac376…`
- `vworld/LT_C_SPBD.geojson` sha256 `3abd545564bb…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `92f9c0c4bfa2…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `14d4514d0826…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `bfd77cdd2038…`
- `vworld/LT_L_SPRD.geojson` sha256 `55a10e0c2cb9…`
- `vworld/boundary.geojson` sha256 `93cbc4b7e529…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 34동 (원자료에서 읽은 수 399, 식별자 없음 0)
- 높이 근거: 건축물대장 22 · 대장 면적 대조 1 · 브이월드 높이 0 · 층수 기반 추정 7 · 1층 가정 4
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 515, "polygons": 0, "width_source": 515, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 13, "sidewalkPolygons": 0, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"divided": 29, "junctionGaps": 54, "marked": 150, "oneway": 45, "overWaterRemovedM": 31, "segments": 515, "skip:odd-lanes": 18, "skip:one-lane": 282, "skip:unpaved": 65}, "lineLengthM": {"white_dash": 11735.0, "yellow": 8411.8}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 1433}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 1, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 19, "forest:갈색약건산림토양": 55, "forest:갈색적윤산림토양": 1, "forest:경작지": 3, "forest:기타": 12, "forest:제지": 31, "forest:주거지": 1, "parking": 0, "parks:grass_artificial": 5, "parks:grass_natural": 28, "parks:paved": 1, "parks:미집행": 5, "parks:칠하지 않음": 29}, "available": true, "areaInRegionM2": {"forest_mixed": 1209707, "grass_natural": 179}}
- 근경 타일 17개 (512 m), 지형 칸 27149개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 7동, 1층 가정 4동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 1동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
