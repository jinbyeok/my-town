# 제작 결과 보고 — seongnam-jungwon-hadaewon (41133109)

- 빌드: `be16e5e65be` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `e16e5e65beb64cae…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-dochon/title.json` sha256 `540bcec5579c…`
- `building-register/seongnam-jungwon-galhyeon/title.json` sha256 `96443b6aaeaa…`
- `building-register/seongnam-jungwon-hadaewon/title.json` sha256 `b5a0ed4447fe…`
- `building-register/seongnam-jungwon-jungang/title.json` sha256 `9e58bad93452…`
- `building-register/seongnam-jungwon-sangdaewon/title.json` sha256 `6225d1f7e647…`
- `building-register/seongnam-jungwon-seongnam/title.json` sha256 `b7ff636c0d29…`
- `building-register/seongnam-jungwon-yeosu/title.json` sha256 `f5d6ddf5a214…`
- `building-register/seongnam-sujeong-sinheung/title.json` sha256 `ece0e21abefa…`
- `building-register/seongnam-sujeong-sujin/title.json` sha256 `735783e9ef6b…`
- `ngii-contour/blocks` sha256 `208088bf599a…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `6bdfdd39b7ac…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `7ab8d2048e64…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `79fa4ba6bc1c…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `f41760dd771e…`
- `vworld/LT_C_SPBD.geojson` sha256 `257827e43673…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `aee3ed9ed31d…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `cc44e9355728…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `2d9d9736d3b9…`
- `vworld/LT_L_SPRD.geojson` sha256 `c64a52ba5629…`
- `vworld/boundary.geojson` sha256 `4d24249362cc…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 1003동 (원자료에서 읽은 수 6797, 식별자 없음 0)
- 높이 근거: 건축물대장 359 · 대장 면적 대조 41 · 브이월드 높이 0 · 층수 기반 추정 502 · 1층 가정 101
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 5806, "polygons": 0, "width_source": 5806, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 12, "sidewalkPolygons": 76}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 1, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 15, "forest:갈색약건산림토양": 55, "forest:경작지": 5, "forest:미숙토양": 1, "forest:사방지토양": 2, "forest:약침식토양": 5, "forest:제지": 25, "parking": 0, "parks:grass_artificial": 8, "parks:grass_natural": 1, "parks:paved": 1, "parks:미집행": 20, "parks:칠하지 않음": 3}, "available": true, "areaInRegionM2": {"field": 14735, "forest_mixed": 1006540, "grass_artificial": 4578}}
- 근경 타일 22개 (512 m), 지형 칸 36648개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 502동, 1층 가정 101동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 41동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
