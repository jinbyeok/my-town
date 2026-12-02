# 제작 결과 보고 — seongnam-sujeong-geumto (41131116)

- 빌드: `bfa18d3c0cb` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `fa18d3c0cbb1951c…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-bundang-pangyo/title.json` sha256 `dad8fd9c3ce8…`
- `building-register/seongnam-bundang-sampyeong/title.json` sha256 `19ecece74a45…`
- `building-register/seongnam-bundang-unjung/title.json` sha256 `0d8a27b060fc…`
- `building-register/seongnam-sujeong-geumto/title.json` sha256 `59aaef94e9f7…`
- `building-register/seongnam-sujeong-godeung/title.json` sha256 `8231380bcf3b…`
- `building-register/seongnam-sujeong-sangjeok/title.json` sha256 `af5e525e8edf…`
- `building-register/seongnam-sujeong-siheung/title.json` sha256 `28b145d48405…`
- `ngii-contour/blocks` sha256 `2f62c4f1df4b…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `8ca56ad77768…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `9d07fa123e62…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `8ca0ebc34ee4…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `74df08d33739…`
- `vworld/LT_C_SPBD.geojson` sha256 `240b00eee347…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `a55c3796fb60…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `42481ccc662a…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `2758d61248ca…`
- `vworld/LT_L_SPRD.geojson` sha256 `baf0ad3ae783…`
- `vworld/boundary.geojson` sha256 `29fe53cb70ae…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 286동 (원자료에서 읽은 수 1331, 식별자 없음 0)
- 높이 근거: 건축물대장 90 · 대장 면적 대조 13 · 브이월드 높이 0 · 층수 기반 추정 143 · 1층 가정 40
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 2758, "polygons": 0, "width_source": 2758, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 61, "sidewalkPolygons": 172}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 55, "forest:갈색약건산림토양": 193, "forest:갈색적윤산림토양": 9, "forest:경작지": 20, "forest:기타": 11, "forest:사방지토양": 1, "forest:제지": 76, "forest:주거지": 2, "parking": 0, "parks:grass_artificial": 20, "parks:grass_natural": 13, "parks:paved": 5, "parks:미집행": 47, "parks:칠하지 않음": 33}, "available": true, "areaInRegionM2": {"field": 24840, "forest_mixed": 6506051, "paved": 94813, "grass_natural": 0, "grass_artificial": 3935}}
- 근경 타일 52개 (512 m), 지형 칸 137820개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 143동, 1층 가정 40동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 13동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
