# 제작 결과 보고 — seongnam-jungwon-galhyeon (41133108)

- 빌드: `b4e94dacdc6` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `4e94dacdc649dc60…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `building-register/seongnam-jungwon-dochon/title.json` sha256 `540bcec5579c…`
- `building-register/seongnam-jungwon-galhyeon/title.json` sha256 `96443b6aaeaa…`
- `building-register/seongnam-jungwon-hadaewon/title.json` sha256 `b5a0ed4447fe…`
- `building-register/seongnam-jungwon-sangdaewon/title.json` sha256 `6225d1f7e647…`
- `ngii-contour/blocks` sha256 `edde72c705e4…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `2d8e084b3d68…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_A5PARKINGLOT.geojson` sha256 `ed778c73ea51…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `aa2976f98ea4…`
- `vworld/LT_C_FSDIFRSTS.geojson` sha256 `54ad98dd42aa…`
- `vworld/LT_C_SPBD.geojson` sha256 `a181e599cbf7…`
- `vworld/LT_C_UPISUQ153.geojson` sha256 `473421680ba9…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `986b7ec94b7f…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `0418d9de50ee…`
- `vworld/LT_L_SPRD.geojson` sha256 `c37c5d9ae418…`
- `vworld/boundary.geojson` sha256 `7af0f0ab3632…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 185동 (원자료에서 읽은 수 2034, 식별자 없음 0)
- 높이 근거: 건축물대장 65 · 대장 면적 대조 11 · 브이월드 높이 0 · 층수 기반 추정 80 · 1층 가정 29
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 2391, "polygons": 0, "width_source": 2391, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 6, "sidewalkPolygons": 0}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"algorithm": "vworld-landcover-v2", "source": "vworld", "nameFields": "lcl_nam,name", "features": {"forest:갈색건조산림토양": 42, "forest:갈색약건산림토양": 132, "forest:갈색적윤산림토양": 4, "forest:경작지": 18, "forest:미숙토양": 1, "forest:사방지토양": 1, "forest:약침식토양": 2, "forest:제지": 55, "parking": 0, "parks:grass_artificial": 5, "parks:grass_natural": 13, "parks:미집행": 13, "parks:칠하지 않음": 2}, "available": true, "areaInRegionM2": {"field": 55129, "forest_mixed": 3361719, "grass_artificial": 0}}
- 근경 타일 29개 (512 m), 지형 칸 69421개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 80동, 1층 가정 29동
- 추정: 건물 높이: 건축물대장 건물과 도형을 같은 필지의 건축면적 대조로 이음 11동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
- 추정: 지면 색: 토지피복지도 없이 브이월드 산림입지도(산림토양·경작지·과수원·전석지)·조성된 도시계획 공원·녹지·광장·주차면으로 칠함 — 산림입지도 조사 이후의 개발은 반영되지 않고, 숲은 임상 없이 한 색, 공원은 실제 피복과 다를 수 있으며 하천 둔치·나지는 구분하지 못함
