# 제작 결과 보고 — seongnam-bundang-seogun (41135117)

- 빌드: `bbca8f9d8be` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-06 · 입력 해시: `bca8f9d8bedce412…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-daejang/title.json` sha256 `5d37adb3f973…`
- `building-register/seongnam-bundang-seogun/title.json` sha256 `61bea4116602…`
- `building-register/seongnam-bundang-unjung/title.json` sha256 `8d7de6655472…`
- `ngii-contour/blocks` sha256 `6e9cb6418a46…`
- `safetydata/streetlights/coverage` sha256 `emd:41135117…`
- `safetydata/streetlights/records` sha256 `0e52976e0ac7…`
- `safetydata/streetlights/settings` sha256 `d9f5f3e4d6f8…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `033eddb1916b…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `784c0f5b7445…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `dd49d426cdb5…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `e3b3481ecf1e…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `c0d36ada9b3b…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `bdee620fd007…`
- `vworld/LT_C_SPBD.geojson` sha256 `3f2ac34ff0ec…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `b6be7fbec44f…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `14d4514d0826…`
- `vworld/LT_L_A2LINK.geojson` sha256 `86679b73b63d…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `de1a83690b31…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `f31cdbf72962…`
- `vworld/LT_L_SPRD.geojson` sha256 `3d9b45d68023…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `6349ec20b00f…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `701145b278d4…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `bd992f3441e8…`
- `vworld/boundary.geojson` sha256 `a08901d195fa…`
- 표고: contour-laplace-v2: 1/5,000 등고선 조화 보간 + 정밀도로지도 일반도로 높이 고정 (도로 24 m 안 등고선 제외), 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0
- 등고선 잠금 (ADR-0018): 잠근 블록 10개 그대로 사용 · 입력이 바뀐 잠근 블록 0개 · 잠금에 없는 블록 0개

## 산출 요약

- 건물 156동 (원자료에서 읽은 수 465, 식별자 없음 0)
- 높이 근거: 건축물대장 81 · 대장 면적 대조 17 · 브이월드 높이 0 · 층수 기반 추정 28 · 1층 가정 30
- 창 배열 (추정, ADR-0019): {"none": 33, "apartment": 0, "house": 46, "shop": 60, "office": 0, "generic": 17}
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 966, "polygons": 0, "width_source": 966, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 1, "sidewalkPolygons": 1, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 792, "divided": 13, "junctionGaps": 32, "marked": 166, "oneway": 23, "overWaterRemovedM": 9, "segments": 966, "skip:odd-lanes": 8, "skip:one-lane": 449, "skip:unpaved": 343}, "lineLengthM": {"white_dash": 38.6, "yellow": 6698.9}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 1484}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"bumps": 6, "bumps:direction:road": 6, "crosswalks": 2, "crosswalks:direction:road": 2, "lines:kind:501": 18, "lines:kind:503": 28, "lines:kind:505": 20, "lines:kind:506": 1, "lines:kind:515": 17, "lines:kind:530": 3, "lines:kind:531": 1, "marks:notDrawn:5371": 17, "marks:notDrawn:5372": 1, "marks:notDrawn:5373": 3, "marks:notDrawn:5382": 1}, "lineLengthM": {"crosswalkStripes": 28.5, "stop": 10.7, "white": 4791.4, "yellow": 8576.1}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 0, "speed-bumps": 0}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015)", "counts": {}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 1, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 24, "forest:갈색약건산림토양": 95, "forest:갈색적윤산림토양": 2, "forest:경작지": 18, "forest:제지": 51, "parking": 0, "parks:grass_artificial": 1, "parks:paved": 1, "parks:미집행": 1}, "available": true, "areaInRegionM2": {"field": 86552, "forest_mixed": 3381197}}
- 가로등·보안등: {"streetLight": 93} · 좌표 검사 {"streetlights": {"points": 93, "maxInsideBuildingRatio": 0.1, "maxMedianCenterlineM": 15.0, "insideBuildingRatio": 0.0, "centerlineM": {"p10": 2.25, "median": 5.03, "p90": 58.82}, "sharedPositionRatio": 0.0, "passed": true}}
- 근경 타일 28개 (512 m), 중간 단계 16개, 지형 칸 66001개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 가로등·보안등: 위치는 재난안전데이터 공통POI 그대로(좌표 검사 통과 자료만, 건물 안에 찍힌 점은 뺌). 여러 대장(시설관서명이 관리번호·주소 이름·빈 값)이 같은 등을 함께 실은 것으로 보이는 짝(서로 가장 가까운 10 m 안)은 하나로 보고 관리번호 대장의 위치를 씀(판단). 높이 10·6 m와 팔 1.8·0.9 m, 등기구 모양은 규격 일반값 가정, 팔은 가장 가까운 차도 면 쪽으로 추정. 밤 불빛 원판(반지름 12·7 m)은 빛이 닿는 범위를 가정해 그림
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 28동, 1층 가정 30동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 17동
- 추정: 건물 창 배열: 123동에 층수(높이 ÷ 층수 = 층고)·주용도로 양식과 창 간격을 추정해 그림, 공동주택은 대장 세대수로 간격 계산 (ADR-0019) — 실제 창 배열·발코니·외장재와 다르며 영상 대조 전. 층수 정보가 없거나 창을 그리지 않는 용도 33동은 민 벽
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지형: 정밀도로지도 일반도로(주행경로링크 유형 1) 높이값에 맞추고 그 도로에서 24 m 안의 등고선은 쓰지 않음 (ADR-0017) — 정밀도로지도가 없는 생활도로·단지 안과 교량·고가 아래, 터널·지하차도 위는 등고선 보간 그대로. 도로 옆 옹벽·절토면은 경사면으로 이어짐
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
