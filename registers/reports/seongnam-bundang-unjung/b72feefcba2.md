# 제작 결과 보고 — seongnam-bundang-unjung (41135115)

- 빌드: `b72feefcba2` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `72feefcba2b6697e…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-baekhyeon/title.json` sha256 `3e675eb22366…`
- `building-register/seongnam-bundang-hasanun/title.json` sha256 `254a3198642e…`
- `building-register/seongnam-bundang-pangyo/title.json` sha256 `8f6b40c7faa4…`
- `building-register/seongnam-bundang-seogun/title.json` sha256 `61bea4116602…`
- `building-register/seongnam-bundang-unjung/title.json` sha256 `8d7de6655472…`
- `building-register/seongnam-sujeong-geumto/title.json` sha256 `63cbdd0cfe59…`
- `ngii-contour/blocks` sha256 `3338e76e38e8…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `3e26d900e696…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `fd190e04968b…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `fd460ca5ecb4…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `d950ce527b18…`
- `vworld/LT_C_SPBD.geojson` sha256 `6972c3344ed6…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `a340a60f1fba…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `ca382bb568f2…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `b6174d83db24…`
- `vworld/LT_L_SPRD.geojson` sha256 `6b5918000750…`
- `vworld/boundary.geojson` sha256 `b8bae8a0d9c8…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 1131동 (원자료에서 읽은 수 1224, 식별자 없음 0)
- 높이 근거: 건축물대장 986 · 대장 면적 대조 21 · 브이월드 높이 0 · 층수 기반 추정 76 · 1층 가정 48
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 1751, "polygons": 0, "width_source": 1751, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 31, "sidewalkPolygons": 4}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 40, "forest:갈색약건산림토양": 127, "forest:갈색적윤산림토양": 7, "forest:경작지": 12, "forest:기타": 11, "forest:제지": 57, "forest:주거지": 3, "parking": 0, "parks:grass_artificial": 21, "parks:grass_natural": 28, "parks:paved": 1, "parks:미집행": 11, "parks:칠하지 않음": 61}, "available": true, "areaInRegionM2": {"field": 9734, "forest_mixed": 3732126, "paved": 60964, "grass_natural": 56105, "grass_artificial": 363248}}
- 근경 타일 40개 (512 m), 지형 칸 102945개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 76동, 1층 가정 48동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 21동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
