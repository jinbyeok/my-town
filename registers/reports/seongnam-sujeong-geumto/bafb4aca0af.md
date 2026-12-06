# 제작 결과 보고 — seongnam-sujeong-geumto (41131116)

- 빌드: `bafb4aca0af` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-05 · 입력 해시: `afb4aca0af232235…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-pangyo/title.json` sha256 `8f6b40c7faa4…`
- `building-register/seongnam-bundang-sampyeong/title.json` sha256 `699bb39e04b1…`
- `building-register/seongnam-bundang-unjung/title.json` sha256 `8d7de6655472…`
- `building-register/seongnam-sujeong-geumto/title.json` sha256 `63cbdd0cfe59…`
- `building-register/seongnam-sujeong-godeung/title.json` sha256 `06259e8c81d6…`
- `building-register/seongnam-sujeong-sangjeok/title.json` sha256 `8ef199c8b66d…`
- `building-register/seongnam-sujeong-siheung/title.json` sha256 `ebf203bfb3d5…`
- `ngii-contour/blocks` sha256 `2f62c4f1df4b…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `8ca56ad77768…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `9d07fa123e62…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `8ca0ebc34ee4…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `433b1d96b7bc…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `df018c8205ba…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `74df08d33739…`
- `vworld/LT_C_SPBD.geojson` sha256 `240b00eee347…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `a55c3796fb60…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `42481ccc662a…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `57e089c42d9b…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `2758d61248ca…`
- `vworld/LT_L_SPRD.geojson` sha256 `baf0ad3ae783…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `3d7a10a1f568…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `6ff65547e0ae…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `4358c1550ee0…`
- `vworld/boundary.geojson` sha256 `29fe53cb70ae…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 286동 (원자료에서 읽은 수 1331, 식별자 없음 0)
- 높이 근거: 건축물대장 101 · 대장 면적 대조 14 · 브이월드 높이 0 · 층수 기반 추정 131 · 1층 가정 40
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 2758, "polygons": 0, "width_source": 2758, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 61, "sidewalkPolygons": 172, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"coveredBySourceM": 61425, "divided": 254, "junctionGaps": 252, "marked": 809, "oneway": 147, "overWaterRemovedM": 286, "segments": 2758, "skip:narrow": 24, "skip:odd-lanes": 40, "skip:one-lane": 1185, "skip:unpaved": 700}, "lineLengthM": {"white_dash": 13968.8, "yellow": 16668.5}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 2401}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {"bumps": 33, "bumps:direction:road": 1, "bumps:direction:shape": 32, "crosswalks": 138, "crosswalks:direction:road": 1, "crosswalks:direction:shape": 137, "lines:kind:501": 519, "lines:kind:502": 71, "lines:kind:503": 1014, "lines:kind:504": 159, "lines:kind:505": 630, "lines:kind:506": 460, "lines:kind:515": 703, "lines:kind:525": 77, "lines:kind:530": 122, "lines:kind:531": 27, "lines:overWaterRemovedM": 711, "lines:skipped-type:999": 34, "marks:notDrawn:524": 3, "marks:notDrawn:534": 19, "marks:notDrawn:5371": 538, "marks:notDrawn:5372": 92, "marks:notDrawn:5373": 120, "marks:notDrawn:5381": 14, "marks:notDrawn:5382": 32, "marks:notDrawn:5383": 3, "marks:notDrawn:5391": 17, "marks:notDrawn:5392": 24, "marks:notDrawn:5431": 62, "marks:notDrawn:5432": 2, "marks:notDrawn:544": 5}, "lineLengthM": {"blue": 8715.2, "crosswalkStripes": 6669.9, "stop": 895.4, "white": 220231.7, "yellow": 36559.3}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 67990, "speed-bumps": 709}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 55, "forest:갈색약건산림토양": 193, "forest:갈색적윤산림토양": 9, "forest:경작지": 20, "forest:기타": 11, "forest:사방지토양": 1, "forest:제지": 76, "forest:주거지": 2, "parking": 0, "parks:grass_artificial": 20, "parks:grass_natural": 13, "parks:paved": 5, "parks:미집행": 47, "parks:칠하지 않음": 33}, "available": true, "areaInRegionM2": {"field": 24840, "forest_mixed": 6506051, "paved": 94813, "grass_natural": 0, "grass_artificial": 3935}}
- 근경 타일 52개 (512 m), 중간 단계 25개, 지형 칸 137820개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 노면표시(정밀도로지도): 위치는 출처 도형, 선 폭 0.15 m·정지선 0.45 m·점선 3 m/5 m·횡단보도 줄무늬 0.5 m/0.5 m는 규격 일반값으로 가정. 화살표·노면 문자는 원자료가 바깥 사각형뿐이라 그리지 않음
- 추정: 과속방지턱: 위치·외곽은 출처 도형, 높이 10 cm 원호형과 황색·백색 사선 도색은 가정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 131동, 1층 가정 40동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 14동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
