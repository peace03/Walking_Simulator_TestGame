# 먼바다 FFT 옵션 JejuOlle 전후 비교 (엔진 3f7ef76)

장면 파일(`scenes/main.yun.scene.json`)은 바꾸지 않았다. 바다 엔티티 `jeju_ocean`(기본 `wave_mode: gerstner`, 바람 필드 없음)에
`capture_views.mjs --water <json>` 이 필드를 덮어써 임시 장면으로 같은 시점·해상도(1920x1080, 32프레임)에서 캡처했다.

| 이름 | 설정 |
|---|---|
| before | 장면 그대로 (Gerstner) |
| fftbase | `water_fft_base.json`: `wave_mode: fft` 만 |
| after | `water_open_sea.json`: fft + `wave_spectrum: jonswap`, `fetch_km: 120`, `detiling: 1`, `shallow_depth_m: 3` |

시점(월드 좌표 고정, `tools/capture_views.mjs` WATER_VIEWS): `hyeopjae_edge`(해변 눈높이), `hyeopjae_bay`(경계 위 내려다보기),
`sea_horizon`(수평선 쪽, 화면 대부분이 육지라 바다 비교에는 약함), `sea_aerial`(45 m 상공에서 넓은 바다, 신규).

## 전후 이미지 (`shots/<시점>_<before|fftbase|after>.jpg`, JPEG q85)

- `shots/sea_aerial_before.jpg` / `_after.jpg`: before 는 수평선 쪽으로 가로 줄무늬가 규칙적으로 반복(타일링)되고, after 는 불규칙한 잔물결로 풀려 자연스럽다. 가장 큰 차이.
- `shots/hyeopjae_edge_before.jpg` / `_after.jpg`: before 는 큼직한 부드러운 너울, after 는 잔파도가 많고 해안선 쪽 포말이 약간 줄며 수평선에 바다 질감이 생긴다.
- 해안 경계(구운 포말 -> 동적 포말) 이음매는 모든 시점에서 눈에 띄는 단절 없음.
- 픽셀 차이(over_threshold 비율): bay 24%(fft만)/25%(after), aerial 34%/39%. fftbase 와 after 의 차이는 파장·파고 분포(jonswap 해상 상태).

## 성능 (render.profile_frame 300프레임 x 시점당 3라운드 번갈아, `--no-validation`, RTX 3070 Laptop, 배경 GPU 0%)

| 시점 | before p95 (ms) | after p95 (ms) | before GPU (ms) | after GPU (ms) |
|---|---|---|---|---|
| hyeopjae_edge | 13.78 | 8.20 | 3.15 | 3.69 |
| hyeopjae_bay | 12.55 | 8.07 | 3.97 | 4.35 |
| sea_horizon | 10.99 | 7.69 | 3.31 | 3.83 |
| sea_aerial | 9.20 | 7.47 | 3.33 | 4.15 |
| 전체 p95 중앙값 | 7.70 | 6.55 | | |

- 전 시점 p95 ≤ 16.67 ms 충족. 이 표의 before p95 는 첫 라운드 로드 직후 hitch(최대 57 ms)에 오염돼 after 보다 높게 나왔다. 실질 차이는 GPU 시간이 더 정확하다: after 가 시점당 약 +0.4~0.8 ms.
- 수면 패스: before `pbr_water` 0.14 ms -> after `pbr_water` 0.26 ms + `pbr_water_fft_*` 4개 합 약 0.12 ms.
- 검증 레이어 켠 캡처 3회: Vulkan 오류 0, 재질 경고 0. perf 인스턴스도 0/0.
- 프로파일 해상도는 플레이어 기본(엔진 REPORT §5 와 같은 조건, 1080p로 알려짐)이며 이번 실행에서 로그로 직접 확인하지는 못했다.

## 판단

- 적용 후보: **after 조합 전체(jonswap, fetch_km 120, detiling 1, shallow_depth_m 3)**. 비용 +0.4~0.8 ms GPU 로 예산 한참 안(p95 8 ms 대), 타일링 줄무늬 제거가 눈에 띈다.
- 파고를 장면 값으로 유지하고 싶으면 `wave_spectrum` 을 빼고 `detiling`·`shallow_depth_m` 만 쓰는 선택지(엔진 REPORT §6.3)가 있으나 이번엔 비교하지 않았다.
- 게임 장면 적용 여부는 오너 판단. 적용 시 `scenes/main.yun.scene.json` 의 `jeju_ocean` WaterSurface 에 `water_open_sea.json` 필드를 넣으면 된다.

## 문제점·한계

- `sea_horizon` 은 육지가 화면 대부분이라 바다 비교용으로는 약하다(추가 시점 중 `sea_aerial` 이 유효).
- 바람이 없는 장면 값 위에 jonswap 을 얹어 엔진 기본 바람을 쓴다. 파고·방향이 의도와 다르면 `wind_speed_mps`·`wind_dir_deg` 조정 필요(미시험).
- p95 가 로드 직후 hitch 에 민감해 before 값이 흔들렸다. 정밀 비교는 GPU 시간 기준.
- 위 수치는 3라운드 1회 측정. 재현: `node tools/capture_views.mjs --out out/fft/after --water docs/experiments/fft_ocean_jejuolle/water_open_sea.json --only hyeopjae_edge,hyeopjae_bay,sea_horizon,sea_aerial --width 1920 --height 1080 --frames 32 --perf 300 --rounds 3 --perf-variants scene,water`
