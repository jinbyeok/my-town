# 제작 결과 보고 — seongnam-bundang-jeongja (41135103)

- 빌드: `b4abd25b6b4` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `4abd25b6b4b49225…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `ngii-contour/blocks` sha256 `4eab870a7c72…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `cdc6aa6143aa…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `7408caca67da…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `08c0fcdf994a…`
- `vworld/LT_C_SPBD.geojson` sha256 `9ec470781b24…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `787f52a6aac2…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `e3670936151f…`
- `vworld/LT_L_SPRD.geojson` sha256 `6a8edb3de9e2…`
- `vworld/boundary.geojson` sha256 `7065f58bd1ee…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 1597동 (원자료에서 읽은 수 3421, 식별자 없음 0)
- 높이 근거: 출처 0 · 층수 기반 추정 311 · 1층 가정 1286
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": "buld_se_cd", "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 3377, "polygons": 0, "width_source": 3377, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 18, "sidewalkPolygons": 69}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"available": false, "note": "지표 피복 자료 없음 — 지면을 한 가지 색으로 그림"}
- 근경 타일 34개 (512 m), 지형 칸 76705개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 311동, 1층 가정 1286동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
