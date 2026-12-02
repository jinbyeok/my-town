# 제작 결과 보고 — seongnam-bundang-baekhyeon (41135110)

- 빌드: `b48c03bb3eb` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `48c03bb3eb539fe8…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-baekhyeon/title.json` sha256 `a2e254a545bc…`
- `building-register/seongnam-bundang-daejang/title.json` sha256 `42af18f6d282…`
- `building-register/seongnam-bundang-gungnae/title.json` sha256 `d3b096e36d8c…`
- `building-register/seongnam-bundang-hasanun/title.json` sha256 `91ced3763c55…`
- `building-register/seongnam-bundang-imae/title.json` sha256 `d28ea639205b…`
- `building-register/seongnam-bundang-jeongja/title.json` sha256 `1c1828a2e3d9…`
- `building-register/seongnam-bundang-pangyo/title.json` sha256 `dad8fd9c3ce8…`
- `building-register/seongnam-bundang-sampyeong/title.json` sha256 `19ecece74a45…`
- `building-register/seongnam-bundang-seohyeon/title.json` sha256 `361b46df93b9…`
- `building-register/seongnam-bundang-sunae/title.json` sha256 `e1e27d09d1ab…`
- `building-register/seongnam-bundang-unjung/title.json` sha256 `0d8a27b060fc…`
- `ngii-contour/blocks` sha256 `173d90c4a87c…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `5b29ca3f8869…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `e147e6efa881…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `0adb199a22fd…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `d9ab7d188d12…`
- `vworld/LT_C_SPBD.geojson` sha256 `f8119dcc9f16…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `9e6ec11fa540…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `ce85c149de85…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `c113601dc3cd…`
- `vworld/LT_L_SPRD.geojson` sha256 `464d75509574…`
- `vworld/boundary.geojson` sha256 `411d50d1efd5…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 615동 (원자료에서 읽은 수 2653, 식별자 없음 0)
- 높이 근거: 건축물대장 474 · 대장 면적 대조 18 · 브이월드 높이 0 · 층수 기반 추정 61 · 1층 가정 62
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 2825, "polygons": 0, "width_source": 2825, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 48, "sidewalkPolygons": 172}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 3, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 22, "forest:갈색약건산림토양": 70, "forest:갈색적윤산림토양": 1, "forest:경작지": 5, "forest:기타": 13, "forest:제지": 22, "forest:주거지": 4, "parking": 0, "parks:grass_artificial": 34, "parks:grass_natural": 29, "parks:paved": 11, "parks:미집행": 13, "parks:칠하지 않음": 118}, "available": true, "areaInRegionM2": {"field": 750, "forest_mixed": 1333522, "paved": 30524, "grass_natural": 26041, "grass_artificial": 181524}}
- 근경 타일 29개 (512 m), 지형 칸 56295개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 61동, 1층 가정 62동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 18동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
