# 제작 결과 보고 — seongnam-sujeong-sinheung (41131101)

- 빌드: `bbaced76ebd` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-06 · 입력 해시: `baced76ebdb678b4…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-geumgwang/title.json` sha256 `04ca69ec82af…`
- `building-register/seongnam-jungwon-jungang/title.json` sha256 `5032c823ccf7…`
- `building-register/seongnam-jungwon-sangdaewon/title.json` sha256 `9190ec4985d3…`
- `building-register/seongnam-jungwon-seongnam/title.json` sha256 `a0fc7f7cd8b4…`
- `building-register/seongnam-sujeong-bokjeong/title.json` sha256 `04c86ecf3edd…`
- `building-register/seongnam-sujeong-dandae/title.json` sha256 `9a2ef7987a0b…`
- `building-register/seongnam-sujeong-sanseong/title.json` sha256 `d04dc40acbc8…`
- `building-register/seongnam-sujeong-sinheung/title.json` sha256 `afe92872a8bd…`
- `building-register/seongnam-sujeong-sujin/title.json` sha256 `2aa00128a5e0…`
- `building-register/seongnam-sujeong-taepyeong/title.json` sha256 `f0ddad0202d5…`
- `ngii-contour/blocks` sha256 `d99866064885…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `c16cf06d2190…`
- `vworld/LT_C_B3SURFACEMARK.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_C4SPEEDBUMP.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `aed7aecc9655…`
- `vworld/LT_C_SPBD.geojson` sha256 `a42708b5b8dc…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `e1881c790c87…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_L_A2LINK.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_L_B2SURFACELINEMARK.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `79f5216bbe19…`
- `vworld/LT_L_SPRD.geojson` sha256 `318cdad7ecb0…`
- `vworld/LT_P_C1TRAFFICLIGHT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_P_C6POSTPOINT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_P_CROSSWALK.geojson` sha256 `b0cb4e28ce85…`
- `vworld/boundary.geojson` sha256 `d42ce4444f0b…`
- `vworld/wfs-capabilities.xml` sha256 `21a4f79e88d3…`
- 표고: contour-laplace-v2: 1/5,000 등고선 조화 보간 + 정밀도로지도 일반도로 높이 고정 (도로 24 m 안 등고선 제외), 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 4885동 (원자료에서 읽은 수 12727, 식별자 없음 0)
- 높이 근거: 건축물대장 905 · 대장 면적 대조 23 · 브이월드 높이 0 · 층수 기반 추정 3196 · 1층 가정 761
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 11481, "polygons": 0, "width_source": 11481, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 0, "sidewalkPolygons": 0, "markings": {"basis": "estimated", "fields": {"divided": "dvyn", "lanes": "rdln", "oneway": "onsd", "paving": "pvqt", "width": "rvwd"}, "counts": {"divided": 271, "junctionGaps": 175, "marked": 1238, "oneway": 1384, "segments": 11481, "skip:narrow": 10, "skip:odd-lanes": 90, "skip:one-lane": 9996, "skip:unpaved": 147}, "lineLengthM": {"white_dash": 16920.6, "yellow": 19196.1}, "assumed": {"laneWidthM": 3.0, "arterialLaneWidthM": 3.25, "arterialMinLanes": 4, "medianWidthM": 2.0, "centerlineMinCarriagewayM": 6.0, "lineWidthM": 0.15, "dashM": [3.0, 5.0], "junctionMarginM": 2.0}, "quadsInRegion": 8250}, "surfaceSource": {"basis": "source", "layers": {"speedBumps": "LT_C_C4SPEEDBUMP", "surfaceLines": "LT_L_B2SURFACELINEMARK", "surfaceMarks": "LT_C_B3SURFACEMARK"}, "counts": {}, "lineLengthM": {}, "assumed": {"lineWidthM": 0.15, "stopLineWidthM": 0.45, "doubleLineGapM": 0.15, "dashM": [3.0, 5.0], "crosswalkStripeM": [0.5, 0.5], "speedBumpHeightM": 0.1, "speedBumpBandM": 0.5, "speedBumpSliceM": 0.25, "sourceCoverM": 4.0, "roadDirectionMaxM": 30.0, "shapeAxisMinRatio": 1.3, "mixedDoubleLine": "3: 왼쪽 점선, 4: 오른쪽 점선 (선 방향 기준)"}, "quadsInRegion": {"road-markings-source": 0, "speed-bumps": 0}}, "underground": {"basis": "source", "rule": "정밀도로지도 도로 유형 2(터널)·4(지하차도) — 코드 뜻은 높이값을 지형과 비교해 정함 (ADR-0015)", "counts": {}, "assumed": {"linkHalfWidthM": 2.0, "tunnelGapFillM": 25.0, "tunnelMarginM": 3.0, "parallelMaxDeg": 30.0}}}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 0, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 9, "forest:갈색약건산림토양": 31, "forest:기타": 8, "forest:약침식토양": 5, "forest:적색계갈색약건산림토양": 1, "forest:제지": 3, "parking": 0, "parks:grass_artificial": 5, "parks:미집행": 49, "parks:칠하지 않음": 3}, "available": true, "areaInRegionM2": {"forest_mixed": 242685}}
- 가로등·보안등: {} · 좌표 검사 {}
- 근경 타일 14개 (512 m), 중간 단계 10개, 지형 칸 27882개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 차도·길가: 도로폭(보도 포함 실폭으로 봄) 안을 차로수 × 차로 폭 3·3.25 m(+분리대 2 m)의 차도와 나머지 길가로 나눠 칠함 — 보도 유무·폭은 원자료에 없음
- 추정: 차선: 수치지형도 도로중심선의 차로수·분리대·일방통행으로 중앙선(황색)·차선(백색 점선 3 m/5 m) 위치를 추정, 교차로는 만나는 도로 폭 + 2 m 비움 — 정밀도로지도 노면선표시(B2) 도형으로 바꿔야 함. 1차로·홀수 차로 양방향·비포장 도로와 하천 위(교량 자료 없음)는 긋지 않음
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 3196동, 1층 가정 761동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 23동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지형: 정밀도로지도 일반도로(주행경로링크 유형 1) 높이값에 맞추고 그 도로에서 24 m 안의 등고선은 쓰지 않음 (ADR-0017) — 정밀도로지도가 없는 생활도로·단지 안과 교량·고가 아래, 터널·지하차도 위는 등고선 보간 그대로. 도로 옆 옹벽·절토면은 경사면으로 이어짐
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
