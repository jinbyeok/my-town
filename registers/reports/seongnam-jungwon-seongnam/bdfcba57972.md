# 제작 결과 보고 — seongnam-jungwon-seongnam (41133101)

- 빌드: `bdfcba57972` · 파이프라인 0.1.0 · 제작 지침 v0.5
- 원자료 기준일: 2026-12-06 · 입력 해시: `dfcba579720e345a…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-hadaewon/title.json` sha256 `39b857c6a822…`
- `building-register/seongnam-jungwon-jungang/title.json` sha256 `5032c823ccf7…`
- `building-register/seongnam-jungwon-seongnam/title.json` sha256 `a0fc7f7cd8b4…`
- `building-register/seongnam-jungwon-yeosu/title.json` sha256 `442a045ec1a3…`
- `building-register/seongnam-sujeong-sinheung/title.json` sha256 `afe92872a8bd…`
- `building-register/seongnam-sujeong-sujin/title.json` sha256 `2aa00128a5e0…`
- `building-register/seongnam-sujeong-taepyeong/title.json` sha256 `f0ddad0202d5…`
- `gbis/stations/coverage` sha256 `cells:16:202…`
- `gbis/stations/records` sha256 `fa0efe4c8752…`
- `ngii-contour/blocks` sha256 `8d0a4d179a86…`
- `safetydata/streetlights/coverage` sha256 `emd:41133101…`
- `safetydata/streetlights/records` sha256 `6e6a131207ec…`
- `safetydata/streetlights/settings` sha256 `d9f5f3e4d6f8…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `3c358f02ce0b…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `9d4cec5b70bf…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `0ac9ffa09091…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `a7830977924c…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `db2f0e5b2747…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `5eaace6d6446…`
- `vworld/LT_C_SPBD.geojson` sha256 `9dc79cc44553…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `faa1bb9ed9ca…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `f06b47422e5f…`
- `vworld/LT_L_A2LINK.geojson` sha256 `c4e346c6435e…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `8dc958ee80cd…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `c6b505354e4e…`
- `vworld/LT_L_SPRD.geojson` sha256 `59fc43ce8899…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `16b710394b39…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `df744eba6fc2…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `b1234ae7d6df…`
- `vworld/boundary.geojson` sha256 `07d7291a1154…`
- 표고: contour-laplace-v2: 1/5,000 등고선 조화 보간 + 정밀도로지도 일반도로 높이 고정 (도로 24 m 안 등고선 제외), 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0
- 등고선 잠금 (ADR-0018): 잠근 블록 11개 그대로 사용 · 입력이 바뀐 잠근 블록 0개 · 잠금에 없는 블록 0개

## 산출 요약

- 건물 2446동 (원자료에서 읽은 수 9807, 식별자 없음 0)
- 높이 근거: 건축물대장 1149 · 대장 면적 대조 14 · 브이월드 높이 0 · 층수 기반 추정 963 · 1층 가정 320
- 창 배열 (추정, ADR-0019): {"none": 2446, "apartment": 0, "house": 0, "shop": 0, "office": 0, "generic": 0}
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 7057, "polygons": 0, "width_source": 7057, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 34, "sidewalkPolygons": 99, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 27320, "divided": 432, "junctionGaps": 248, "marked": 1164, "oneway": 924, "overWaterRemovedM": 480, "segments": 7058, "skip:narrow": 1, "skip:odd-lanes": 164, "skip:one-lane": 5507, "skip:unpaved": 222}, "lineLengthM": {"white_dash": 25314.4, "yellow": 17687.4}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 5971}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"bumps": 3, "bumps:direction:road": 1, "bumps:direction:squareShape": 2, "crosswalks": 44, "crosswalks:direction:road": 9, "crosswalks:direction:shape": 35, "lines:kind:501": 223, "lines:kind:502": 29, "lines:kind:503": 647, "lines:kind:504": 97, "lines:kind:505": 443, "lines:kind:506": 235, "lines:kind:515": 256, "lines:kind:525": 28, "lines:kind:530": 43, "lines:kind:531": 42, "lines:overWaterRemovedM": 749, "marks:notDrawn:534": 4, "marks:notDrawn:5371": 233, "marks:notDrawn:5372": 42, "marks:notDrawn:5373": 25, "marks:notDrawn:5374": 3, "marks:notDrawn:5381": 6, "marks:notDrawn:5382": 19, "marks:notDrawn:5391": 4, "marks:notDrawn:5392": 9, "marks:notDrawn:5431": 27, "marks:notDrawn:5432": 1, "marks:notDrawn:599": 28}, "lineLengthM": {"blue": 2136.4, "crosswalkStripes": 2762.9, "stop": 411.9, "white": 101459.3, "yellow": 18120.3}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 19738, "speed-bumps": 0, "site-markings": 0}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015). 터널에서 벗어난 도로중심선은 지운 터널 구간에 이어지고 그 자리 지형이 터널보다 높은 곳만 더 지움 (ADR-0022)", "counts": {"carriageway:tunnel:removed": 2, "carriageway:underpass:removed": 2, "centerlines:clipped": 3, "centerlines:tunnelRemovedM": 38, "links:tunnel": 6, "links:underpass": 8, "surfaceLines:removed": 31, "surfaceMarks:removed": 45}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0, "offsetWideM": 50.0, "offsetDepthM": 10.0, "offsetStepM": 10.0, "offsetTouchM": 0.5, "offsetMinWidthM": 6.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 11, "forest:갈색약건산림토양": 30, "forest:경작지": 2, "forest:기타": 1, "forest:미숙토양": 1, "forest:사방지토양": 2, "forest:약침식토양": 4, "forest:제지": 10, "parking": 0, "parks:grass_artificial": 7, "parks:paved": 2, "parks:미집행": 23, "parks:칠하지 않음": 5}, "available": true, "areaInRegionM2": {"forest_mixed": 98311, "paved": 98592, "grass_artificial": 1674}}
- 가로등·보안등: {"streetLight": 447} · 좌표 검사 {"streetlights": {"points": 451, "maxInsideBuildingRatio": 0.1, "maxMedianCenterlineM": 15.0, "insideBuildingRatio": 0.0044, "centerlineM": {"p10": 2.81, "median": 7.83, "p90": 20.45}, "sharedPositionRatio": 0.0, "passed": true}}
- 버스 정류소: 33곳 · 자료 ready · 좌표 검사 {"points": 38, "maxInsideBuildingRatio": 0.1, "buildingEdgeM": 3.0, "maxMedianCenterlineM": 25.0, "minPointsToJudge": 5, "insideBuildingRatio": 0.1316, "deepInsideBuildingRatio": 0.0, "centerlineM": {"p10": 8.85, "median": 14.22, "p90": 26.41}, "passed": true}
- 근경 타일 17개 (512 m), 중간 단계 13개, 지형 칸 31176개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 노면표시(정밀도로지도): 위치는 출처 도형, 선 폭 0.15 m·정지선 0.45 m·점선 3 m/5 m·횡단보도 줄무늬 0.5 m/0.5 m는 규격 일반값으로 가정. 화살표·노면 문자는 원자료가 바깥 사각형뿐이라 그리지 않음
- 추정: 신호등: 위치·지주는 정밀도로지도, 높이는 신호등과 지주 높이값의 차(없으면 성남시 중앙값 가정), 바라보는 쪽은 제어하는 주행경로링크의 반대 방향(보행 신호등은 가까운 횡단보도 쪽), 지주·가로대·등기구 모양과 치수는 규격 일반 형태로 가정. 유형 코드의 뜻은 코드표 확인 전 — 유형 11을 보행 신호등, 나머지를 차량 신호등으로 봄. 지주 ID가 없는 신호등은 구조물 자료가 없어 등기구만 그림
- 추정: 가로등·보안등: 위치는 재난안전데이터 공통POI 그대로(좌표 검사 통과 자료만, 건물 안에 찍힌 점은 뺌). 여러 대장(시설관서명이 관리번호·주소 이름·빈 값)이 같은 등을 함께 실은 것으로 보이는 짝(서로 가장 가까운 10 m 안)은 하나로 보고 관리번호 대장의 위치를 씀(판단). 높이 10·6 m와 팔 1.8·0.9 m, 등기구 모양은 규격 일반값 가정, 팔은 가장 가까운 차도 면 쪽으로 추정. 밤 불빛 원판(반지름 18·10 m)은 빛이 닿는 범위를 가정해 그림
- 추정: 버스 정류소: 위치·이름·정류소번호·중앙차로 여부는 경기버스정보 정류소 조회 그대로(좌표 검사 통과 자료만, 건물 안과 하천 위에 찍힌 점은 뺌). 지주형 표지(높이 3 m)·표지판·노선 안내판의 모양과 치수는 가정 — 지도에서 알아보기 쉽게 일반 치수보다 조금 크게 그리고 표지판에 버스 그림(지도 기호, 실제 도안 아님)을 넣음. 보는 쪽은 30 m 안의 가장 가까운 차도 면 쪽으로 추정. 쉘터(승차대)·의자는 시설 형태 자료가 없어 그리지 않음 (ADR-0020)
- 추정: 지하 도로: 정밀도로지도 도로 유형 2·4를 터널·지하차도로 보고(코드표 확인 전, 높이값을 지형과 비교해 정함) 그 안의 차선·노면표시·신호등·차도구간 면은 그리지 않음. 도로중심선은 터널 범위 안에서 터널과 나란한 부분만 지움 — 지하차도 위의 중심선은 지상 도로와 구분할 수 없어 그대로 둠. 터널에서 벗어난 중심선은 지운 터널 구간에 이어지고 터널 링크 50 m 안에서 나란하며 그 자리 지형이 터널보다 10 m 넘게 높은 부분만 (폭 6 m 미만 길은 빼고) 더 지움(판단, ADR-0022) — 터널 입구 근처의 벗어난 구간은 남을 수 있음
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 963동, 1층 가정 320동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지(또는 도로명주소)의 건축면적 대조로 이음 14동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지형: 정밀도로지도 일반도로(주행경로링크 유형 1) 높이값에 맞추고 그 도로에서 24 m 안의 등고선은 쓰지 않음 (ADR-0017) — 정밀도로지도가 없는 생활도로·단지 안과 교량·고가 아래, 터널·지하차도 위는 등고선 보간 그대로. 도로 옆 옹벽·절토면은 경사면으로 이어짐
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
