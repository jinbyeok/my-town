# 제작 결과 보고 — seongnam-bundang-yatap (41135107)

- 빌드: `bbd15f062ea` · 파이프라인 0.1.0 · 제작 지침 v0.8
- 원자료 기준일: 2026-12-06 · 입력 해시: `bd15f062ea28e32f…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-baekhyeon/title.json` sha256 `3e675eb22366…`
- `building-register/seongnam-bundang-imae/title.json` sha256 `7f529c83e818…`
- `building-register/seongnam-bundang-sampyeong/title.json` sha256 `699bb39e04b1…`
- `building-register/seongnam-bundang-yatap/title.json` sha256 `1d17ad7e4d6d…`
- `building-register/seongnam-jungwon-dochon/title.json` sha256 `5ea0a6cba386…`
- `building-register/seongnam-jungwon-galhyeon/title.json` sha256 `e8af24520e25…`
- `building-register/seongnam-jungwon-yeosu/title.json` sha256 `442a045ec1a3…`
- `building-register/seongnam-sujeong-sasong/title.json` sha256 `c2d90390ba80…`
- `corrections/building-forms.json` sha256 `00ff406d288c…`
- `corrections/site-features.json` sha256 `f466aee502bf…`
- `gbis/stations/coverage` sha256 `cells:38:202…`
- `gbis/stations/records` sha256 `a1ee0ae4763b…`
- `ngii-contour/blocks` sha256 `f5b75255bb0b…`
- `safetydata/streetlights/coverage` sha256 `emd:41135107…`
- `safetydata/streetlights/records` sha256 `01e6d2a75051…`
- `safetydata/streetlights/settings` sha256 `d9f5f3e4d6f8…`
- `vworld-dem/tiles` sha256 `1174ae747009…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `b5242e5ff1a3…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `71fb7c4d71ef…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `0e494ebe4b6b…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `93a2f4e1e383…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `197785eed2c3…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `fbe0cb1049f4…`
- `vworld/LT_C_SPBD.geojson` sha256 `c42b5cd3cf5c…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `35c895187488…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `17bec0d75082…`
- `vworld/LT_L_A2LINK.geojson` sha256 `117f3314c72e…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `08cb762f4393…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `f990382ab45a…`
- `vworld/LT_L_SPRD.geojson` sha256 `6b02086b33bc…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `0224edafc775…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `0d5be6d8ef06…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `2a8127bca91a…`
- `vworld/boundary.geojson` sha256 `d7d881b00f7c…`
- 표고: vworld-dem15-v1: 브이월드 DEM 15레벨 타일 (약 1.5 × 1.9 m) 쌍선형. 타일이 없는 곳은 등고선 지형에 둘레 높이 차를 120 m 안에서 줄여 이음 — 등고선 지형: contour-laplace-v2: 1/5,000 등고선 조화 보간 + 정밀도로지도 일반도로 높이 고정 (도로 24 m 안 등고선 제외), 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0
- 등고선 잠금 (ADR-0018): 잠근 블록 8개 그대로 사용 · 입력이 바뀐 잠근 블록 0개 · 잠금에 없는 블록 0개

## 산출 요약

- 건물 1520동 (원자료에서 읽은 수 2614, 식별자 없음 0)
- 높이 근거: 건축물대장 1206 · 대장 면적 대조 88 · 브이월드 높이 0 · 층수 기반 추정 64 · 1층 가정 162
- 창 배열 (추정, ADR-0019): {"none": 1520, "apartment": 0, "house": 0, "shop": 0, "office": 0, "generic": 0}
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 2671, "polygons": 0, "width_source": 2671, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 28, "sidewalkPolygons": 31, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 18922, "divided": 78, "junctionGaps": 525, "marked": 1176, "oneway": 91, "overWaterRemovedM": 1533, "segments": 2674, "skip:odd-lanes": 192, "skip:one-lane": 1099, "skip:unpaved": 207}, "lineLengthM": {"white_dash": 24886.4, "yellow": 52782.2}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 29919}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"bumps": 3, "bumps:direction:road": 2, "bumps:direction:shape": 1, "crosswalks": 63, "crosswalks:direction:road": 1, "crosswalks:direction:shape": 62, "lines:kind:501": 184, "lines:kind:502": 46, "lines:kind:503": 481, "lines:kind:504": 29, "lines:kind:505": 207, "lines:kind:506": 183, "lines:kind:515": 152, "lines:kind:525": 63, "lines:kind:530": 43, "lines:kind:531": 19, "lines:overWaterRemovedM": 1421, "marks:notDrawn:5371": 129, "marks:notDrawn:5372": 12, "marks:notDrawn:5373": 54, "marks:notDrawn:5381": 10, "marks:notDrawn:5382": 6, "marks:notDrawn:5391": 2, "marks:notDrawn:5392": 26, "marks:notDrawn:5431": 12}, "lineLengthM": {"blue": 473.8, "crosswalkStripes": 4513.1, "stop": 499.4, "white": 53564.8, "yellow": 13623.4}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 21154, "speed-bumps": 724, "site-markings": 0}}, "roadbed": {"available": true, "algorithm": "roadbed-v2", "basis": "estimated", "counts": {"bridgedDips": 20, "bridgedM": 444.0, "dipsOverWater": 19, "otherLevelM2": 998.6, "roads": 1828, "separatedPairs": 34, "unevenM": 74.0}, "assumed": {"minWidthM": 3.0, "shoulderM": 0.5, "smoothHalfWindowM": 16.0, "bridgeMaxM": 80.0, "midMinLanes": 2}, "cells": {"8": 22875, "16": 5268}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015). 터널에서 벗어난 도로중심선은 지운 터널 구간에 이어지고 그 자리 지형이 터널보다 높은 곳만 더 지움 (ADR-0022)", "counts": {"carriageway:tunnel:removed": 10, "carriageway:underpass:removed": 4, "centerlines:clipped": 11, "centerlines:removed": 12, "centerlines:tunnelRemovedM": 4694, "links:tunnel": 67, "links:underpass": 12, "surfaceLines:removed": 119, "surfaceMarks:removed": 42}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0, "offsetWideM": 50.0, "offsetDepthM": 10.0, "offsetStepM": 10.0, "offsetTouchM": 0.5, "offsetMinWidthM": 6.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 4, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 33, "forest:갈색약건산림토양": 100, "forest:경작지": 19, "forest:기타": 2, "forest:사방지토양": 1, "forest:약침식토양": 2, "forest:제지": 32, "forest:주거지": 1, "parking": 0, "parks:grass_artificial": 41, "parks:grass_natural": 28, "parks:paved": 1, "parks:미집행": 15, "parks:칠하지 않음": 50}, "available": true, "areaInRegionM2": {"field": 24793, "forest_mixed": 2542962, "paved": 0, "grass_natural": 7234, "grass_artificial": 49205}}
- 가로등·보안등: {"streetLight": 1479} · 좌표 검사 {"streetlights": {"points": 1549, "maxInsideBuildingRatio": 0.1, "maxMedianCenterlineM": 15.0, "insideBuildingRatio": 0.0129, "centerlineM": {"p10": 4.82, "median": 9.62, "p90": 16.57}, "sharedPositionRatio": 0.0, "passed": true}}
- 버스 정류소: 104곳 · 자료 ready · 좌표 검사 {"points": 106, "maxInsideBuildingRatio": 0.1, "buildingEdgeM": 3.0, "maxMedianCenterlineM": 25.0, "minPointsToJudge": 5, "insideBuildingRatio": 0.0189, "deepInsideBuildingRatio": 0.0094, "centerlineM": {"p10": 6.36, "median": 12.61, "p90": 17.67}, "passed": true}
- 근경 타일 43개 (512 m), 중간 단계 27개, 지형 칸 107278개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 노면표시(정밀도로지도): 위치는 출처 도형, 선 폭 0.15 m·정지선 0.45 m·점선 3 m/5 m·횡단보도 줄무늬 0.5 m/0.5 m는 규격 일반값으로 가정. 화살표·노면 문자는 원자료가 바깥 사각형뿐이라 그리지 않음
- 추정: 과속방지턱: 위치·외곽은 출처 도형, 높이 10 cm 원호형과 황색·백색 사선 도색은 가정
- 추정: 신호등: 위치·지주는 정밀도로지도, 높이는 신호등과 지주 높이값의 차(없으면 성남시 중앙값 가정), 바라보는 쪽은 제어하는 주행경로링크의 반대 방향(보행 신호등은 가까운 횡단보도 쪽), 지주·가로대·등기구 모양과 치수는 규격 일반 형태로 가정. 유형 코드의 뜻은 코드표 확인 전 — 유형 11을 보행 신호등, 나머지를 차량 신호등으로 봄. 지주 ID가 없는 신호등은 구조물 자료가 없어 등기구만 그림
- 추정: 가로등·보안등: 위치는 재난안전데이터 공통POI 그대로(좌표 검사 통과 자료만, 건물 안에 찍힌 점은 뺌). 여러 대장(시설관서명이 관리번호·주소 이름·빈 값)이 같은 등을 함께 실은 것으로 보이는 짝(서로 가장 가까운 10 m 안)은 하나로 보고 관리번호 대장의 위치를 씀(판단). 높이 10·6 m와 팔 1.8·0.9 m, 등기구 모양은 규격 일반값 가정, 팔은 가장 가까운 차도 면 쪽으로 추정. 밤 불빛 원판(반지름 18·10 m)은 빛이 닿는 범위를 가정해 그림
- 추정: 가로등·보안등: 하천 위(다리 위)에 찍힌 48개는 다리 상판을 아직 그리지 않아(ADR-0019 보류) 놓지 않음
- 추정: 버스 정류소: 위치·이름·정류소번호·중앙차로 여부는 경기버스정보 정류소 조회 그대로(좌표 검사 통과 자료만, 건물 안과 하천 위에 찍힌 점은 뺌). 지주형 표지(높이 3 m)·표지판·노선 안내판의 모양과 치수는 가정 — 지도에서 알아보기 쉽게 일반 치수보다 조금 크게 그리고 표지판에 버스 그림(지도 기호, 실제 도안 아님)을 넣음. 보는 쪽은 30 m 안의 가장 가까운 차도 면 쪽으로 추정. 쉘터(승차대)·의자는 시설 형태 자료가 없어 그리지 않음 (ADR-0020)
- 추정: 지하 도로: 정밀도로지도 도로 유형 2·4를 터널·지하차도로 보고(코드표 확인 전, 높이값을 지형과 비교해 정함) 그 안의 차선·노면표시·신호등·차도구간 면은 그리지 않음. 도로중심선은 터널 범위 안에서 터널과 나란한 부분만 지움 — 지하차도 위의 중심선은 지상 도로와 구분할 수 없어 그대로 둠. 터널에서 벗어난 중심선은 지운 터널 구간에 이어지고 터널 링크 50 m 안에서 나란하며 그 자리 지형이 터널보다 10 m 넘게 높은 부분만 (폭 6 m 미만 길은 빼고) 더 지움(판단, ADR-0022) — 터널 입구 근처의 벗어난 구간은 남을 수 있음
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 64동, 1층 가정 162동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지(또는 도로명주소)의 건축면적 대조로 이음 88동
- 추정: 건물 지붕: 지역 보정 자료(corrections/building-forms.json, 관찰 2026-12-10)의 지붕 형태를 2동에 적용, 경사 지붕 0동 — 관찰로 정한 형태이고 처마·경사 폭을 재지 못한 곳은 기본 기울기로 추정, 모양은 도형의 최소 외접 사각형 기준 (ADR-0023). 나머지 건물은 평지붕
- 추정: 건물 외관: 같은 보정 자료의 관찰로 복도식 0동은 복도 쪽 긴 벽을 층마다 복도 띠로, 2동은 관찰한 외벽·지붕 색으로 그림 (ADR-0023) — 색은 눈으로 고른 대표색
- 추정: 건물 뚫린 마당: 같은 보정 자료의 관찰로 1동의 도형에서 지붕 없는 마당(경기장 그라운드·중정) 17843.4 m²를 뺌 (ADR-0023) — 원자료 도형이 관람석 바깥선까지 한 덩이라 상자로 서던 것. 마당 윤곽은 화면에서 잰 추정
- 추정: 대지 바닥: 지역 보정 자료(corrections/site-features.json, 관찰 2026-12-10)의 대지(단지·학교·공원·운동장 등) 1곳 윤곽 4개를 지면 그림에 칠함 — 면은 2D 일반 지도 연석선의 중심이나 화면에서 짚은 모서리, 세부는 영상에서 잰 위치라 약 0.5 m 어긋날 수 있고, 주차 칸 선은 칸 너비로 나눈 추정, 색은 눈으로 고른 대표색 (ADR-0023). 지형 높이는 바꾸지 않음. 놀이터·운동장·트랙·체육 코트 바닥은 관찰한 자리에 대표색으로 칠함 — 트랙·필드 크기는 화면에서 잰 중심·방향에 경기장 규격 일반값을 맞춘 것
- 추정: 지형: 브이월드 DEM 15레벨(약 1.5 × 1.9 m)을 8 m 격자로 읽음 — 옹벽·턱은 8 m 폭 비탈로 나타남. 15레벨 자료가 없는 칸은 등고선 보간 지형에 둘레 높이를 맞춰 이은 추정 (ADR-0032)
- 추정: 도로면: 폭 3 m 이상 포장도로는 표고 자료에서 중심선을 따라 읽은 노면 높이로 펴서 지형에 끼워 넣음 — 가로 기울기는 4차로쯤 이상만 표고 자료에서 읽고 좁은 길은 0으로 둠. 도로폭 안에 높이가 다른 면이 있는 자리는 펴지 않고 지형 그대로 둠. 다리 밑 땅 높이라 짧게 꺼진 20곳 444 m는 양 끝 높이로 이은 추정이고, 그 밑을 지나는 길은 다리(ADR-0019 보류)를 그리기 전까지 막혀 보임 (ADR-0033)
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
