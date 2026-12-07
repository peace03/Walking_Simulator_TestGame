# 실험 A 재실측: 협재 해변 VLM 비주얼 디렉터 5회전 (YunReal `0147455` Release)

## 최종 판정: KILL (60 FPS 항목)

새 엔진으로 확인하려던 기능은 모두 통과했습니다. 그러나 **60 FPS 를 넘는 CPU 프레임이 실제로 관측**돼, "60 FPS 미달은 실패로 보고" 기준에 따라 KILL 입니다.

| 항목 | 결과 | 근거 |
| --- | --- | --- |
| `capture_review_pack` 라이브 씬 불변 | 통과 | 2회 연속 호출 전/후 59개 엔티티 동일, `camera_restored=true` 가 실제 상태와 일치 (두 실행 모두) |
| 5회전 완주·수동 개입 0·Vulkan 에러 0 | 통과 | 두 실행 모두 validation_errors 0, 오류 로그 0줄 |
| `review_report.json` 노출 경고 0 | 통과 | 두 실행의 모든 촬영에서 0건 |
| `scene.save` | 통과 | 저장·재로드 59/59 엔티티 불일치 0, 원본 씬 SHA-256 불변 |
| 점수 +5 이상 | 실행 1 실패 / 실행 2 통과 | +3.57 / +7.66 |
| 60 FPS (frame_ms ≤ 16.67) | **실패** | 실행 1 최악 49.77ms, 실행 2 최악 10.30ms, 반복 측정 1200개 중 10개 초과 |

중앙값 기준 성능은 여유가 큽니다(CPU p50 7.3ms, GPU p50 3.8ms). 판정 기준을 "지속 성능(p95)" 으로 정한다면 결과는 조건부 PASS 가 되지만, 그 기준 변경은 오너 결정이라 적용하지 않았습니다.

![R0(왼쪽) vs R5(오른쪽): hero, orbit_left — 실행 2](compare_hero_left.png)

### 60 FPS 초과의 재현 근거

같은 코드·같은 기준으로 두 번 실행했습니다. 점수는 재현됐고(R1 적용 후 두 번 모두 92.83) 갈린 것은 프레임 시간뿐입니다.

- 실행 1: 패치가 없는 `R0_repeat`/orbit_left 가 CPU 49.77ms(직전 R0 는 10.26ms), `R1_after`/orbit_back 이 25.88ms. 이 때문에 점수 +3.15 였던 R1 이 rollback 됐고 최종 +3.57 로 점수 기준도 미달했습니다.
- 반복 측정(검증 레이어 OFF, 1600x900, 6뷰 × 50회 × 2패스, R0 과 최종 씬 교차):

| 씬 | n | CPU p50 / p95 / p99 / max (ms) | GPU p50 / max (ms) | 16.67ms 초과 |
| --- | --- | --- | --- | --- |
| R0 | 600 | 7.24 / 9.63 / 21.35 / 66.38 | 3.77 / 8.24 | 7 |
| 최종 | 600 | 7.28 / 9.15 / 10.98 / 65.32 | 3.79 / 4.17 | 3 |

초과는 간헐적인 CPU 히치이고 패치와 무관합니다(패치 없는 R0 에서 더 많음). **원인은 확인하지 못했습니다.** 5초 간격 부하 기록에서 전체 CPU 는 36% 이하였고 플레이어 외에 Orca·Unity 등이 떠 있었습니다. 엔진 내부 히치인지 호스트 간섭인지 가르려면 다른 앱을 닫은 상태의 프레임 단위 트레이스가 필요합니다.

실행 1 라운드 요약(참고):

| Round | 패치 | 점수 | 노출 경고 | frame_ms (FPS) | 판정 |
| --- | --- | --- | --- | --- | --- |
| R0 | (초기 상태) | 89.72 | 0 | 10.26 (97) | - |
| R1 | 청록 산란 강화 + 적색 흡수 증가<br>`WaterSurface.scatter_color` [0,0.2,0.26]→[0,0.42,0.34]<br>`WaterSurface.scatter_strength` 1→1.6<br>`WaterSurface.absorption_rgb` [0.45,0.07,0.02]→[0.63,0.056,0.032] | 89.68 → 92.83 | 0 → 0 | 12.01 → 25.88 (39) | rollback (frame_ms 25.88 > 16.67) |
| R2 | 볼류메트릭 안개·Mie 산란 감소<br>`PostProcessVolume.fog_density` 0.0032→0.00112<br>`SkyAtmosphere.mie_scattering` 0.000003996→0.0000023976 | 89.66 → 89.92 | 0 → 0 | 11.65 → 8.89 (112) | rollback (점수 이득 0.26 < 0.30) |
| R3 | AgX 대비 증가 + GTAO 강화<br>`PostProcessVolume.tonemap_contrast` 1→1.12<br>`PostProcessVolume.gtao_intensity` 0.62→0.82 | 89.72 → 91.75 | 0 → 0 | 9.59 → 6.64 (151) | **keep** |
| R4 | 하늘 반사 약화로 물 본연색 노출<br>`WaterSurface.reflection_strength` 1→0.6<br>`WaterSurface.wave_height_m` 0.6→0.36 | 91.74 → 92.41 | 0 → 0 | 6.53 → 6.79 (147) | **keep** |
| R5 | 산란 세기 추가 증가<br>`WaterSurface.scatter_strength` 1→1.5 | 92.39 → 93.22 | 0 → 0 | 7.12 → 7.78 (128) | **keep** |

### 근거리 그림자(CSM) 효과: 육안으로 구분되지 않음

같은 엔진·같은 씬에서 `DirectionalLight.shadow_max_distance` 만 바꿔 비교했습니다. 250 은 이전 분할(10/30/90/250m), 120 은 새 기본값(약 5/14/43/120m)입니다.

- 1920x1080 눈높이 2곳과 hero 를 3배까지 확대해 봐도 그림자 경계가 사실상 같습니다.
- 경계 선명도(휘도 기울기 p99, 250 → 120): 39.9 → 40.8, 23.2 → 22.8, 61.8 → 58.0. 일관된 향상이 없습니다.
- 전체 화면 변화 픽셀 3.7~16% 는 같은 씬 재촬영 노이즈(8.2~11.5%, 주로 물)와 같은 수준이라 개선 근거가 아닙니다.
- 그림자 GPU 시간 합: 눈높이 1.78 → 1.67ms, 1.18 → 1.47ms (일관된 방향 없음).

근거리 그림자는 두 설정 모두 부드럽게 번집니다. 분할 거리보다 필터 폭이 지배하는 것으로 **추정**하며 확인하지는 않았습니다. 산출물: `out/vlm_director/csm_ab/`.

### R0 vs R5 육안 비교 (실행 2, 6뷰)

- **나아진 점:** 얕은 바다가 파랑에서 청록으로 분명히 바뀌었고(hue 190° → 181°, 채도 0.68 → 0.83) 근경의 물결 줄무늬가 줄었습니다.
- **그대로인 점:** 하늘, 지형, 소품, 그림자 형태는 사실상 같습니다.
- **나빠 보이는 점:** 파고·반사를 낮춰 반복 caustics 다각형이 계속 두드러지고, 먼 바다까지 청록이 번져 수면이 평평하고 단색에 가깝게 보입니다. 점수는 이를 잡지 못합니다.
- 이전 리포트(`3b6df98`)의 비교 이미지와 견줘도 구도·소품·그림자의 눈에 띄는 차이는 없습니다.

### 미해결 결함 Top 3

| 순위 | 분류 | 결함 | 정량 근거 |
| --- | --- | --- | --- |
| 1 | **렌더러** | 수평선 가로줄, 반복 caustics, 간헐 CPU 히치 | hero y=41~44 평균 G 가 위쪽 하늘보다 R0 31.1/255, R5 27.5/255 낮음. 히치 10/1200 프레임(최대 66ms) |
| 2 | **에셋** | 백사장·현무암 대비 부족, 눈높이에서 검게 뭉친 잎 카드 | 백사장 휘도 0.51(목표 0.52~0.72), p95-p05 0.43(목표 0.50), 손실 1.66점. 잎 카드는 눈높이 캡처 육안 확인(미계량) |
| 3 | **MCP** | 프레임 측정·저장 도구의 제약 | `profile_frame` 은 1프레임 값만 주고 카메라 인자가 없음. `scene.save` 는 `out/` 저장을 거부(`Path is outside the allowed roots`)하고 저장본의 스크립트 경로 49/49 가 절대 경로 |

이전 1순위였던 `capture_review_pack` 라이브 씬 오염은 **해결**됐습니다.

### 해석할 때의 한계

- 점수 루브릭은 이 실험에서 직접 정했고, 이전 실험의 시험 실행 뒤 에메랄드 색상 구간을 좁게 보정한 것입니다. 진단기도 같은 점수를 겨냥합니다.
- 노출 경고는 R0 부터 0건이라 변별력이 없습니다.
- 60 FPS 판정은 검증 레이어를 끈 인스턴스 기준입니다. 켠 인스턴스는 프레임이 수십~수백 ms 까지 흔들립니다.

### 실행 환경

- YunReal main `0147455`, `build/windows-msvc-release` 플레이어(엔진 저장소는 수정하지 않음).
- RTX 3070 Laptop, Vulkan SDK 1.4.363.1, 프로파일 1600x900, 캡처 1280x720.
- 원본 산출물(git 제외, 이 워크트리에만 있음): `out/vlm_director/remeasure_0147455/`(실행 1), `remeasure_0147455_run2/`(실행 2).

---

아래는 실행 2 에서 디렉터가 자동 생성한 리포트 원문입니다. 자동 판정은 그 실행 한 번의 수치이며, 최종 판정은 위를 따릅니다.

## 자동 리포트: 협재 해변 VLM 비주얼 디렉터 5회전 리포트

- 자동 판정(수치): **PASS**
- 진단 백엔드: `local-heuristic` · 출력 디렉터리: `out/vlm_director/remeasure_0147455_run2`
- 목표 프롬프트: 제주 협재 해변의 맑은 날. 얕은 바다는 에메랄드빛(청록), 먼 곳까지 대기가 맑게 원근을 만들고, 밝은 백사장과 검은 현무암의 대비가 자연스럽다. AgX 톤에서 흰색이 날아가거나 암부가 뭉개지지 않으며 60 FPS를 유지한다.
- 측정 노이즈(R0 재촬영 점수 차) 0.048 → keep 최소 이득 0.30

### 성공/킬 기준

| 기준 | 결과 | 실측 |
| --- | --- | --- |
| 1. 5회전 완주·수동 개입 0·Vulkan 에러 0 | 통과 | 5회전, validation_errors 0, 오류 로그 0줄, 검증 레이어 로드 확인, player exit 0 |
| 0. review pack 2회 연속 호출 라이브 씬 불변 | 통과 | invariance.json |
| 2a. 모든 촬영의 review_report 노출 경고 0 | 통과 | R0 0건 → 최종 0건, 전체 최대 0건 |
| 2b. 목표 점수 향상(≥5점, 시각 확인 별도) | 통과 | 89.72 → 97.38 (+7.66) |
| 2c. 60 FPS (frame_ms ≤ 16.67) | 통과 | 전체 촬영 최악 10.30ms · 6뷰 중 최악: R0 8.66ms → 최종 6.78ms @ 1600x900, 검증 레이어 OFF (ON 에서는 15.87 → 22.40ms) |
| 2d. scene.save 저장·재로드 일치·원본 불변 | 통과 | scene_save.json |
| 3. 미해결 결함 Top 3 정량 분류 | 통과 | 아래 표 |

### review pack 2회 연속 호출 불변성

| 호출 | camera_entity | camera_applied | camera_restored | 변경된 엔티티 | main_camera 전→후 | jeju_wind 전→후 | 서로 다른 뷰 이미지 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | main_camera | true | true | 없음 | [-478,3.8217,178]→[-478,3.8217,178] | [0,-100,0]→[0,-100,0] | 6/6 |
| 2 | main_camera | true | true | 없음 | [-478,3.8217,178]→[-478,3.8217,178] | [0,-100,0]→[0,-100,0] | 6/6 |

### scene.save

- 저장·재로드 검증 통과: `out/vlm_director/remeasure_0147455_run2/final_scene.yun.scene.json`, 엔티티 59/59, 재로드 불일치 0개, 원본 씬 파일 불변

### 라운드 요약

| Round | 패치 | 점수 | 노출 경고 | frame_ms (FPS) | 판정 |
| --- | --- | --- | --- | --- | --- |
| R0 | (초기 상태) | 89.72 | 0 | 8.66 (115) | - |
| R1 | 청록 산란 강화 + 적색 흡수 증가<br>`WaterSurface.scatter_color` [0,0.2,0.26]→[0,0.42,0.34]<br>`WaterSurface.scatter_strength` 1→1.6<br>`WaterSurface.absorption_rgb` [0.45,0.07,0.02]→[0.63,0.056,0.032] | 89.68 → 92.83 | 0 → 0 | 6.53 → 7.83 (128) | **keep** |
| R2 | AgX 대비 증가 + GTAO 강화<br>`PostProcessVolume.tonemap_contrast` 1→1.12<br>`PostProcessVolume.gtao_intensity` 0.62→0.82 | 92.75 → 95.02 | 0 → 0 | 7.60 → 7.82 (128) | **keep** |
| R3 | 하늘 반사 약화로 물 본연색 노출<br>`WaterSurface.reflection_strength` 1→0.6<br>`WaterSurface.wave_height_m` 0.6→0.36 | 95.07 → 96.13 | 0 → 0 | 8.59 → 7.04 (142) | **keep** |
| R4 | 산란 세기 추가 증가<br>`WaterSurface.scatter_strength` 1.6→2.4 | 96.11 → 97.33 | 0 → 0 | 8.68 → 6.87 (146) | **keep** |
| R5 | 태양·화이트밸런스 색온도 보정<br>`DirectionalLight.color` [1,0.8,0.58]→[1,0.784,0.5452]<br>`PostProcessVolume.white_balance` [1,1,1]→[1.04,1,0.96] | 97.30 → 97.18 | 0 → 0 | 10.30 → 6.79 (147) | rollback (점수 이득 -0.12 < 0.30) |

### R0 vs 최종 비교

| 지표 | R0 | 최종 |
| --- | --- | --- |
| 종합 점수 | 89.72 | 97.38 |
| · emerald_water (/30) | 24.37 | 29.40 |
| · tone (/25) | 25.00 | 25.00 |
| · aerial (/25) | 22.43 | 24.63 |
| · sand_basalt (/20) | 17.92 | 18.34 |
| 노출 경고 | 0 | 0 |
| 얕은 바다 hue(°) / 채도 | 190 / 0.68 | 181 / 0.83 |
| 휘도 중앙값 / p95 | 0.50 / 0.89 | 0.51 / 0.90 |
| 클리핑 / 암부(%) | 0.00 / 0.01 | 0.00 / 0.02 |
| 원경 채도 / 대비 | 0.16 / 0.64 | 0.20 / 0.58 |
| 백사장 휘도 / R-B | 0.51 / 0.12 | 0.51 / 0.14 |
| 최악 뷰 GPU / CPU ms (검증 OFF) | 3.94 / 8.66 | 3.99 / 6.78 |
| 최악 뷰 frame_ms (검증 ON) | 15.87 | 22.40 |

#### 최종 누적 변경 (`final_patch.json`)

- `PostProcessVolume.gtao_intensity` 0.62→0.82
- `PostProcessVolume.tonemap_contrast` 1→1.12
- `WaterSurface.wave_height_m` 0.6→0.36
- `WaterSurface.absorption_rgb` [0.45,0.07,0.02]→[0.63,0.056,0.032]
- `WaterSurface.scatter_color` [0,0.2,0.26]→[0,0.42,0.34]
- `WaterSurface.scatter_strength` 1→2.4
- `WaterSurface.reflection_strength` 1→0.6

### 캡처

- 전/후 대조 시트(왼쪽 R0, 오른쪽 최종, 위부터 hero, orbit_front, orbit_right, orbit_back, orbit_left, top_down): `out/vlm_director/remeasure_0147455_run2/compare_R0_vs_final.png`
- hero: R0 `out/vlm_director/remeasure_0147455_run2/R0/hero/lit.png` · 최종 `out/vlm_director/remeasure_0147455_run2/R5_final/hero/lit.png`
- orbit_front: R0 `out/vlm_director/remeasure_0147455_run2/R0/orbit_front/lit.png` · 최종 `out/vlm_director/remeasure_0147455_run2/R5_final/orbit_front/lit.png`
- orbit_right: R0 `out/vlm_director/remeasure_0147455_run2/R0/orbit_right/lit.png` · 최종 `out/vlm_director/remeasure_0147455_run2/R5_final/orbit_right/lit.png`
- orbit_back: R0 `out/vlm_director/remeasure_0147455_run2/R0/orbit_back/lit.png` · 최종 `out/vlm_director/remeasure_0147455_run2/R5_final/orbit_back/lit.png`
- orbit_left: R0 `out/vlm_director/remeasure_0147455_run2/R0/orbit_left/lit.png` · 최종 `out/vlm_director/remeasure_0147455_run2/R5_final/orbit_left/lit.png`
- top_down: R0 `out/vlm_director/remeasure_0147455_run2/R0/top_down/lit.png` · 최종 `out/vlm_director/remeasure_0147455_run2/R5_final/top_down/lit.png`
- 라운드별 전/후: `out/vlm_director/remeasure_0147455_run2/R<n>_before/`, `out/vlm_director/remeasure_0147455_run2/R<n>_after/` (각 `review_report.json`, `frame_profile.json`)

### 미해결 결함 Top 3

| 순위 | 결함 | 분류 | 잃은 점수 | 정량 근거 | 원인 |
| --- | --- | --- | --- | --- | --- |
| 1 | 백사장/현무암 대비·색이 부자연스러움 | 에셋 | 1.66 | 백사장 휘도 0.51(0.52~0.72), 온기 R-B 0.14(0.05~0.18), 대비 p95-p05 0.43(≥0.5) | 지형/히어로 패치 알베도와 현무암 소품 배치(후처리로는 대비를 만들 수 없음) |
| 2 | 얕은 바다가 에메랄드빛이 아님 | 렌더러 | 0.60 | 얕은 바다 hue 181°(목표 160~180), 채도 0.83(≥0.55), 휘도 중앙값 0.48 | 물 광학 파라미터(산란·흡수·반사)로 도달 가능한 색 범위의 한계 |
| 3 | 대기 원근이 뿌옇거나 하늘이 탁함 | 렌더러 | 0.37 | 하늘 B-R 0.25, 원경 채도 0.20, 원경 대비 0.58 | 동적 하늘·대기 원근·안개 합성 결과 |

#### MCP 결손(점수에 잡히지 않는 항목)

- render.capture_review_pack 은 영역 마스크(깊이·ID AOV)를 주지 않아 디렉터가 높이맵 광선 행진으로 직접 분할(소품 가림 미반영)
- render.profile_frame 은 카메라 인자가 없어 뷰별 프로파일은 scene.patch 로 카메라를 옮겨 측정
- scene.patch 는 엔티티를 id 가 아닌 /entities/<index> 로만 지정
- scene.save 는 엔진 작업 디렉터리·로드된 씬 폴더에만 저장(out/ 직접 저장 불가)하고, ScriptComponent.module_path 를 절대 경로로 기록
- scene.patch 는 settings(environment_hdri 등)를 바꿀 수 없음
- render.profile_frame 은 마지막 1프레임 값만 반환, vram_used_mb 는 사용량이 아닌 전체 VRAM

### 재현

```powershell
node tools/vlm_director/director.mjs --engine-root <YunReal 루트>
```
