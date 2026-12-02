# 제작 결과 보고 — seongnam-bundang-dongwon (41135113)

- 빌드: `b8cdc05d20f` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `8cdc05d20ff09139…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `ngii-contour/blocks` sha256 `a719017f385d…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `580ec49dc7b7…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `391af159083f…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `192eec065835…`
- `vworld/LT_C_SPBD.geojson` sha256 `b32eddc9f491…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `0050b22d7aff…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `8a7dfc358b4a…`
- `vworld/LT_L_SPRD.geojson` sha256 `f9830682d71a…`
- `vworld/boundary.geojson` sha256 `cf0ae894f18c…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 176동 (원자료에서 읽은 수 1187, 식별자 없음 0)
- 높이 근거: 출처 0 · 층수 기반 추정 44 · 1층 가정 132
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 1680, "polygons": 0, "width_source": 1680, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 20, "sidewalkPolygons": 12}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"available": false, "note": "지표 피복 자료 없음 — 지면을 한 가지 색으로 그림"}
- 근경 타일 21개 (512 m), 지형 칸 39793개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 44동, 1층 가정 132동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
