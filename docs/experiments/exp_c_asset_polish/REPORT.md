# 실험 C: 제주 에셋 시각 결함 마감 — 돌하르방·초가집

> `node tools/asset_factory/run.mjs --engine-root <YunReal>` 가 자동 생성한 리포트. '육안 판정' 이후만 `tools/asset_factory/review_notes.md` (에이전트가 원본 PNG 를 보고 쓴 글)를 붙인 것이다. 'B' 는 커밋 `2f4fb14` 의 소스로 같은 실행에서 다시 만든 에셋이다.

엔진 `fd307a8` (추적 파일 변경 0) Release, Vulkan SDK 1.4.363.1, 실행 20261208T053812 UTC, 전체 소요 1642초.

## 기계 판정

| 기준 | 결과 | 실측 |
| --- | --- | --- |
| 재질 슬롯 반영, `--headless` 재질 경고 0 | 통과 | 슬롯 프로브 33/33, 경고 0건, 음성 대조군(없는 텍스처) 1건 |
| 검정 emissive 제거(VRAM 절감) | 통과 | 추정 213.3 → 176.0 MiB (-37.3) |
| 눈 근접의 뚫린 픽셀 0 | 통과 | 얼굴 영역에서 뒤 배경이 비친 픽셀 B 26 → C 0 |
| 60 FPS (전체 p95 ≤ 16.67ms) | 통과 | C 16.6ms 초과 5/1080 (0.5%, 5% 이하면 전체 p95 ≤ 16.6ms), 시점별 p95 최댓값 17.93ms |
| (보조) 모든 시점의 p95 ≤ 16.67ms | **실패** | 최악 시점 C 17.93ms, B 32.79ms |
| Vulkan 에러 0 | 통과 | validation_errors B 0 / C 0, 오류 로그 0줄, 검증 레이어 로드 True |

## 스펙 B → C

| 에셋 | 배치 수 | 삼각형/개 B → C |
| --- | --- | --- |
| `hareubang_0` | 7 | 103,712 → 103,488 |
| `house_0` | 5 | 127,124 → 158,799 |
| `house_1` | 4 | 138,484 → 167,270 |
| 합계(씬) | | 1,915,540 → 2,187,491 |

텍스처 메모리는 엔진이 재질 텍스처를 RGBA8 비압축 + 전체 mip 으로 올리는 것(`runtime_renderer.cpp` `create_texture_mips`)을 근거로 고유 파일마다 계산한 **추정치**다(VRAM 실측 아님).

| 재질 | 슬롯 수 | 슬롯 프로브 (albedo = 화면 점유, normal·MR·emissive = 점유 중 변한 비율, occlusion = 휘도 변화) |
| --- | --- | --- |
| hareubang | 4 | albedo 15.6%, normal 98.1%, MR 98.3%, occlusion -65.7 |
| choga_stone | 4 | albedo 6.9%, normal 99.7%, MR 99.3%, occlusion -68.7 |
| choga_stone_damp | 4 | albedo 0.9%, normal 95.8%, MR 94.8%, occlusion -40.9 |
| choga_gap | 4 | albedo 7.3%, normal 99.7%, MR 99.4%, occlusion -29.9 |
| choga_thatch | 4 | albedo 20.2%, normal 99.8%, MR 99.8%, occlusion -95.0 |
| choga_wood | 4 | albedo 13.5%, normal 99.9%, MR 99.7%, occlusion -72.6 |
| choga_rope | 4 | albedo 1.9%, normal 98.1%, MR 97.6%, occlusion -68.5 |
| choga_hanji | 5 | albedo 1.6%, normal 98.8%, MR 97.1%, emissive 97.1%, occlusion -27.1 |

## 프레임 (검증 레이어 OFF, 1600x900, 18시점 × 30프레임 × 2회, B/C 교차)

`render.profile_frame` 다중 프레임은 묶음별 p50/p95/max/초과 수만 돌려주고 원시 표본이 없다. 그래서 p50 은 묶음 p50 의 중앙값, p95 는 묶음 p95 의 중앙값과 **상한**(전체 표본의 p95 는 이 값을 넘을 수 없다)이다. 프레임 시간은 파이프라인 연속 프레임의 벽시계 시간이라 실험 B 리포트의 값(1프레임 max(cpu,gpu))과 직접 비교할 수 없다. B/C 는 같은 방식으로 같은 실행에서 쟀다.

| | n | p50 | p95 (중앙값 / 상한) | max | 16.6ms 초과 | FPS (p50 / p95 상한) | GPU p50 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| B | 1080 | 11.17 | 13.89 / 32.79 | 38.46 | 101 | 89 / 30 | 4.73 |
| C | 1080 | 11.28 | 13.56 / 17.93 | 17.95 | 5 | 89 / 56 | 4.93 |

C 에서 p95 가 큰 시점: `eye/choga_front` 17.93ms (GPU 4.84), `choga/orbit_left` 16.45ms (GPU 5.34), `choga/hero` 15.42ms (GPU 5.05).

GPU 패스 중앙값(ms), 큰 순:

| 패스 | B | C |
| --- | --- | --- |
| pbr_gbuffer | 0.872 | 0.926 |
| csm_cascade_3 | 0.418 | 0.454 |
| pbr_deferred_lighting | 0.450 | 0.449 |
| csm_cascade_2 | 0.371 | 0.399 |
| csm_cascade_1 | 0.333 | 0.350 |
| terrain_gbuffer | 0.342 | 0.345 |
| csm_cascade_0 | 0.274 | 0.292 |
| pbr_gtao | 0.251 | 0.258 |

## 프로파일링 시간

`tools/list` 의 `render.profile_frame.frames`: 기본 1, 최대 600. 사용한 방식: multi.

| 항목 | 값 |
| --- | --- |
| 같은 시점 30표본: 다중 프레임 1회 | 0.59초 |
| 같은 시점 30표본: 1프레임 × 30회(폴백 방식) | 8.05초 (13.7배) |
| 프레임 측정 단계 전체(B/C, 2160프레임, 시점 전환 `camera_entity`) | 96초 |
| 파이프라인 전체(촬영·빌드·프로브 포함) | 1642초 (실험 B 리포트 1840초) |
| 측정 중 호스트 CPU 점유율 | 59% |

전체 시간은 시점 수·촬영 구성·엔진 커밋이 실험 B 와 달라 참고값이다. 같은 조건의 비교는 위 두 행이다.

## 6방위 정량 비교 (대상 투영 영역)

'어두운 10%' 는 대상 픽셀 휘도의 10번째 백분위(0~255, 그늘면 지표). 기울기·경계는 디테일 **양**만 잰다.

| 대상 | 시점 | 변화 / 노이즈 | 어두운 10% B → C | 평균 휘도 B → C | 기울기 B → C |
| --- | --- | --- | --- | --- | --- |
| hareubang | hero | 15.1% / 7.1% | 60 → 65 | 102 → 107 | 7.0 → 6.2 |
| hareubang | orbit_front | 14.7% / 4.3% | 40 → 48 | 78 → 82 | 7.9 → 6.4 |
| hareubang | orbit_right | 10.4% / 0.5% | 64 → 71 | 87 → 93 | 7.2 → 5.8 |
| hareubang | orbit_back | 6.9% / 0.0% | 49 → 55 | 111 → 113 | 5.6 → 4.8 |
| hareubang | orbit_left | 13.5% / 0.2% | 51 → 60 | 123 → 126 | 6.1 → 5.1 |
| hareubang | top_down | 10.0% / 0.0% | 42 → 50 | 80 → 85 | 6.3 → 5.0 |
| choga | hero | 24.8% / 0.5% | 82 → 77 | 130 → 107 | 10.8 → 7.8 |
| choga | orbit_front | 39.4% / 7.5% | 69 → 61 | 118 → 104 | 10.6 → 8.6 |
| choga | orbit_right | 29.1% / 0.3% | 70 → 66 | 118 → 98 | 10.4 → 8.0 |
| choga | orbit_back | 35.0% / 0.2% | 41 → 42 | 85 → 88 | 8.4 → 6.5 |
| choga | orbit_left | 32.0% / 0.1% | 63 → 59 | 120 → 115 | 7.6 → 6.9 |
| choga | top_down | 39.8% / 0.5% | 82 → 73 | 112 → 114 | 9.2 → 5.1 |

review pack 노출 경고(B/C 합): 0건.

![눈 근접](compare_eyes.png)

![돌하르방: 눈높이·스폰 + 6방위](compare_hareubang.png)

![초가집: 눈높이·원경·벽 + 6방위](compare_choga.png)

## 육안 판정

실험 C 의 에셋을 만든 에이전트가 원본 PNG(B/C 6방위·눈높이·원경·벽·눈 근접)를 직접 보고 쓴 자체 평가다. 제3자 평가가 아니다.

| 결함 | 판정 | 본 것 |
| --- | --- | --- |
| (a) 초가지붕 격자 | **대체로 개선** | hero·정면·좌우·후면과 원경에서 B 의 비닐하우스 같은 밝은 격자 갈비가 사라지고 짚 덩어리로 읽힌다. 근접에서는 가늘고 구불거리는 새끼줄과 처마의 늘어진 짚이 보인다. **단, top_down 원본에서는 가는 사각 그물이 여전히 규칙적으로 보인다.** |
| (b) 벽 돌 블록 패턴 | **개선** | 줄눈 단이 없어지고 크기·모양이 다른 돌이 어긋나게 맞물리며 틈이 어둡다. 일부 돌에 젖음·이끼 색이 있다. 다만 현무암 모난 돌보다는 둥근 호박돌에 가깝다. |
| (c) 돌하르방 이목구비·그늘 | **개선(원거리 판독성은 후퇴)** | 눈이 안경 같은 고리 없이 눈두덩에 붙은 돌출 눈알이 됐고, 귀 고리가 사라졌으며 손이 몸에 새긴 부조가 됐다. 그늘면 어두운 10% 휘도가 6시점 모두 5~9 올랐다. **대신 중거리에서 눈·손의 대비가 B 보다 약해 덜 또렷하다.** |
| (c) 눈 옆 밝은 점 | **제거** | `compare_eyes.png` 아래 확대 참조. 뒤 배경이 비친 픽셀 26 → 0. |

### 눈 옆 밝은 점의 원인

재질이나 specular 가 아니라 **메시의 구멍**이었다. 점 위치의 AOV 가 모래색 albedo 와 위를 향한 normal 이어서 뒤 지면이 비치는 것을 확인했다. `geometry.py` 의 `add_grid` 가 삼각형마다 따로 winding 을 뒤집어, 음각이 급한 눈 테두리의 삼각형 하나가 반대로 감겨 back-face culling 됐다. 모자 꼭대기 극점에도 열린 가장자리가 있었다. 격자마다 방향을 한 번만 정하고 극점 행을 한 점으로 모아 고쳤다. 기존 테스트(`face·normal >= 0`)는 오히려 이 버그를 강제하고 있어, 닫힌 가장자리를 검사하는 테스트로 바꿨다.

## 잔여 결함

- top_down 의 지붕 새끼줄 그물이 규칙적이다.
- 원경 지붕은 어둡고 평평하게 보이고, 밝은 햇빛의 근접 지붕은 색이 옅다.
- 돌하르방 귀는 납작한 판처럼 보이고 뒷면·윗면은 밋밋하다.
- 집 주변 밭담·석등은 이번 대상이 아닌 기존 에셋이라 새 벽 돌과 질감이 어긋난다.
- 목재의 주황 얼룩은 그대로다.
- 초가 삼각형이 21~25% 늘었다(씬 합계 +14%). LOD 는 없다.
- 보조 기준인 '모든 시점 p95 ≤ 16.67ms' 는 실패했다(`eye/choga_front` 17.93ms, GPU 는 4.84ms).

## 측정에 관한 공개

- **프레임 수치는 호스트 부하에 민감하다.** 다른 게임·Unity 편집기·다른 워크트리의 엔진 테스트가 돌던 실행에서는 16.6ms 초과가 C 223/1080, B 739/1080 으로 60 FPS 기준을 통과하지 못했다. 위 표는 마지막 전체 실행의 값이고, 그 실행도 CPU 점유 59% 였다. 전용 장비에서 잰 값이 아니다.
- 한 차례의 실행은 **오염되어 버렸다.** 엔진의 `mesh_cache` 키가 `MeshRenderer.mesh` 문자열이라, 폴더가 다른 B/C 씬이 같은 상대 경로를 쓰면 C 촬영에 B 메시가 나왔다. 지금은 씬마다 경로 문자열을 다르게 만든다.
- `scene.patch` 는 카메라만 옮겨도 다음 프레임에 에셋을 다시 올려 7~8초가 걸렸다. 시점 전환을 `profile_frame.camera_entity` 로 바꿨다. 두 항목 모두 YunReal 쪽에서 볼 만한 문제이며, 이번에 엔진은 고치지 않았다.

## 최종 판정: 조건부 PASS

필수 기준(눈에 띄는 개선 + 점 제거, 검정 emissive 제거 + 경고 0, 전체 p95 60 FPS + Vulkan 에러 0)은 충족했다. 조건은 위 잔여 결함, 특히 top_down 지붕 그물과 중거리 돌하르방 판독성, 그리고 부하 없는 장비에서의 프레임 재확인이다.

---

## 4단계: 잔여 결함 마감과 LOD, 프레임 재측정 (2026-12-11)

엔진 `23f6405` Release(빌드 안 함, `yunreal.local.json` 의 기존 엔진). 전후 = 커밋 `29bf8a9` 소스로 만든 에셋 / 이 단계 에셋, 같은 `scenes/asset_factory.yun.scene.json`.

### 바뀐 점

| 잔여 결함 | 조치 (`tools/asset_factory/`) | 결과(육안, 작성 에이전트 자체 평가) |
| --- | --- | --- |
| 원경 지붕이 어둡고 평평 | 이엉 albedo 바탕을 밝히고 황금빛 채도를 올림, 밉에서도 남는 큰 얼룩, 구운 AO 하한 0.28 → 0.45 (`textures.bake_thatch`) | 원경 지붕 평균 휘도 67 → 79 (`eye/choga_far`), 근접은 덜 바랜 금색 |
| top_down 의 가는 규칙 그물 | 줄마다 다른 기울기·큰 굽이, 이엉 속에 묻히는 구간을 늘림, 눌린 홈 10 → 4mm, 줄 틴트를 이엉에 가깝게 (`geometry.Roof`, `build.MATERIALS`) | 자로 그은 격자 대신 굽고 끊기는 줄. 격자 자체는 제주 집줄이라 남김 — **완화**이지 제거가 아님 |
| 돌하르방 납작한 귀 | 뒤쪽이 머리에서 들린 귀바퀴, 둥근 테, 오목한 안쪽 (`geometry.face_relief`) | 옆·정면에서 테와 오목면이 보임 |
| 목재 주황 얼룩 | 채도 낮은 회갈색 + 회색 풍화를 넓게 (`textures.bake_wood`) | 문 평균 색 (98,78,64) → (92,86,83) |
| 벽 돌이 둥근 호박돌 | 앞면을 깨진 평면 5개의 최솟값으로(모난 면), 돌출 축소, 윤곽 15 → 12점 (`geometry.wall_stone`) | 덜 둥글고 모서리가 생김. 근접에서는 아직 매끈한 편 |
| 밭담·석등과 질감 불일치 | 돌 albedo 를 밭담 현무암(`assets/textures/basalt_*`, 0.14~0.22)에 맞춰 약 30% 밝히고 푸른 기를 뺌 | 톤은 맞음. 밭담(기존 소품)의 큰 물방울 무늬 기공·저폴리 형태는 그대로라 근접 차이는 남음 |

### 초가 LOD

엔진은 이미 2000 삼각형 이상인 메시마다 meshoptimizer 로 LOD1·LOD2 를 자동으로 만든다(`engine/asset/src/mesh_lod.cpp`). 실험 C 리포트의 'LOD 없음' 은 틀렸다. 같은 설정(비율 0.5/0.2, 오차 0.01/0.05)을 오프라인으로 돌려 보면 초가 파트 모두 줄어든다.

| `house_0` 1채 | LOD0 | LOD1 | LOD2 |
| --- | --- | --- | --- |
| 실험 C (`29bf8a9`) | 158,799 | 79,454 | 31,840 |
| 4단계 | 155,280 | 77,696 | 31,136 |

자동 전환 거리(경계구 반지름 × 10 / × 25)는 파트마다 47~58m / 116~144m 로 달라, 한 집의 지붕·벽이 따로 바뀌고 늦다. 초가 엔티티 전부에 `lod1_distance 24`, `lod2_distance 60` 을 준다(`build.CHOGA_LOD`). `eye/choga_far`(약 26m)는 LOD1 로 그려지고 육안 차이는 보이지 않았다. 벽 윤곽 점을 줄여 LOD0 도 실험 C 보다 2% 적다(`house_1` 167,270 → 163,412).

### 측정 (검증 레이어 ON 촬영: 재질 경고 0, Vulkan 에러 0)

```powershell
node tools/capture_views.mjs --scene scenes/asset_factory.yun.scene.json --views all --out out/views/s4_after --compare out/views/s4_before
node tools/capture_views.mjs --scene scenes/asset_factory.yun.scene.json --views all --out out/views/s4_perf --perf 300 --rounds 2 --perf-variants scene
```

시점 32개 = `defaultViews` 17(spawn, hareubang, choga, lighthouse, orchard, beacon, 식생 7, 물 4) + `assetViews` 15(`eye/` hareubang_face·choga_front·hareubang_eyes·choga_far·choga_wall, `hareubang/`·`choga/` orbit_front·right·back·left·top_down). 1280x720, 시점마다 300프레임 × 2회, 검증 레이어 OFF.

**측정 당시 부하가 있었다 (유휴 재측정은 별도 작업).** 1시간 넘게 기다려도 유휴가 되지 않아 코디네이터 지시로 부하를 기록하고 쟀다. 측정 직전(17:18 KST): CPU 22~24%, GPU 10% / 658MiB, 다른 워크트리의 `yr_runtime_tests`(YunReal `exp-ff-rig`, "Runtime: Terrain G-Buffer…" 등 GPU 프레임 테스트), `yr_editor_tests`(YunReal `sauger`), 두 개의 `yr_test_launcher`, `ollama serve`(모델 미적재). 측정 직후(17:26): CPU 21~27%, GPU 39%, `yr_runtime_tests` 2개.

| | n | p50 | p95 (묶음 중앙값) | 시점별 p95 최댓값 | 16.6ms 초과 | GPU p50 |
| --- | --- | --- | --- | --- | --- | --- |
| 4단계 (부하 중) | 19,200 | 8.38 | 11.03 | 270.19 | 3,111 (16%) | 약 3.8 |

시점별 p95(ms, 두 회 중 큰 값): `choga/` orbit_front 10.59, orbit_right 11.10, orbit_back 10.41, orbit_left 11.05, top_down 11.52, `hareubang/top_down` 13.76, `spawn` 14.64 는 기준(16.67) 이내다. 나머지 25개는 20.6~270ms 로 실패했다. `eye/choga_front` 228.75(p50 8.44, GPU 3.90)다. 실패한 시점도 p50 7.4~8.7ms, GPU 3.0~6.0ms 였고, 100~900ms 의 긴 멈춤이 섞여 p95 를 올렸고, 순서상 마지막에 잰 초가 6방위는 멈춤이 없었다. 그래서 에셋 비용이 아니라 같은 GPU 를 쓰는 다른 테스트와의 경합으로 본다. 다만 **'모든 시점 p95 ≤ 16.67ms' 는 이번 측정에서 확인하지 못했다.**

### 비교 이미지

![초가 전후](stage4_compare_choga.jpg)

![돌하르방 전후](stage4_compare_hareubang.jpg)

원본: `out/views/s4_before/`, `out/views/s4_after/` (gitignore), 픽셀 차이는 `out/views/s4_after/summary.json`.

### 남은 문제

- 부하 없는 장비에서 32시점 p95 재측정(위 명령 그대로).
- 집줄 격자는 완화됐을 뿐 위에서 여전히 격자로 읽힌다.
- 벽 돌은 근접에서 아직 매끈한 편이다. 밭담·석등(기존 `jeju_props`)의 형태와 기공 무늬는 손대지 않았다.
- 돌하르방 뒷면·윗면의 밋밋함, 중거리 이목구비 대비는 이번에 다루지 않았다.
