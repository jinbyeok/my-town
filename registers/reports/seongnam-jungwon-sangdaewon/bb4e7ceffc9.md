# 제작 결과 보고 — seongnam-jungwon-sangdaewon (41133105)

- 빌드: `bb4e7ceffc9` · 파이프라인 0.1.0 · 제작 지침 v0.8
- 원자료 기준일: 2026-12-06 · 입력 해시: `b4e7ceffc96e43c0…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-eunhaeng/title.json` sha256 `86c4b501d8fe…`
- `building-register/seongnam-jungwon-galhyeon/title.json` sha256 `e8af24520e25…`
- `building-register/seongnam-jungwon-geumgwang/title.json` sha256 `04ca69ec82af…`
- `building-register/seongnam-jungwon-hadaewon/title.json` sha256 `39b857c6a822…`
- `building-register/seongnam-jungwon-jungang/title.json` sha256 `5032c823ccf7…`
- `building-register/seongnam-jungwon-sangdaewon/title.json` sha256 `9190ec4985d3…`
- `building-register/seongnam-sujeong-dandae/title.json` sha256 `9a2ef7987a0b…`
- `building-register/seongnam-sujeong-sanseong/title.json` sha256 `d04dc40acbc8…`
- `building-register/seongnam-sujeong-sinheung/title.json` sha256 `afe92872a8bd…`
- `building-register/seongnam-sujeong-yangji/title.json` sha256 `e1973afeea52…`
- `gbis/stations/coverage` sha256 `cells:41:202…`
- `gbis/stations/records` sha256 `fe6d04648ea6…`
- `ngii-contour/blocks` sha256 `b640489a920b…`
- `safetydata/streetlights/coverage` sha256 `emd:41133105…`
- `safetydata/streetlights/records` sha256 `787346272ce9…`
- `safetydata/streetlights/settings` sha256 `d9f5f3e4d6f8…`
- `vworld-dem/tiles` sha256 `817793cbaee6…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `94b01a67f2ea…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `6b0bf78098ef…`
- `vworld/LT_C_SPBD.geojson` sha256 `df77e9519731…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `9f9d9419aef6…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_L_A2LINK.geojson` sha256 `37d567c9e1f7…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `20ce4675c443…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `54b5d0d6f9e6…`
- `vworld/LT_L_SPRD.geojson` sha256 `009e1d99cdd4…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `237806f3fe5b…`
- `vworld/boundary.geojson` sha256 `749a2f165904…`
- 표고: vworld-dem15-v1: 브이월드 DEM 15레벨 타일 (약 1.5 × 1.9 m) 쌍선형. 타일이 없는 곳은 등고선 지형에 둘레 높이 차를 120 m 안에서 줄여 이음 — 등고선 지형: contour-laplace-v2: 1/5,000 등고선 조화 보간 + 정밀도로지도 일반도로 높이 고정 (도로 24 m 안 등고선 제외), 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0
- 등고선 잠금 (ADR-0018): 잠근 블록 4개 그대로 사용 · 입력이 바뀐 잠근 블록 0개 · 잠금에 없는 블록 0개

## 산출 요약

- 건물 4410동 (원자료에서 읽은 수 11305, 식별자 없음 0)
- 높이 근거: 건축물대장 1145 · 대장 면적 대조 117 · 브이월드 높이 0 · 층수 기반 추정 2537 · 1층 가정 611
- 창 배열 (추정, ADR-0019): {"none": 4410, "apartment": 0, "house": 0, "shop": 0, "office": 0, "generic": 0}
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 12002, "polygons": 0, "width_source": 12002, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 0, "sidewalkPolygons": 0, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 344, "divided": 241, "junctionGaps": 438, "marked": 2100, "oneway": 1585, "segments": 12002, "skip:narrow": 6, "skip:odd-lanes": 334, "skip:one-lane": 9368, "skip:unpaved": 194}, "lineLengthM": {"white_dash": 31440.2, "yellow": 49856.9}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 24847}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"lines:kind:503": 1, "lines:kind:505": 4}, "lineLengthM": {"white": 1464.0}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 0, "speed-bumps": 0, "site-markings": 0}}, "roadbed": {"available": true, "algorithm": "roadbed-v2", "basis": "estimated", "counts": {"bridgedDips": 19, "bridgedM": 827.8, "dipsOverWater": 0, "otherLevelM2": 2597.7, "roads": 4483, "separatedPairs": 130, "unevenM": 14.0}, "assumed": {"minWidthM": 3.0, "shoulderM": 0.5, "smoothHalfWindowM": 16.0, "bridgeMaxM": 80.0, "midMinLanes": 2}, "cells": {"8": 21997, "16": 3695}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015). 터널에서 벗어난 도로중심선은 지운 터널 구간에 이어지고 그 자리 지형이 터널보다 높은 곳만 더 지움 (ADR-0022)", "counts": {}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0, "offsetWideM": 50.0, "offsetDepthM": 10.0, "offsetStepM": 10.0, "offsetTouchM": 0.5, "offsetMinWidthM": 6.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 0, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 46, "forest:갈색약건산림토양": 169, "forest:갈색적윤산림토양": 13, "forest:경작지": 21, "forest:과수원": 1, "forest:기타": 5, "forest:미숙토양": 2, "forest:약침식토양": 8, "forest:제지": 21, "forest:주거지": 1, "parking": 0, "parks:grass_artificial": 10, "parks:paved": 2, "parks:미집행": 60}, "available": true, "areaInRegionM2": {"field": 40609, "orchard": 5353, "forest_mixed": 4503658, "grass_artificial": 45342}}
- 가로등·보안등: {"streetLight": 635} · 좌표 검사 {"streetlights": {"points": 635, "maxInsideBuildingRatio": 0.1, "maxMedianCenterlineM": 15.0, "insideBuildingRatio": 0.0, "centerlineM": {"p10": 4.84, "median": 7.86, "p90": 15.71}, "sharedPositionRatio": 0.0, "passed": true}}
- 버스 정류소: 77곳 · 자료 ready · 좌표 검사 {"points": 89, "maxInsideBuildingRatio": 0.1, "buildingEdgeM": 3.0, "maxMedianCenterlineM": 25.0, "minPointsToJudge": 5, "insideBuildingRatio": 0.1348, "deepInsideBuildingRatio": 0.0, "centerlineM": {"p10": 3.51, "median": 9.54, "p90": 19.04}, "passed": true}
- 근경 타일 45개 (512 m), 중간 단계 25개, 지형 칸 118898개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 가로등·보안등: 위치는 재난안전데이터 공통POI 그대로(좌표 검사 통과 자료만, 건물 안에 찍힌 점은 뺌). 여러 대장(시설관서명이 관리번호·주소 이름·빈 값)이 같은 등을 함께 실은 것으로 보이는 짝(서로 가장 가까운 10 m 안)은 하나로 보고 관리번호 대장의 위치를 씀(판단). 높이 10·6 m와 팔 1.8·0.9 m, 등기구 모양은 규격 일반값 가정, 팔은 가장 가까운 차도 면 쪽으로 추정. 밤 불빛 원판(반지름 18·10 m)은 빛이 닿는 범위를 가정해 그림
- 추정: 버스 정류소: 위치·이름·정류소번호·중앙차로 여부는 경기버스정보 정류소 조회 그대로(좌표 검사 통과 자료만, 건물 안과 하천 위에 찍힌 점은 뺌). 지주형 표지(높이 3 m)·표지판·노선 안내판의 모양과 치수는 가정 — 지도에서 알아보기 쉽게 일반 치수보다 조금 크게 그리고 표지판에 버스 그림(지도 기호, 실제 도안 아님)을 넣음. 보는 쪽은 30 m 안의 가장 가까운 차도 면 쪽으로 추정. 쉘터(승차대)·의자는 시설 형태 자료가 없어 그리지 않음 (ADR-0020)
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 2537동, 1층 가정 611동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지(또는 도로명주소)의 건축면적 대조로 이음 117동
- 추정: 지형: 브이월드 DEM 15레벨(약 1.5 × 1.9 m)을 8 m 격자로 읽음 — 옹벽·턱은 8 m 폭 비탈로 나타남. 15레벨 자료가 없는 칸은 등고선 보간 지형에 둘레 높이를 맞춰 이은 추정 (ADR-0032)
- 추정: 도로면: 폭 3 m 이상 포장도로는 표고 자료에서 중심선을 따라 읽은 노면 높이로 펴서 지형에 끼워 넣음 — 가로 기울기는 4차로쯤 이상만 표고 자료에서 읽고 좁은 길은 0으로 둠. 도로폭 안에 높이가 다른 면이 있는 자리는 펴지 않고 지형 그대로 둠. 다리 밑 땅 높이라 짧게 꺼진 19곳 827.8 m는 양 끝 높이로 이은 추정이고, 그 밑을 지나는 길은 다리(ADR-0019 보류)를 그리기 전까지 막혀 보임 (ADR-0033)
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
