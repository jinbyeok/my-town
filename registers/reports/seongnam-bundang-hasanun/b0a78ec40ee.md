# 제작 결과 보고 — seongnam-bundang-hasanun (41135118)

- 빌드: `b0a78ec40ee` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-06 · 입력 해시: `0a78ec40eef37de4…`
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
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `f7c23395f6c2…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `52269638a1bd…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `79e48cbac376…`
- `vworld/LT_C_SPBD.geojson` sha256 `3abd545564bb…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `92f9c0c4bfa2…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `14d4514d0826…`
- `vworld/LT_L_A2LINK.geojson` sha256 `9be3bb6ef22a…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `169c72b22a3c…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `bfd77cdd2038…`
- `vworld/LT_L_SPRD.geojson` sha256 `55a10e0c2cb9…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `ecb66b5d1164…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `91171a650570…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `28334729db94…`
- `vworld/boundary.geojson` sha256 `93cbc4b7e529…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 34동 (원자료에서 읽은 수 399, 식별자 없음 0)
- 높이 근거: 건축물대장 22 · 대장 면적 대조 1 · 브이월드 높이 0 · 층수 기반 추정 7 · 1층 가정 4
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 512, "polygons": 0, "width_source": 512, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 13, "sidewalkPolygons": 0, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 7870, "divided": 29, "junctionGaps": 54, "marked": 153, "oneway": 48, "overWaterRemovedM": 31, "segments": 515, "skip:odd-lanes": 18, "skip:one-lane": 280, "skip:unpaved": 64}, "lineLengthM": {"white_dash": 3882.5, "yellow": 6729.8}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 92}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"bumps": 5, "bumps:direction:road": 3, "bumps:direction:shape": 2, "lines:kind:501": 48, "lines:kind:502": 4, "lines:kind:503": 102, "lines:kind:505": 121, "lines:kind:506": 60, "lines:kind:515": 2, "lines:kind:525": 20, "lines:kind:530": 14, "lines:kind:531": 39, "lines:overWaterRemovedM": 24, "marks:notDrawn:5371": 59, "marks:notDrawn:5372": 22, "marks:notDrawn:5373": 25, "marks:notDrawn:5374": 3, "marks:notDrawn:5381": 2, "marks:notDrawn:5382": 1, "marks:notDrawn:5392": 2, "marks:notDrawn:5431": 13, "marks:notDrawn:5432": 1}, "lineLengthM": {"stop": 105.0, "white": 23036.4, "yellow": 5477.7}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 4165, "speed-bumps": 0}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015)", "counts": {"carriageway:tunnel:removed": 2, "carriageway:underpass:removed": 2, "centerlines:clipped": 4, "centerlines:removed": 3, "centerlines:tunnelRemovedM": 2317, "links:tunnel": 6, "links:underpass": 4, "speedBumps:removed": 1, "surfaceLines:removed": 18, "surfaceMarks:removed": 12}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 1, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 19, "forest:갈색약건산림토양": 55, "forest:갈색적윤산림토양": 1, "forest:경작지": 3, "forest:기타": 12, "forest:제지": 31, "forest:주거지": 1, "parking": 0, "parks:grass_artificial": 5, "parks:grass_natural": 28, "parks:paved": 1, "parks:미집행": 5, "parks:칠하지 않음": 29}, "available": true, "areaInRegionM2": {"forest_mixed": 1209707, "grass_natural": 179}}
- 근경 타일 17개 (512 m), 중간 단계 11개, 지형 칸 27149개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 노면표시(정밀도로지도): 위치는 출처 도형, 선 폭 0.15 m·정지선 0.45 m·점선 3 m/5 m·횡단보도 줄무늬 0.5 m/0.5 m는 규격 일반값으로 가정. 화살표·노면 문자는 원자료가 바깥 사각형뿐이라 그리지 않음
- 추정: 신호등: 위치·지주는 정밀도로지도, 높이는 신호등과 지주 높이값의 차(없으면 성남시 중앙값 가정), 바라보는 쪽은 제어하는 주행경로링크의 반대 방향(보행 신호등은 가까운 횡단보도 쪽), 지주·가로대·등기구 모양과 치수는 규격 일반 형태로 가정. 유형 코드의 뜻은 코드표 확인 전 — 유형 11을 보행 신호등, 나머지를 차량 신호등으로 봄. 지주 ID가 없는 신호등은 구조물 자료가 없어 등기구만 그림
- 추정: 지하 도로: 정밀도로지도 도로 유형 2·4를 터널·지하차도로 보고(코드표 확인 전, 높이값을 지형과 비교해 정함) 그 안의 차선·노면표시·신호등·차도구간 면은 그리지 않음. 도로중심선은 터널 범위 안에서 터널과 나란한 부분만 지움 — 지하차도 위의 중심선은 지상 도로와 구분할 수 없어 그대로 둠
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 7동, 1층 가정 4동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 1동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
