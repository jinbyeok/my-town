# 제작 결과 보고 — seongnam-bundang-bundang (41135101)

- 빌드: `bfc9ba4b116` · 파이프라인 0.1.0 · 제작 지침 v0.1
- 원자료 기준일: 2026-12-02 · 입력 해시: `fc9ba4b11679ad36…`
- 판정: **기본 제작 완료 — 항공뷰·거리뷰 대조 전, 운영자 공개 승인 대기**

## 사용한 자료

- `ngii-contour/blocks` sha256 `14f0b975b509…`
- `vworld/LT_C_A3DRIVEWAYSECTION.geojson` sha256 `5cf924083ec2…`
- `vworld/LT_C_A4SUBSIDIARYSECTION.geojson` sha256 `26ae19f76630…`
- `vworld/LT_C_ADEMD_INFO.geojson` sha256 `0ef9030da18f…`
- `vworld/LT_C_SPBD.geojson` sha256 `ebae0e7ced13…`
- `vworld/LT_C_WKMSTRM.geojson` sha256 `eff03eb6e9d8…`
- `vworld/LT_L_N3A0020000.geojson` sha256 `0e1afa1da925…`
- `vworld/LT_L_SPRD.geojson` sha256 `d336e0c6e78f…`
- `vworld/boundary.geojson` sha256 `9e25ae9a92e6…`
- 표고: contour-laplace-v1: 1/5,000 등고선 조화 보간, 블록 2048 m · 섞는 폭 1024 m · 해상도 [4] m · 결측 표본 0

## 산출 요약

- 건물 851동 (원자료에서 읽은 수 3063, 식별자 없음 0)
- 높이 근거: 출처 0 · 층수 기반 추정 131 · 1층 가정 720
- 사용 필드: {"id": "bd_mgt_sn", "name": "buld_nm", "detail": "buld_nm_dc", "floors": "gro_flo_co", "height": null, "use": null, "road": "rd_nm", "sigungu": "sigungu", "main_no": "buld_no", "sub_no": null}
- 도로: {"widthField": "rvwd", "defaultWidthM": 6.0, "lines": 2226, "polygons": 0, "width_source": 2226, "width_default": 0, "centerlineLayer": "LT_L_N3A0020000", "carriagewayPolygons": 3, "sidewalkPolygons": 39}
- 하천: {"widthField": null, "defaultWidthM": 12.0, "lines": 0, "polygons": 2, "width_source": 0, "width_default": 0}
- 지표 피복: {"available": false, "note": "지표 피복 자료 없음 — 지면을 한 가지 색으로 그림"}
- 근경 타일 27개 (512 m), 지형 칸 52912개

## 대조와 남은 추정

- 항공뷰 대조: 미실시 (PR-05, 다음 단계)
- 거리뷰 대조: 미실시 (PR-06) — 보행 공개 대상 없음
- 추정: 도로 면: 차도구간 자료가 없는 곳은 도로 중심선 + 도로폭(없으면 기본값)으로 추정
- 추정: 하천 면: 하천망 선 + 기본 폭으로 추정
- 추정: 건물 높이: 층수 기반 추정 131동, 1층 가정 720동
- 추정: 지형: 1/5,000 등고선 사이를 조화 보간으로 추정 — 산꼭대기·골짜기 바닥은 가장 가까운 등고선 높이로 평평
