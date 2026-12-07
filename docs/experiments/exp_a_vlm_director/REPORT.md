# 실험 A: 협재 해변 VLM 비주얼 디렉터 5회전 결과

## 최종 판정: PASS (조건부 해석 필요)

실제 `yunreal_player --mcp` 로 5회전을 수동 개입 없이 완주했고 성공 기준을 통과했습니다. 다만 아래 한계를 함께 읽어야 합니다.

![R0(왼쪽) vs R5(오른쪽): hero, orbit_left](compare_hero_left.png)

### 눈으로 확인한 것 (R0·R5 원본 PNG)

- **나아진 점:** 얕은 바다가 파란색에서 청록·에메랄드로 분명하게 바뀌었습니다(hue 190° → 181°, 채도 0.67 → 0.79). 먼 바다의 물결 줄무늬가 줄었고 백사장이 약간 따뜻해졌습니다.
- **그대로인 점:** 하늘, 지형 형태, 소품 품질은 사실상 같습니다. 개선은 거의 물색에 한정됩니다.
- **나빠 보이는 점:** 파고·반사를 낮추면서 반복되는 caustics 다각형 무늬가 더 잘 보입니다. 점수는 이를 잡지 못합니다.

### 판정을 읽을 때의 한계

1. **점수 루브릭은 이 실험에서 직접 정한 것**이고 진단기가 같은 점수를 겨냥합니다. 레퍼런스 사진 대신 영역 색·휘도 수치 목표를 썼습니다.
2. **루브릭을 1회전 시험 실행 뒤에 보정했습니다.** 에메랄드 만점 색상 구간이 162~188° 였는데 육안으로 파란 190° 바다가 거의 만점이어서 160~180° 로 좁혔습니다. 보정 전 구간으로 같은 캡처를 계산하면 93.2 → 95.2(**+2.1**)로 +5 문턱에 못 미칩니다.
3. **노출 경고 0건은 R0 부터 0건**이라 이번 실험에서 변별력이 없었습니다.
4. **60 FPS 는 검증 레이어를 끈 인스턴스 기준**입니다(6뷰 최악 7.20ms). 검증 레이어를 켜면 CPU 프레임이 15~47ms 로 흔들려 60 FPS 를 넘기도 합니다. GPU 시간은 약 4ms 입니다.
5. 5회전 실행을 시작할 때 같은 PC 에서 다른 작업의 `ctest` 가 돌고 있었습니다.
6. 첫 공식 실행은 R2 에서 중단됐습니다. 원인은 디렉터의 rollback 검증이 엔티티 순서에 의존한 버그였고, 수정 후 처음부터 다시 실행했습니다. 겹치는 구간(R0~R1)의 점수는 두 실행이 같았습니다.

### 미해결 결함 Top 3 (분류별 정량 근거)

| 순위 | 분류 | 결함 | 정량 근거 |
| --- | --- | --- | --- |
| 1 | **MCP** | `render.capture_review_pack` 의 `camera_transform_pointer` 가 라이브 씬을 오염 | 호출 1회마다 엔티티 2개가 잘못 남음(`main_camera` 는 top_down 위치 [-470, 56.2, 150], `jeju_wind` 는 [0,-100,0] → 카메라 원위치). `camera_restored=true` 로 보고. 검증 ON/OFF 2회 모두 재현. 첫 시험 실행에서는 6뷰 중 hero·front·right 가 같은 화면 |
| 2 | **렌더러** | 수평선 가로줄과 반복 caustics 무늬 | hero 뷰 y=41~44(4px) 띠의 평균 G 가 위쪽 하늘보다 R0 34/255, R5 29/255 낮음. 패치 9개 필드로 제거되지 않음. 대기 항목 손실 2.32점 |
| 3 | **에셋** | 백사장·현무암 대비 부족, 저폴리 소품 | 백사장 영역 p95-p05 0.35 → 0.40(목표 0.50), 손실 1.90점. 해안 현무암은 작은 돌 몇 개뿐이라 후처리로 대비를 만들 수 없음 |

엔진 수정 제안(이번 작업에서는 엔진을 고치지 않음): 포즈 패치를 엔티티 id 로 지정하거나, 재구성 때 엔티티 순서를 보존해야 합니다.

### 실행 환경

- 엔진: YunReal `3b6df98`. 이 PC 에는 빌드된 플레이어가 없어, 사용자 체크아웃을 건드리지 않도록 로컬 클론(`%LOCALAPPDATA%/YunReal/engine-exp-a`)에서 `windows-msvc-release` 로 빌드했습니다. 매니페스트의 `engine_root`(`C:/Project/YunReal`)는 이 PC 에 없어 `--engine-root` 로 지정했습니다.
- RTX 3070 Laptop, Vulkan SDK 1.4.363.1, 프로파일 해상도 1600x900, 캡처 1280x720. 5회전 소요 약 20분.
- 원본 캡처·리포트·로그: `out/vlm_director/run2/` (git 제외, 이 워크트리에만 있음).

---

아래는 디렉터가 자동 생성한 리포트 원문입니다.

## 자동 리포트: 협재 해변 VLM 비주얼 디렉터 5회전 리포트

- 자동 판정(수치): **PASS**
- 진단 백엔드: `local-heuristic` · 출력 디렉터리: `out/vlm_director/run2`
- 목표 프롬프트: 제주 협재 해변의 맑은 날. 얕은 바다는 에메랄드빛(청록), 먼 곳까지 대기가 맑게 원근을 만들고, 밝은 백사장과 검은 현무암의 대비가 자연스럽다. AgX 톤에서 흰색이 날아가거나 암부가 뭉개지지 않으며 60 FPS를 유지한다.
- 측정 노이즈(R0 재촬영 점수 차) 0.056 → keep 최소 이득 0.30

### 성공/킬 기준

| 기준 | 결과 | 실측 |
| --- | --- | --- |
| 1. 5회전 완주·수동 개입 0·Vulkan 에러 0 | 통과 | 5회전, validation_errors 0, 오류 로그 0줄, 검증 레이어 로드 확인, player exit 0 |
| 2a. review_report 노출 경고 0 | 통과 | R0 0건 → 최종 0건 |
| 2b. 목표 점수 향상(≥5점, 시각 확인 별도) | 통과 | 88.57 → 94.63 (+6.06) |
| 2c. 60 FPS (frame_ms ≤ 16.67) | 통과 | 6뷰 중 최악: R0 8.77ms → 최종 7.20ms @ 1600x900, 검증 레이어 OFF (ON 에서는 34.28 → 16.91ms) |
| 3. 미해결 결함 Top 3 정량 분류 | 통과 | 아래 표 |

### 라운드 요약

| Round | 패치 | 점수 | 노출 경고 | frame_ms (FPS) | 판정 |
| --- | --- | --- | --- | --- | --- |
| R0 | (초기 상태) | 88.57 | 0 | 8.77 (114) | - |
| R1 | 청록 산란 강화 + 적색 흡수 증가<br>`WaterSurface.scatter_color` [0,0.2,0.26]→[0,0.42,0.34]<br>`WaterSurface.scatter_strength` 1→1.6<br>`WaterSurface.absorption_rgb` [0.45,0.07,0.02]→[0.63,0.056,0.032] | 88.58 → 92.07 | 0 → 0 | 6.57 → 6.66 (150) | **keep** |
| R2 | 볼류메트릭 안개·Mie 산란 감소<br>`PostProcessVolume.fog_density` 0.0032→0.00112<br>`SkyAtmosphere.mie_scattering` 0.000003996→0.0000023976 | 92.13 → 90.84 | 0 → 0 | 6.53 → 6.48 (154) | rollback (점수 이득 -1.29 < 0.30) |
| R3 | AgX 대비 증가 + GTAO 강화<br>`PostProcessVolume.tonemap_contrast` 1→1.12<br>`PostProcessVolume.gtao_intensity` 0.62→0.82 | 92.09 → 92.70 | 0 → 0 | 7.40 → 9.33 (107) | **keep** |
| R4 | 하늘 반사 약화로 물 본연색 노출<br>`WaterSurface.reflection_strength` 1→0.6<br>`WaterSurface.wave_height_m` 0.6→0.36 | 92.75 → 94.21 | 0 → 0 | 9.97 → 6.78 (148) | **keep** |
| R5 | 태양·화이트밸런스 색온도 보정<br>`DirectionalLight.color` [1,0.8,0.58]→[1,0.784,0.5452]<br>`PostProcessVolume.white_balance` [1,1,1]→[1.04,1,0.96] | 94.23 → 94.66 | 0 → 0 | 6.51 → 7.23 (138) | **keep** |

### R0 vs 최종 비교

| 지표 | R0 | 최종 |
| --- | --- | --- |
| 종합 점수 | 88.57 | 94.63 |
| · emerald_water (/30) | 24.40 | 29.39 |
| · tone (/25) | 25.00 | 24.47 |
| · aerial (/25) | 21.97 | 22.68 |
| · sand_basalt (/20) | 17.20 | 18.10 |
| 노출 경고 | 0 | 0 |
| 얕은 바다 hue(°) / 채도 | 190 / 0.67 | 181 / 0.79 |
| 휘도 중앙값 / p95 | 0.52 / 0.91 | 0.52 / 0.93 |
| 클리핑 / 암부(%) | 0.00 / 0.01 | 0.00 / 0.02 |
| 원경 채도 / 대비 | 0.16 / 0.64 | 0.19 / 0.58 |
| 백사장 휘도 / R-B | 0.54 / 0.12 | 0.55 / 0.18 |
| 최악 뷰 GPU / CPU ms (검증 OFF) | 4.04 / 8.77 | 4.06 / 7.20 |
| 최악 뷰 frame_ms (검증 ON) | 34.28 | 16.91 |

### 최종 누적 변경 (`final_patch.json`)

- `PostProcessVolume.gtao_intensity` 0.62→0.82
- `PostProcessVolume.tonemap_contrast` 1→1.12
- `PostProcessVolume.white_balance` [1,1,1]→[1.04,1,0.96]
- `DirectionalLight.color` [1,0.8,0.58]→[1,0.784,0.5452]
- `WaterSurface.wave_height_m` 0.6→0.36
- `WaterSurface.absorption_rgb` [0.45,0.07,0.02]→[0.63,0.056,0.032]
- `WaterSurface.scatter_color` [0,0.2,0.26]→[0,0.42,0.34]
- `WaterSurface.scatter_strength` 1→1.6
- `WaterSurface.reflection_strength` 1→0.6

### 캡처

- 전/후 대조 시트(왼쪽 R0, 오른쪽 최종, 위부터 hero, orbit_front, orbit_right, orbit_back, orbit_left, top_down): `out/vlm_director/run2/compare_R0_vs_final.png`
- hero: R0 `out/vlm_director/run2/R0/hero/lit.png` · 최종 `out/vlm_director/run2/R5_final/hero/lit.png`
- orbit_front: R0 `out/vlm_director/run2/R0/orbit_front/lit.png` · 최종 `out/vlm_director/run2/R5_final/orbit_front/lit.png`
- orbit_right: R0 `out/vlm_director/run2/R0/orbit_right/lit.png` · 최종 `out/vlm_director/run2/R5_final/orbit_right/lit.png`
- orbit_back: R0 `out/vlm_director/run2/R0/orbit_back/lit.png` · 최종 `out/vlm_director/run2/R5_final/orbit_back/lit.png`
- orbit_left: R0 `out/vlm_director/run2/R0/orbit_left/lit.png` · 최종 `out/vlm_director/run2/R5_final/orbit_left/lit.png`
- top_down: R0 `out/vlm_director/run2/R0/top_down/lit.png` · 최종 `out/vlm_director/run2/R5_final/top_down/lit.png`
- 라운드별 전/후: `out/vlm_director/run2/R<n>_before/`, `out/vlm_director/run2/R<n>_after/` (각 `review_report.json`, `frame_profile.json`)

### 미해결 결함 Top 3

| 순위 | 결함 | 분류 | 잃은 점수 | 정량 근거 | 원인 |
| --- | --- | --- | --- | --- | --- |
| 1 | 대기 원근이 뿌옇거나 하늘이 탁함 | 렌더러 | 2.32 | 하늘 B-R 0.20, 원경 채도 0.19, 원경 대비 0.58 | 동적 하늘·대기 원근·안개 합성 결과 |
| 2 | 백사장/현무암 대비·색이 부자연스러움 | 에셋 | 1.90 | 백사장 휘도 0.55(0.52~0.72), 온기 R-B 0.18(0.05~0.18), 대비 p95-p05 0.40(≥0.5) | 지형/히어로 패치 알베도와 현무암 소품 배치(후처리로는 대비를 만들 수 없음) |
| 3 | 얕은 바다가 에메랄드빛이 아님 | 렌더러 | 0.61 | 얕은 바다 hue 181°(목표 160~180), 채도 0.79(≥0.55), 휘도 중앙값 0.47 | 물 광학 파라미터(산란·흡수·반사)로 도달 가능한 색 범위의 한계 |

### MCP 결손(점수에 잡히지 않는 항목)

- **결함** render.capture_review_pack(camera_transform_pointer): 뷰마다 월드를 재구성하며 엔티티 순서가 바뀌는데 인덱스를 고정 → 다른 엔티티(jeju_wind)가 옮겨지고 카메라는 top_down 에 남은 채 camera_restored=true. 우회: 카메라를 직접 옮기고 뷰 1개씩 호출
- render.capture_review_pack 은 영역 마스크(깊이·ID AOV)를 주지 않아 디렉터가 높이맵 광선 행진으로 직접 분할(소품 가림 미반영)
- render.capture_review_pack/scene.patch 는 엔티티를 id 가 아닌 /entities/<index> 로만 지정
- 라이브 씬 문서를 읽는 전용 도구가 없어 빈 scene.patch([])로 조회(월드 재구성 발생)
- scene.patch 는 settings(environment_hdri 등)를 바꿀 수 없음
- render.profile_frame 은 마지막 1프레임 값만 반환, vram_used_mb 는 사용량이 아닌 전체 VRAM

### 재현

```powershell
node tools/vlm_director/director.mjs --engine-root <YunReal 루트>
```
