# 서드파티 에셋 — assets/terrain/layers/

지형 레이어 8종(`L0`~`L7`)은 아래 Poly Haven 텍스처의 2K JPG(Diffuse, nor_dx, ARM, Displacement)를
`tools/gen_terrain_assets.py`가 색 보정·밝기 얼룩 완화·채널 변환한 파생물이다.
하이트맵·스플랫·매크로 알베도는 이 저장소의 수식으로 만든 것이라 서드파티가 아니다.

- 라이선스: **CC0** (Poly Haven 라이선스 페이지 https://polyhaven.com/license — "Our assets are all licensed as CC0",
  저작자 표기 불필요, 상업 이용 가능).
- 각 에셋 페이지에 표시된 라이선스 "CC0"를 2026-12-04에 직접 확인했다.
- API 이용 약관(https://github.com/Poly-Haven/Public-API/blob/master/ToS.md)은 라이브 API 접근에만 적용되고,
  내려받은 CC0 에셋에는 표기 의무가 없다고 적혀 있다(2.5절). 2026-12-04 확인.
- 원본 파일은 저장소에 넣지 않는다. 생성기가 `out/terrain_src/`로 내려받고 md5를 확인한다.

| 슬롯 | 파일 접두사 | 에셋 이름 | URL | 작가(페이지 표기) | 라이선스 | 확인 날짜 |
|---|---|---|---|---|---|---|
| L0 | `L0_grass` | Leafy Grass | https://polyhaven.com/a/leafy_grass | Charlotte Baglioni | CC0 | 2026-12-04 |
| L1 | `L1_eulalia` | Withered Grass | https://polyhaven.com/a/withered_grass | Charlotte Baglioni | CC0 | 2026-12-04 |
| L2 | `L2_forest` | Forest Leaves 02 | https://polyhaven.com/a/forest_leaves_02 | Rob Tuytel | CC0 | 2026-12-04 |
| L3 | `L3_scoria` | Red Laterite Soil Stones | https://polyhaven.com/a/red_laterite_soil_stones | Amal Kumar | CC0 | 2026-12-04 |
| L4 | `L4_sand` | Dense Sand | https://polyhaven.com/a/dense_sand | Dimitrios Savva | CC0 | 2026-12-04 |
| L5 | `L5_basalt` | Seaside Rock | https://polyhaven.com/a/seaside_rock | Dimitrios Savva | CC0 | 2026-12-04 |
| L6 | `L6_cliff` | Quarry Wall | https://polyhaven.com/a/quarry_wall | Dimitrios Savva | CC0 | 2026-12-04 |
| L7 | `L7_shore_gravel` | Low Tide Rocks | https://polyhaven.com/a/low_tide_rocks | Dimitrios Savva | CC0 | 2026-12-04 |
