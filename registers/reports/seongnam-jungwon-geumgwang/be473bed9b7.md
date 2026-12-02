# 제작 결과 보고 — seongnam-jungwon-geumgwang (41133103)

- 빌드: `be473bed9b7` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `e473bed9b7a2decc…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-eunhaeng/title.json` sha256 `1786d14aae26…`
- `building-register/seongnam-jungwon-geumgwang/title.json` sha256 `acb88dc36cc3…`
- `building-register/seongnam-jungwon-jungang/title.json` sha256 `9e58bad93452…`
- `building-register/seongnam-jungwon-sangdaewon/title.json` sha256 `6225d1f7e647…`
- `building-register/seongnam-sujeong-dandae/title.json` sha256 `60036a83292d…`
- `building-register/seongnam-sujeong-sanseong/title.json` sha256 `9f14e658d0d9…`
- `building-register/seongnam-sujeong-sinheung/title.json` sha256 `ece0e21abefa…`
- `building-register/seongnam-sujeong-yangji/title.json` sha256 `844270982adb…`
- `ngii-contour/blocks` sha256 `27fa132cce81…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `3ef6f7436745…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `f10977f96be6…`
- `vworld/LT_C_SPBD.geojson` sha256 `f3fdda8de6e6…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `207897bb6a1f…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `43445313a0a0…`
- `vworld/LT_L_SPRD.geojson` sha256 `98a951377d7c…`
- `vworld/boundary.geojson` sha256 `b956d39bc863…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 2468동 (원자료에서 읽은 수 6023, 식별자 없음 0)
- 높이 근거: 건축물대장 831 · 대장 면적 대조 49 · 브이월드 높이 0 · 층수 기반 추정 1431 · 1층 가정 157
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 5913, "polygons": 0, "width_source": 5913, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 0, "sidewalkPolygons": 0}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 0, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 9, "forest:갈색약건산림토양": 34, "forest:갈색적윤산림토양": 3, "forest:경작지": 3, "forest:기타": 2, "forest:미숙토양": 1, "forest:약침식토양": 3, "forest:제지": 1, "forest:주거지": 1, "parking": 0, "parks:grass_artificial": 7, "parks:paved": 2, "parks:미집행": 26}, "available": true, "areaInRegionM2": {"field": 358, "forest_mixed": 353605, "paved": 10859, "grass_artificial": 79734}}
- 근경 타일 16개 (512 m), 지형 칸 26702개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 1431동, 1층 가정 157동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 49동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
