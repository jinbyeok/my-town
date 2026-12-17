# 제작 결과 보고 — seongnam-sujeong-dunjeon (41131114)

- 빌드: `b65aee8df97` · 파이프라인 0.1.0 · 제작 지침 v0.8
- 원자료 기준일: 2026-12-06 · 입력 해시: `65aee8df9782b128…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-seongnam/title.json` sha256 `a0fc7f7cd8b4…`
- `building-register/seongnam-jungwon-yeosu/title.json` sha256 `442a045ec1a3…`
- `building-register/seongnam-sujeong-dunjeon/title.json` sha256 `4ef9e55aca0c…`
- `building-register/seongnam-sujeong-godeung/title.json` sha256 `06259e8c81d6…`
- `building-register/seongnam-sujeong-sasong/title.json` sha256 `c2d90390ba80…`
- `building-register/seongnam-sujeong-siheung/title.json` sha256 `ebf203bfb3d5…`
- `building-register/seongnam-sujeong-sujin/title.json` sha256 `2aa00128a5e0…`
- `building-register/seongnam-sujeong-taepyeong/title.json` sha256 `f0ddad0202d5…`
- `gbis/stations/coverage` sha256 `cells:14:202…`
- `gbis/stations/records` sha256 `4f53cda18c2b…`
- `ngii-contour/blocks` sha256 `0d40cab1551a…`
- `safetydata/streetlights/coverage` sha256 `emd:41131114…`
- `safetydata/streetlights/records` sha256 `90439e90b2f1…`
- `safetydata/streetlights/settings` sha256 `d9f5f3e4d6f8…`
- `vworld-dem/tiles` sha256 `29df022eb26e…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `e8b62db1cb91…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `d5563fd700dd…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `ba1bcea59d0d…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `7c1d616feb3e…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `faa9e1bf3271…`
- `vworld/LT_C_SPBD.geojson` sha256 `d09816d00413…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `3f6a774c85b4…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `f06b47422e5f…`
- `vworld/LT_L_A2LINK.geojson` sha256 `21685c0921df…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `6821acb1df0c…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `92c1f23b9135…`
- `vworld/LT_L_SPRD.geojson` sha256 `12bd49d8e6fd…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `1cb26e693d9f…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `6d5d7f1a0dcb…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `25bc8b93157a…`
- `vworld/boundary.geojson` sha256 `3a40cda55f70…`
- 표고: vworld-dem15-v1: 브이월드 DEM 15레벨 타일 (약 1.5 × 1.9 m) 쌍선형. 타일이 없는 곳은 등고선 지형에 둘레 높이 차를 120 m 안에서 줄여 이음 — 등고선 지형: contour-laplace-v2: 1/5,000 등고선 조화 보간 + 정밀도로지도 일반도로 높이 고정 (도로 24 m 안 등고선 제외), 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0
- 등고선 잠금 (ADR-0018): 잠근 블록 6개 그대로 사용 · 입력이 바뀐 잠근 블록 0개 · 잠금에 없는 블록 0개

## 산출 요약

- 건물 1동 (원자료에서 읽은 수 247, 식별자 없음 0)
- 높이 근거: 건축물대장 0 · 대장 면적 대조 0 · 브이월드 높이 0 · 층수 기반 추정 1 · 1층 가정 0
- 창 배열 (추정, ADR-0019): {"none": 1, "apartment": 0, "house": 0, "shop": 0, "office": 0, "generic": 0}
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 569, "polygons": 0, "width_source": 569, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 14, "sidewalkPolygons": 19, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 6035, "divided": 36, "junctionGaps": 55, "marked": 182, "oneway": 77, "overWaterRemovedM": 347, "segments": 569, "skip:narrow": 3, "skip:odd-lanes": 7, "skip:one-lane": 207, "skip:unpaved": 170}, "lineLengthM": {"white_dash": 6788.4, "yellow": 6016.0}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 1670}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"crosswalks": 7, "crosswalks:direction:road": 1, "crosswalks:direction:shape": 6, "lines:kind:501": 49, "lines:kind:502": 9, "lines:kind:503": 120, "lines:kind:504": 17, "lines:kind:505": 71, "lines:kind:506": 58, "lines:kind:515": 41, "lines:kind:525": 4, "lines:kind:530": 8, "lines:kind:531": 3, "lines:overWaterRemovedM": 749, "marks:notDrawn:5371": 45, "marks:notDrawn:5372": 4, "marks:notDrawn:5373": 3, "marks:notDrawn:5381": 4, "marks:notDrawn:5382": 4, "marks:notDrawn:5392": 3, "marks:notDrawn:5431": 6}, "lineLengthM": {"blue": 1978.9, "crosswalkStripes": 598.3, "stop": 85.1, "white": 26780.0, "yellow": 4322.3}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 0, "speed-bumps": 0, "site-markings": 0}}, "roadbed": {"available": true, "algorithm": "roadbed-v2", "basis": "estimated", "counts": {"bridgedDips": 0, "bridgedM": 0.0, "dipsOverWater": 4, "otherLevelM2": 826.7, "roads": 175, "separatedPairs": 13, "unevenM": 14.0}, "assumed": {"minWidthM": 3.0, "shoulderM": 0.5, "smoothHalfWindowM": 16.0, "bridgeMaxM": 80.0, "midMinLanes": 2}, "cells": {"8": 1472, "16": 361}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015). 터널에서 벗어난 도로중심선은 지운 터널 구간에 이어지고 그 자리 지형이 터널보다 높은 곳만 더 지움 (ADR-0022)", "counts": {}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0, "offsetWideM": 50.0, "offsetDepthM": 10.0, "offsetStepM": 10.0, "offsetTouchM": 0.5, "offsetMinWidthM": 6.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 7, "forest:갈색약건산림토양": 7, "forest:경작지": 1, "forest:제지": 2, "parking": 0, "parks:grass_artificial": 1, "parks:paved": 2, "parks:미집행": 5}, "available": true, "areaInRegionM2": {"forest_mixed": 23764}}
- 가로등·보안등: {"streetLight": 64} · 좌표 검사 {"streetlights": {"points": 68, "maxInsideBuildingRatio": 0.1, "maxMedianCenterlineM": 15.0, "insideBuildingRatio": 0.0, "centerlineM": {"p10": 4.9, "median": 9.89, "p90": 17.51}, "sharedPositionRatio": 0.0, "passed": true}}
- 버스 정류소: 0곳 · 자료 ready · 좌표 검사 {}
- 근경 타일 15개 (512 m), 중간 단계 7개, 지형 칸 23066개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 가로등·보안등: 위치는 재난안전데이터 공통POI 그대로(좌표 검사 통과 자료만, 건물 안에 찍힌 점은 뺌). 여러 대장(시설관서명이 관리번호·주소 이름·빈 값)이 같은 등을 함께 실은 것으로 보이는 짝(서로 가장 가까운 10 m 안)은 하나로 보고 관리번호 대장의 위치를 씀(판단). 높이 10·6 m와 팔 1.8·0.9 m, 등기구 모양은 규격 일반값 가정, 팔은 가장 가까운 차도 면 쪽으로 추정. 밤 불빛 원판(반지름 18·10 m)은 빛이 닿는 범위를 가정해 그림
- 추정: 가로등·보안등: 하천 위(다리 위)에 찍힌 4개는 다리 상판을 아직 그리지 않아(ADR-0019 보류) 놓지 않음
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 1동, 1층 가정 0동
- 추정: 지형: 브이월드 DEM 15레벨(약 1.5 × 1.9 m)을 8 m 격자로 읽음 — 옹벽·턱은 8 m 폭 비탈로 나타남. 15레벨 자료가 없는 칸은 등고선 보간 지형에 둘레 높이를 맞춰 이은 추정 (ADR-0032)
- 추정: 도로면: 폭 3 m 이상 포장도로는 표고 자료에서 중심선을 따라 읽은 노면 높이로 펴서 지형에 끼워 넣음 — 가로 기울기는 4차로쯤 이상만 표고 자료에서 읽고 좁은 길은 0으로 둠. 도로폭 안에 높이가 다른 면이 있는 자리는 펴지 않고 지형 그대로 둠. 다리 밑 땅 높이라 짧게 꺼진 0곳 0 m는 양 끝 높이로 이은 추정이고, 그 밑을 지나는 길은 다리(ADR-0019 보류)를 그리기 전까지 막혀 보임 (ADR-0033)
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
