# YunReal 엔진 통합 요청서 — 제주 워킹 시뮬레이터 (버그·AAA 그래픽·AAA UX)

| 항목 | 내용 |
| :--- | :--- |
| 작성일시 | 2026-12-03 09:58 KST |
| 상태 | 미완료 / pending |
| 출처 프로젝트 | Walking_Simulator_TestGame |
| 대상 엔진 | C:\Project\YunReal |
| 완료일 | - |
| 검증 메모 | 2026-12-03 YunReal main `7cba1dc`(origin push됨), Debug 빌드 ctest 195/195. ECR-01~05, 08, 09 완료(자동 테스트 기준, 게임 실행 확인 아님). 게임 실창 확인(2026-12-03): ECR-06 완료(Alt-Tab 해제 미확인), ECR-07은 🪨·★ 글리프 누락(ECR-12), ECR-10은 p95 0.85 미달(시도한 최고 0.826). 태양 반대면 검은 렌더(ECR-11) 조사 중. 참고: ECR-04 트라이플래너는 알베도만, A2C는 커버리지 보존 mip 알파로 대체. ECR-09 런타임 통합 테스트 없음. ECR-U04·U05 완료(2026-12-03, 9618aac, Debug ctest 228/228, 자동 테스트 기준이며 게임 실행 확인 아님). 지형 콜라이더는 MeshShape(Heightfield 전용은 ECR-G01), 하이라이트는 Rim 방식(Outline·투명 파트 제외). ECR-U07 완료, ECR-U02 구현(2026-12-03, 45adbf8, Debug ctest 250/250, 자동 테스트 기준). 남은 확인: 실제 Xbox/DualSense 연결·진동, video.preset 적용은 ECR-U08. ECR-G01 구현, ECR-G02 1차(Detail Tiling) (2026-12-03, 149ff8d, Debug ctest 273/273, 자동 테스트 기준). 지형 패스 시험 0.85~1.40ms(CSM 그림자 별도). 남은 확인: Release 프로파일링·게임 실창, ECR-G02 2차(SVT). ECR-G02 2차(소프트웨어 SVT) 구현(2026-12-03, b93243f, Debug ctest 281/281, 자동 테스트 기준). 스트리밍 CPU 최악 0.44ms. 남은 확인: 제주 지형용 오프라인 .yun.vt 타일러, Release 프로파일링·게임 실창. ECR-10·12·13 수정 병합(2026-12-03, 4e956db, Debug ctest 284/284, 자동 테스트 기준). ECR-10 게임 씬 look=1 p95 0.868(EV0.35)·0.932(EV1.0), look=1 게임 적용은 요청서 완료 후 오너 재결정. ECR-G03·G04·G05 구현, ECR-G06 1차(2026-12-03, 10cad32, Debug ctest 329/329, 자동 테스트 기준). G06 남은 것: 수중 코스틱스, 메시 Wetness, RT/Planar 반사. 게임 실창 확인(release 10cad32): ECR-12 글리프 정상(ECR-07 완료). ECR-10 p95 현재 씬 0.705, look=1 0.868, EV 1.0 0.932(게임 미적용). 근거 out/verify_rebuild_10cad32/REPORT.md. ECR-G06 2부(수중 코스틱스·메시 Wetness) 구현(2026-12-03, 5ef8ecc, Debug ctest 332/332, 자동 테스트 기준). ECR-G08·U03·U06 구현(2026-12-03, b1eea60, Debug ctest 350/350, 자동 테스트 기준). 새 포스트 효과는 기본 꺼짐. ECR-U01·U08 구현(2026-12-03, 98e8738, Debug ctest 372/372, 자동 테스트 기준). 첫 화면 +0.5초 원인: 부팅 때 cinema 포스트 파이프라인 7개를 항상 컴파일(미수정). ECR-G07 구현(2026-12-03, 9967ee7, Debug ctest 386/386, 자동 테스트 기준). 동적 하늘·구름은 기본 꺼짐. ECR-G10 구현(2026-12-04, 432f24b, Debug ctest 403/403, 자동 테스트 기준). 도플러·오클루전 기본 꺼짐. 게임 확인 결함: 로딩 중 Esc 무시·최소화 Vulkan 오류 수정 병합(2026-12-04, 59db3cc, Debug ctest 405/405), 실창 확인 전. ECR-G09 구현(2026-12-04, 2f8095e, Debug ctest 422/422, 자동 테스트 기준). contact shadow·스트리밍·Decal·Layering 기본 꺼짐, 교차 리뷰 Major 3건 수정. 남은 것: HLOD 오프라인 베이커. |

> **배경**: `Walking_Simulator_TestGame`(제주 1.6km × 0.92km 오픈월드 실사 워킹 시뮬레이터 & 미니게임 4종)을 엔진 소스 수정 없이 개발하며 확인한 엔진 버그와, AAA급 실사 그래픽·UX에 도달하기 위해 추가로 필요한 엔진 기술을 정리합니다.
> 이 문서는 구 `docs/ENGINE_CHANGE_REQUEST.md`(ECR-01~10)를 이전·확장한 것입니다. 운영 규칙은 [`../README.md`](../README.md)를 참고하세요.

## 구성

| Part | 내용 | ID |
| :--- | :--- | :--- |
| 1 | 개발·검증 중 확인된 버그 및 즉시 개선 | ECR-01 ~ ECR-10 |
| 2 | AAA급 실사 그래픽 필수 기술 | ECR-G01 ~ ECR-G10 |
| 3 | AAA급 UX·인터랙션·조작감 필수 기술 | ECR-U01 ~ ECR-U08 |
| 4 | Phase별 구현 로드맵 | - |

**전제(YunReal 현재 기반)**: Vulkan 1.4 Deferred PBR, CSM PCSS, GTAO, TAA, Bloom, AgX, RT-GI, Volumetric Fog, Meshlet, GPU Instancing.

---

# Part 1. 확인된 엔진 버그 및 즉시 개선 항목 (ECR-01 ~ ECR-10)

## 우선순위 요약

| ID | 영역 | 우선순위 | 요약 | 상태 |
| :--- | :--- | :---: | :--- | :---: |
| **ECR-01** | 오디오 | **P0 (버그)** | `AudioSource.clip` 상대 경로 미해석으로 외부 프로젝트 `.wav` 로드 실패 | 완료 |
| **ECR-02** | 입력/런타임 | **P1 (버그)** | 마우스 휠 입력이 고정 스텝(`fixed_dt`) 서브스텝마다 중복 전달 또는 유실됨 | 완료 |
| **ECR-03** | 스크립팅 | **P1 (기능)** | `ScriptContext` 컴포넌트 제어 API 확장 (`visible`, `Camera.fov_deg`, Light, `ParticleEmitter`, `AudioSource`) | 완료 |
| **ECR-04** | 렌더링(지형/식생) | **P1 (품질)** | 오픈월드 지형 디테일 타일링·트라이플래너, 식생 양면 법선 반전·A2C·Thin Translucency | 완료 |
| **ECR-05** | 렌더링(바다/안개/Z) | **P1 (품질)** | 굴절 바다 `kMaxRefractionPath` 확장, `PostProcessVolume` 안개 거리·높이 감쇠 노출, Reversed-Z | 완료 |
| **ECR-06** | 플랫폼/입력 | **P2 (기능)** | 1인칭 게임용 마우스 상대 이동(Cursor Lock / Relative Mouse) 지원 | 완료 |
| **ECR-07** | UI / HUD | **P2 (기능)** | `yunreal_player` 경량 런타임 HUD / 텍스트 오버레이 API | 완료 |
| **ECR-08** | 스크립팅 | **P2 (개선)** | TypeScript 핫 리로드 시 import된 공용 모듈 변경도 함께 감시 | 완료 |
| **ECR-09** | 애셋 로더 | **P2 (개선)** | `fastgltf` 로더의 GLB 임베디드 이미지(`sources::BufferView`) 지원 | 완료 |
| **ECR-10** | 렌더링(톤매핑) | **P2 (품질)** | AgX 톤매퍼 하이라이트 압축 완화 / 룩 프리셋(Punchy) 노출 | 완료(look=1 수락 기준 충족, 게임 적용 여부는 오너 결정) |

> ECR-06, ECR-07은 Part 3의 ECR-U02, ECR-U01로 확장됩니다. ECR-04, ECR-05는 Part 2의 ECR-G01·G02·G03·G04로 확장됩니다. Part 1을 먼저 처리하면 Part 2·3의 기반이 됩니다.

## 상세 요청 내역

### ECR-01 [P0 / 버그] `AudioSource.clip` 상대 경로 미해석
- **위치**: `engine/audio/src/audio_engine.cpp:352-354`, `engine/runtime/src/runtime_sim.cpp:374`
- **현상**: `AudioEngine::sync_from_ecs(world)`가 `src.clip` 문자열을 `active_scene_dir` 기준 상대 경로로 변환하지 않고 그대로 `play_wav(src.clip, d)`에 전달함. 외부 게임 프로젝트 실행 시 플레이어가 CWD를 `engine_root`로 이동(`player_app.cpp:500`)하므로 `../assets/audio/waves.wav` 같은 프로젝트 상대 경로가 `NotFound`로 실패하며, 그 결과 씬 로드 전체가 중단됨.
- **현재 우회**: 모든 `AudioSource.clip`을 `"tone:<hz>"`로만 제한해 사용.
- **수정 제안**: `runtime_sim.cpp`에서 `sync_from_ecs` 호출 전(또는 `AudioEngine`에 `scene_dir` 전달) `detail::resolve_scene_asset_path(active_scene_dir, src.clip)`로 경로를 해석하고, 개별 오디오 파일 누락 시 씬 로드 전체를 실패시키지 않고 경고 후 스킵하도록 완화.

---

### ECR-02 [P1 / 버그] 마우스 휠 입력의 고정 스텝 중복 전달 / 유실
- **위치**: `apps/yunreal_player/src/player_app.cpp:336-414`, `engine/runtime/src/runtime_sim.cpp:563`
- **현상**: 렌더 프레임당 1회 수집한 `wheel_x`, `wheel_y`를 `set_mouse_state`로 전달한 뒤, `while (accumulator >= opts.fixed_dt)` 루프에서 `step_simulation`이 여러 번 돌면 모든 서브스텝에 동일한 휠 값이 중복 전달됨(줌 2배 적용). 반대로 고주사율(>60 FPS)에서 서브스텝이 0회인 프레임에 들어온 휠 입력은 다음 프레임에 덮어씌워져 유실됨.
- **수정 제안**: 휠 델타는 `QuickJS` 스크립트 스텝이 실제로 1회 소비한 직후 `0.0f`로 리셋(누적 후 소비 방식)하여 서브스텝 횟수와 무관하게 정확히 1회만 반영되도록 수정.

---

### ECR-03 [P1 / 기능] `ScriptContext` 컴포넌트 제어 API 확장
- **위치**: `engine/script/src/quickjs_bindings.cpp`, `sdk/ts/yunreal.d.ts`
- **현상**: 현재 스크립트는 자기 자신의 `Transform`만 수정할 수 있어 다음과 같은 비효율과 표현 한계가 발생함:
  1. **숨김 처리 우회**: 미점화 봉수대·소원 불꽃·낮 시간대 등대 빔을 끌 수 없어 지하 `-60m`로 이동시켜 숨겨야 하며, 숨겨진 `PointLight`와 `ParticleEmitter`가 계속 GPU 비용을 소비함.
  2. **시간대 전환 한계**: `time_of_day.ts`에서 `DirectionalLight`의 회전(고도/방위)은 바꿀 수 있지만 조도(`intensity_lux`)와 색온도(`color`)를 변경할 수 없어 블루아워/노을에서도 한낮 조도(150,000 lux)가 유지됨.
  3. **포토 모드 줌 우회**: `Camera.fov_deg`를 스크립트에서 바꿀 수 없어 카메라를 전진시키는 돌리 줌으로 우회해야 하며, 지형/소품 클리핑 위험이 생김.
  4. **오디오 제어 불가**: 수집 완료된 보물의 루핑 톤을 정지하거나 상호작용 시 원샷 효과음(찰칵·수확·안착)을 재생할 수 없음.
- **수정 제안**:
  - `ctx.setVisible(visible: boolean)` (`MeshRenderer.visible` 토글)
  - `ctx.setCameraFov(fovDeg: number)` (`Camera.fov_deg`)
  - `ctx.setLight(opts: { color?: Vec3; intensity?: number; radius?: number })` (`DirectionalLight` / `PointLight`)
  - `ctx.setParticleEnabled(enabled: boolean)` (`ParticleEmitter.enabled`)
  - `ctx.playSound(clip: string, opts?: { volume?: number; pitch?: number })` / `ctx.setAudioPlaying(playing: boolean)`

---

### ECR-04 [P1 / 품질] 오픈월드 지형 디테일·트라이플래너 및 실사 식생 셰이딩
- **위치**: `shaders/pbr/gbuffer.slang`, `shaders/pbr/deferred_lighting.slang`, `engine/render/pbr/`
- **현상**:
  1. **지형 근경 텍셀 밀도 & 절벽 늘어짐**: 단일 UV0 매크로 텍스처(4096²로 1.6km 제주도 커버 시 약 0.25~0.42m/텍셀)만 지원해 근경 잔디·흙길이 뭉개지고, 35° 이상 급경사(성산일출봉·섭지코지 절벽·백록담 내벽)에서 텍스처가 세로로 늘어짐.
  2. **식생 양면 법선 & 역광 투과 부재**: `double_sided` 잎 카드 뒷면에서 법선이 반전되지 않아 수관 내부가 완전 검정으로 뭉개지며, 잎/억새에 Thin Translucency(역광 투과)와 Alpha-to-Coverage(A2C)가 없어 알파 컷아웃 경계가 거칠어짐.
- **수정 제안**:
  - 머티리얼/셰이더에 **Detail Tiling Layer(오버레이 Albedo/Normal)** 및 경사도(`abs(N.y) < 0.82`) 기반 **Triplanar Rock Projection** 옵션 추가.
  - `gbuffer.slang`에서 `SV_IsFrontFace` 기반 뒷면 법선 자동 반전 + `alphaMode: MASK` 시 MSAA/A2C 또는 coverage-preserving mip alpha 지원 + 간이 Subsurface/Translucency 계수 추가.

---

### ECR-05 [P1 / 품질] 굴절 바다 수심 표현, 오픈월드 안개 파라미터, Reversed-Z
- **위치**: `shaders/pbr/transparent_forward.slang:66`, `engine/render/postfx/src/postfx_atmosphere.cpp:123`, `engine/runtime/src/runtime_frame.cpp:192`
- **현상**:
  1. **수심 굴절 상한**: `transparent_forward.slang`의 `kMaxRefractionPath = 1.0f`로 고정되어 있어 0~10m 깊이의 해안 바다에서 수심 기반 Beer-Lambert 색 흡수(얕은 에메랄드 → 깊은 코발트)와 수심 `< 0.4m` 자동 해안 포말 표현이 제한됨.
  2. **Volumetric Fog 거리 고정**: `fog_max_distance`가 `200m`로 하드코딩되어 있고 높이 감쇠 계수(`0.035`)가 `PostProcessVolume`에 노출되지 않아 500~2000m 원경 산맥(한라산·성산일출봉)의 대기 원근감 미세 조정이 어려움.
  3. **표준 Z 정밀도 한계**: `glm::perspectiveRH_ZO` 표준 Z에서 `near=0.15, far=3200` 사용 시 원거리 해안선(-0.8~0m)과 수면 사이 Z-파이팅 위험.
- **수정 제안**:
  - `transparent_forward.slang`에 머티리얼별 최대 굴절/흡수 경로 길이 및 수심 기반 해안 포말/스크롤 노멀 옵션 추가.
  - `PostProcessVolume`에 `fog_max_distance`, `fog_height_falloff`, `fog_base_height`, `aerial_perspective_strength` 필드 노출.
  - 렌더러 카메라 투영을 **Reversed-Z (Infinite Far 또는 `1.0 -> 0.0`)**로 전환해 오픈월드 전 거리 Z 정밀도 확보.

---

### ECR-06 [P2 / 기능] 1인칭 마우스 상대 이동 (Cursor Lock / Relative Mouse)
- **위치**: `engine/platform/src/window.cpp`, `apps/yunreal_player/src/player_app.cpp`, `sdk/ts/yunreal.d.ts`
- **현상**: 현재 `ctx.getMouse()`가 창 절대 좌표 `(x, y)`만 제공해 1인칭 워킹 시뮬레이터에서 마우스 드래그로만 시선을 회전해야 함.
- **수정 제안**: `SDL_SetWindowRelativeMouseMode` 토글 API(예: `ctx.setMouseLocked(bool)` + `getMouse().dx, dy`)를 제공해 표준 1인칭 자유 시점 조작 지원.

---

### ECR-07 [P2 / 기능] `yunreal_player` 경량 런타임 HUD / 텍스트 오버레이 API
- **위치**: `apps/yunreal_player/`, `engine/script/`
- **현상**: 에디터는 Dear ImGui(한글·이모지 지원)를 내장하지만 독립 플레이어(`yunreal_player`)에는 HUD/텍스트 출력 수단이 없어 미니게임 점수, 상호작용 프롬프트(`[F] 감귤 수확`), 현재 지역명, 조작 가이드를 콘솔 로그와 3D 다이애제틱 오브젝트로만 표현해야 함.
- **수정 제안**: 플레이어 스왑체인 블릿 직전에 가벼운 텍스트/아이콘 오버레이(예: `ctx.hudText(id, text, x, y, opts)` 또는 ImGui 경량 오버레이 패스) 지원.

---

### ECR-08 [P2 / 개선] TypeScript 핫 리로드 의존 모듈 감시
- **위치**: `engine/script/src/quickjs_engine.cpp:197-201`
- **현상**: `watcher_.watch(path_utf8)`가 씬에 등록된 엔트리 `.ts` 파일만 감시하므로, 공용 모듈(`scripts/game_state.ts`, `scripts/jeju_terrain.ts`)을 수정해도 이를 import하는 엔트리 스크립트가 자동 리로드되지 않음.
- **수정 제안**: `esbuild --metafile` 출력의 `inputs` 목록을 수집해 import된 프로젝트 내부 `.ts` 파일까지 감시하고, 공용 모듈 변경 시 의존 엔트리들을 함께 재번들/리로드.

---

### ECR-09 [P2 / 개선] `fastgltf` 로더의 GLB 임베디드 이미지 지원
- **위치**: `engine/asset/src/mesh_loader.cpp:39-53`, `engine/runtime/src/runtime_renderer.cpp:160-182`
- **현상**: `extract_texture_path`가 `fastgltf::sources::URI`만 처리하므로 표준 단일 `.glb` 파일 안에 내장된 PNG/JPG(`sources::BufferView` / `sources::Array`) 텍스처가 로드되지 않음.
- **수정 제안**: `MaterialAsset` 또는 `SceneAsset`에 메모리 내 이미지 바이트(`std::vector<u8>`) 슬롯을 추가하고 `stbi_load_from_memory` 경로로 디코드해 외부 `.glb` 에셋도 변환 없이 즉시 로드되도록 개선.

---

### ECR-10 [P2 / 품질] AgX 톤매퍼 하이라이트 압축 완화 및 룩 프리셋 노출
- **위치**: `shaders/postfx/tonemap_agx.slang`, `engine/ecs/include/yunreal/ecs/components.hpp` (`PostProcessVolume`)
- **현상**: 맑은 오후 야외 씬에서 태양 조도를 220,000 lux·노출 `+0.35 EV`까지 올려도 AgX 기본 룩의 상단 압축 때문에 출력 sRGB 휘도 `p95`가 약 `0.705` 수준에 머물러 밝은 모래·구름·햇빛 하이라이트의 대비감이 제한됨.
- **수정 제안**: `PostProcessVolume`에 `tonemap_contrast`, `tonemap_saturation` 또는 AgX `Punchy` 룩 프리셋 옵션을 노출해 야외 실사 씬에서 선명한 하이라이트(`p95 0.85+`)를 확보할 수 있도록 개선.

---

# Part 2. AAA급 실사 그래픽 필수 엔진 기술 (ECR-G01 ~ ECR-G10)

현재 기반(Deferred PBR, CSM PCSS, GTAO, TAA, Bloom, AgX, RT-GI, Volumetric Fog, Meshlet, GPU Instancing) 위에 **오픈월드 포토리얼리즘**을 위해 부족한 시스템입니다.

## 요약

| ID | 영역 | 우선순위 | 요약 | 상태 |
| :--- | :--- | :---: | :--- | :---: |
| **ECR-G01** | 지형 | P1 | Clipmap/Tessellation 지형 + Height-Blend 스플랫 + Triplanar 절벽 | 구현(게임 부분 확인) |
| **ECR-G02** | 지형 텍스처 | P1 | Virtual Texturing(SVT) 또는 Detail Tiling | 완료(히치 2ms는 측정 해상도 한계 내) |
| **ECR-G03** | 식생 | P1 | GPU Driven Foliage Instancing + LOD/Impostor | 구현(게임 부분 확인) |
| **ECR-G04** | 식생 셰이딩 | P1 | 바람 애니메이션 + Alpha-to-Coverage + Foliage Translucency | 구현(바람 0 즉시 정지 결함 수정 중) |
| **ECR-G05** | 수면 | P1 | Gerstner/FFT 파도 + Beer-Lambert + 해안 포말 | 구현(게임 부분 확인) |
| **ECR-G06** | 수면 반사·코스틱스 | P2 | Planar/SSR/RT 반사 + 수중 Caustics + 젖은 해안선 | 완료(release 23ed0de 게임 확인) |
| **ECR-G07** | 대기·구름·시간대 | P1 | Volumetric Clouds + 동적 IBL/Sky-SH + Height Fog + Aerial Perspective LUT | 완료(release 23ed0de 게임 확인) |
| **ECR-G08** | 카메라·포스트 | P1 | Bokeh DoF, Motion Blur, 3D LUT, Auto-Exposure, Lens FX | 구현(게임 부분 확인, 헤드리스 모션 블러 무효 수정 중) |
| **ECR-G09** | 오픈월드 스트리밍·디테일 | P2 | World Partition, HLOD, Decal, Contact Shadow, Material Layering | 엔진 구현 병합(YunReal 3b6df98), 본편 제외(2026-12-06 오너 결정, 패치 보관·재시도 없음) |
| **ECR-G10** | 오디오 리얼리즘 | P2 | 리버브 존, 도플러/오클루전, 다중 레이어 환경음 믹서 | 구현(스모크 확인, 청취 확인 전) |

## 상세

### ECR-G01 [P1] 지형 전용 시스템 (Clipmap LOD · Height-Blend 스플랫 · Triplanar 절벽)
- **현황/한계**: 지형이 일반 메시이므로 근경 정점 밀도와 원경 비용을 동시에 만족하기 어렵고, 단일 UV 매크로 텍스처 때문에 근경이 뭉개짐(ECR-04 연계).
- **파이프라인**:
  1. 높이맵(R16/R32F) 기반 **Geometry Clipmap**(동심 링 LOD) 또는 하드웨어 **Tessellation**(Mesh Shader 경로와 통합 가능). 카메라 중심 스냅으로 swimming 방지, 링 경계 geomorphing.
  2. **스플랫맵 4~8 레이어** + 레이어별 Albedo/Normal/ORM 배열 텍스처(`Texture2DArray`). 가중치 블렌딩에 레이어 높이값을 곱한 **Height-Blend**(`w' = saturate((h + w) - max(h + w) + depth)`)로 자갈·흙·풀 경계를 자연스럽게.
  3. G-Buffer 패스에서 경사 `abs(N.y) < 0.82`일 때 **Triplanar** 투영으로 절벽 레이어 교체(성산일출봉·섭지코지·백록담 내벽), 법선은 Whiteout 블렌드.
  4. 지형 높이맵에서 **물리 콜라이더(Heightfield) 자동 생성**(ECR-U03 연계).
- **기대 효과**: 1.6km 지형에서 근경 1cm급 디테일, 절벽 늘어짐 제거, 원경 삼각형 수 1/10 이하.
- **수락 기준**: 1.6km 지형이 RTX급 GPU에서 지형 패스 1ms대, LOD 경계 크랙·팝핑 없음.

### ECR-G02 [P1] 지형 텍스처 스트리밍: Virtual Texturing 또는 Detail Tiling
- **방향**: 1순위로 **Detail Tiling**(근거리 오버레이 Albedo/Normal, 거리 기반 페이드)을 먼저 도입. 이후 **Sparse Virtual Texture**(Vulkan sparse residency, 128² 페이지, 피드백 버퍼 기반 페이지 요청)로 확장.
- **기대 효과**: 4096² 한계(0.25~0.42m/텍셀) 해소, 메모리 상한 고정.
- **수락 기준**: 근경 1m 이내에서 텍셀 밀도 ≥ 1024px/m(Detail 포함), 페이지 로딩 중 프레임 히치 < 2ms.

### ECR-G03 [P1] GPU Driven 식생 인스턴싱 (컬링 · LOD · Impostor)
- **현황/한계**: GPU Instancing은 있으나 수만~수십만 규모 풀·나무·억새·감귤나무에는 CPU 컬링·드로우 콜이 병목.
- **파이프라인**: Compute 프러스텀 컬링 → **Hi-Z 오클루전 컬링**(이전 프레임 깊이 피라미드) → LOD 선택 → `vkCmdDrawIndexedIndirectCount`로 간접 드로우. 원거리는 **옥타헤드럴 Impostor 빌보드**(8×8 뷰 아틀라스, 노멀/깊이 포함). 거리 기반 디더 LOD 전환.
- **데이터**: 월드 청크별 인스턴스 버퍼(위치·스케일·회전·변이 시드), 지형 스플랫/기울기 기반 **분포 규칙(Scatter Rule)**을 에디터/툴에서 지정.
- **기대 효과**: 50만 인스턴스 1~2ms 컬링·렌더, 팝핑 없는 LOD.
- **수락 기준**: 가시 인스턴스 20만에서 드로우 콜 수가 인스턴스 수와 무관하게 상수.

### ECR-G04 [P1] 바람 애니메이션 · Alpha-to-Coverage · 잎 투과(Translucency)
- **바람**: 전역 **바람장**(방향·세기·난류 노이즈 텍스처, 스크롤) + 정점 셰이더 애니메이션 3단계(줄기 sway / 가지 flutter / 잎 jitter, 정점 색상 채널로 가중치). **플레이어 근접 반응**(플레이어·NPC 위치 배열을 셰이더에 전달해 풀이 밀려남).
- **셰이딩**: `alphaMode: MASK`에 **Alpha-to-Coverage**(MSAA 또는 TAA 지터 연동) + mip별 알파 커버리지 보존. **Thin Translucency**(역광 투과 = `pow(saturate(dot(V, -L)), p) * thickness * albedo`) + `SV_IsFrontFace` 뒷면 법선 반전(ECR-04 연계).
- **수락 기준**: 역광에서 잎이 투과광으로 빛나고, 바람 세기 변경이 즉시 전체 식생에 반영됨. 알파 경계 깜박임 없음.

### ECR-G05 [P1] AAA 수면 파이프라인 (파도 · 수심 흡수 · 해안 포말)
- **파도**: 근거리 **FFT 스펙트럼 파도**(Phillips/JONSWAP, 256² 캐스케이드 2~3개, Compute) 또는 최소안으로 **Gerstner 파 4~8개 합성**. 변위·법선·Jacobian(포말 마스크) 출력. 수면 메시는 카메라 중심 Clipmap/적응 그리드.
- **수심 기반 광학**: 씬 깊이 − 수면 깊이로 수심 계산 → **Beer-Lambert** 흡수(`exp(-σ_rgb · d)`, 얕은 에메랄드 → 깊은 코발트) + 수중 내부 산란 색(ECR-05의 `kMaxRefractionPath` 제한 제거, 머티리얼 파라미터화).
- **해안선 포말**: 수심 < 임계값 구간에 포말 텍스처 + 파도 위상 연동 밀려옴/빠짐 애니메이션, Jacobian 기반 파고 포말.
- **수락 기준**: 해안에서 수심 0→10m 색 그라데이션이 연속적이고, 해안선 포말이 파도 주기와 동기화됨.

### ECR-G06 [P2] 수면 반사 · 수중 코스틱스 · 젖은 해안선
- **반사**: 기본 **SSR** + 화면 밖은 **Reflection Probe/IBL 폴백**, 상위 품질은 **RT 반사**(RT-GI 인프라 재사용). 잔잔한 호수·웅덩이는 **Planar Reflection** 옵션.
- **코스틱스**: 수면 법선에서 파생한 애니메이션 코스틱스 텍스처를 태양 방향 투영 → 수중/해저 지형 조명에 가산, 수심에 따라 감쇠.
- **젖은 해안선**: 수면 높이 기준 +파도 도달선까지 **Wetness 마스크**(알베도 어둡게, 러프니스 ↓, 스페큘러 ↑)를 지형/바위 머티리얼에 적용(ECR-G09 Material Layering 연계).
- **수락 기준**: 맑은 날 수면에 하늘·산이 반사되고, 해저에 움직이는 코스틱 패턴이 보임.

### ECR-G07 [P1] 볼류메트릭 구름 · 동적 시간대 대기
- **구름**: **Raymarched Volumetric Clouds**(저해상도 1/4 해상도 + 시간적 재투영, 3D Worley-Perlin 노이즈, 날씨 맵으로 커버리지·타입 제어, 다중 산란 근사 + Powder 효과). 그림자(구름 그림자 맵) 지면 투영.
- **시간대**: 태양/달 궤도 연동(`time_of_day.ts`의 고도·방위) → **Sky 대기 LUT**(Transmittance, Multi-Scattering, Sky-View, **Aerial Perspective** 3D LUT) 갱신 → **IBL 재베이크**(저해상도 큐브맵 + 라운드로빈 업데이트) 또는 **Sky-SH(L2)** 실시간 갱신으로 앰비언트 반영.
- **안개**: **Exponential Height Fog**(`fog_base_height`, `fog_height_falloff`, `fog_max_distance`, ECR-05 필드 노출) + Aerial Perspective로 원경 한라산/성산일출봉 원근감.
- **수락 기준**: 일출→정오→노을→블루아워 전환이 끊김 없이 이어지고, 조도·색온도·앰비언트가 일관됨(ECR-03 `setLight`와 함께 완결).

### ECR-G08 [P1] 시네마틱 카메라 · 포스트프로세스
- **DoF**: 물리 기반 **Bokeh DoF**(CoC = 조리개·초점거리·센서 크기 기반, 포토 모드 조리개/초점 거리 연동, 스캐터-게더 하이브리드).
- **Motion Blur**: 카메라 + 오브젝트 속도 버퍼 기반(TAA 속도 버퍼 재사용), 타일 최대 속도 분류.
- **Color Grading**: **3D LUT**(32³) 적용 + AgX Look 프리셋(Punchy/Golden 등, ECR-10 연계), 화이트밸런스·채도·콘트라스트.
- **Auto-Exposure**: 휘도 **히스토그램**(64빈, 저/고 퍼센타일 제외) + 시간 적응(밝아질 때·어두워질 때 속도 비대칭), 노출 보정 EV 스크립트 노출.
- **기타**: Lens Flare(Ghost/Halo, 태양 가시성 기반), 은은한 Vignette, Chromatic Aberration(옵션, 접근성 토글).
- **수락 기준**: 터널·실내 ↔ 야외 이동 시 노출 깜박임 없음, 포토 모드에서 배경 보케가 조리개 값에 따라 변함.

### ECR-G09 [P2] 오픈월드 스트리밍 · 디테일 레이어
- **스트리밍**: **World Partition**(그리드 셀 단위 비동기 로드/언로드, 거리 기반 활성 반경), 에셋 스트리밍 큐(프레임 히치 제거, ECR-U06 연계).
- **HLOD**: 원거리 셀의 지오메트리를 병합 메시·병합 머티리얼(Atlas)로 대체.
- **Decal**: 디퍼드 **Decal**(G-Buffer 알베도/노멀/러프니스 블렌딩) — 젖은 바위, 이끼, 발자국, 돌길 경계 블렌딩.
- **그림자 디테일**: **Contact Shadows**(스크린 스페이스 레이마치) + Micro-Shadowing(GTAO 보강).
- **Material Layering**: 이끼·먼지·습기 레이어를 노말/곡률/AO 기반으로 자동 블렌딩.
- **수락 기준**: 1.6km 전역 이동 중 메모리 상한 유지, 셀 로드 시 프레임 시간 급등 < 3ms.

### ECR-G10 [P2] 오디오 리얼리즘 (사운드스케이프)
- **리버브 존**: 볼륨(해변/숲/분화구/동굴) 진입 시 리버브 파라미터(감쇠 시간·초기 반사·로우패스) 크로스페이드.
- **공간 효과**: 거리 감쇠 커브, **도플러**, 레이캐스트 기반 **오클루전**(로우패스 + 볼륨 감소).
- **환경음 믹서**: 바람·파도·새소리·벌레 다중 레이어 루프를 **시간대·날씨·위치·고도 파라미터**로 동적 크로스페이드, 랜덤 원샷(새 울음 등) 스케줄러.
- **전제**: ECR-01(오디오 경로), ECR-03(`playSound`) 선행.
- **수락 기준**: 해변→숲 이동 시 환경음이 끊김 없이 전환, 분화구 내부에서 리버브 체감.

---

# Part 3. AAA급 UX·인터랙션·조작감 필수 엔진 기술 (ECR-U01 ~ ECR-U08)

## 요약

| ID | 영역 | 우선순위 | 요약 | 상태 |
| :--- | :--- | :---: | :--- | :---: |
| **ECR-U01** | UI/HUD | P1 | 선언적 UI 프레임워크(앵커, SDF 폰트, 월드 프롬프트, 나침반/미니맵, 토스트) | 완료(UI 패스 시간 미측정) |
| **ECR-U02** | 카메라·입력 | P1 | Relative Mouse, 게임패드, Input Action 리바인딩 | 구현(키보드 리바인딩 게임 확인, 실기 패드 확인 전) |
| **ECR-U03** | 카메라 게임필 | P2 | Spring-Arm, Head-Bob, FOV 킥, 스플라인 카메라 트랙 | 완료(스프링암 충돌 미확인) |
| **ECR-U04** | 물리·캐릭터 | P1 | CharacterVirtual 컨트롤러, 지형/메시 콜라이더 자동 생성 | 완료 |
| **ECR-U05** | 쿼리·하이라이트 | P1 | `ctx.raycast`, `ctx.overlapSphere`, Outline/Rim Highlight | 완료 |
| **ECR-U06** | 포토 모드 | P2 | TimeScale=0 자유 카메라, DoF/노출/필터, `ctx.captureScreenshot` | 완료(release 23ed0de 게임 확인) |
| **ECR-U07** | 세이브/설정 | P2 | 세이브 슬롯, 설정 영속화 | 완료 |
| **ECR-U08** | 접근성·마감 | P2 | 로딩 화면·비동기 스트리밍, 전체화면 전환, 프레임 페이싱, 색약·자막·멀미 완화 | 완료(전체 화면 exclusive 제외) |

> 위 ID 번호는 요청 항목 순서와 별개로 구현 단위로 분할한 것입니다. 포토 모드·접근성 세부는 U06, U08에 모읍니다.

## 상세

### ECR-U01 [P1] 런타임 선언적 UI / HUD 프레임워크 (ECR-07 확장)
- **레이아웃**: 해상도·DPI 대응 **앵커/피벗/마진/스택** 레이아웃, UI 스케일 옵션. 선언적 API 예: `ctx.ui.draw(tree)` 또는 JSON UI 에셋(`*.yun.ui.json`).
- **텍스트**: 한글·다국어 **SDF/MSDF 폰트 아틀라스**(런타임 글리프 캐시, 폴백 폰트 체인, 줄바꿈·정렬), 로케일 문자열 테이블.
- **월드 UI**: 월드→스크린 투영 **3D 인터랙션 프롬프트**(`[F] 감귤 수확`), 거리 페이드, 화면 가장자리 클램프(오프스크린 화살표).
- **위젯**: **나침반**(방위 눈금 + 목적지 마커), **미니맵**(상단 직교 렌더 텍스처 또는 사전 생성 맵 + 플레이어 아이콘), **포토 모드 뷰파인더 오버레이**(격자·수평선·초점 프레임), **토스트 알림**, **서브타이틀**.
- **수락 기준**: 1280×720~3840×2160에서 레이아웃 깨짐 없음, 한글 글리프 선명(확대 시 SDF), UI 패스 < 0.5ms.

### ECR-U02 [P1] 입력 시스템 (ECR-06 확장)
- `ctx.setMouseLocked(bool)` + `getMouse().dx/dy`(SDL3 Relative Mouse Mode), **감도·Y축 반전** 옵션.
- **SDL3 Gamepad** 지원(아날로그 스틱 데드존/커브, 트리거, 진동), 키보드·마우스·패드 공통 **Input Action System**: `ctx.input.action("interact")`, 컨텍스트 매핑(이동/UI/포토), **런타임 리바인딩** 및 저장(ECR-U07 연계), 입력 장치별 프롬프트 아이콘 전환.
- **수락 기준**: 패드·키보드 동시 연결 시 마지막 입력 장치로 프롬프트 자동 전환, 리바인딩이 재시작 후 유지.

### ECR-U03 [P2] 카메라 & 이동 게임필
- **Smooth Spring-Arm**(3인칭/포토 카메라 충돌 보정), **Head-Bob**(속도·지면 기반, 강도 슬라이더, 접근성 토글), **FOV 킥**(달리기/줌, `setCameraFov` 연계), **시네마틱 스플라인 카메라 트랙**(키프레임 위치·회전·FOV, 이징, 오프닝/엔딩 연출).
- **수락 기준**: 모든 효과가 개별 비활성화 가능, 프레임레이트 독립(dt 기반 감쇠).

### ECR-U04 [P1] 물리 · 캐릭터 컨트롤러
- **Jolt 기반 내장 `CharacterVirtual`**: 최대 경사각, 계단 오르기(step height), 슬라이딩, 점프/코요테 타임, 이동 플랫폼. 스크립트에서 `ctx.moveCharacter(velocity)` 형태로 사용.
- **콜라이더 자동 생성**: 지형 Heightfield, 정적 메시(Convex/Triangle) 자동 생성·캐시(ECR-G01 연계). 제주 돌담·건물·바위에 수동 콜라이더 지정 불필요.
- **수락 기준**: 35° 초과 경사 슬라이드, 계단 20cm 자동 오르기, 얇은 담장 관통 없음.

### ECR-U05 [P1] 쿼리 API & 인터랙션 하이라이트
- **API**: `ctx.raycast(origin, dir, maxDist, layerMask)` → `{ hit, entity, point, normal, distance }`, `ctx.overlapSphere(center, radius, layerMask)`, 레이어/태그 마스크.
- **하이라이트**: 시선 포커스 대상에 **Outline**(스텐실/제이콥 플러딩) 또는 **Rim Highlight** 머티리얼 파라미터 + `ctx.setHighlight(entity, on)`.
- **수락 기준**: 시선 중심 레이캐스트로 상호작용 대상 선택, 하이라이트가 TAA 후에도 안정적.

### ECR-U06 [P2] 포토 모드 & 유저 편의
- **일시정지**: `ctx.setTimeScale(0)`에서도 렌더·입력·자유 카메라는 동작(스크립트 업데이트의 unscaled dt 분리).
- **조절**: 자유 카메라(이동·롤·FOV), DoF(초점·조리개), 노출 EV, 필터(3D LUT, ECR-G08 연계), UI 숨김.
- **저장**: `ctx.captureScreenshot({ width, height, format: "png", hideUI })`(고해상도 타일 렌더 또는 오프스크린 렌더 타깃), 저장 경로 `Pictures/Walking_Simulator_TestGame/`.
- **수락 기준**: 4K PNG 저장 시 프레임 멈춤 후 즉시 복귀, UI 숨김 옵션 동작.

### ECR-U07 [P2] 세이브/로드 · 설정 영속화
- **세이브**: 프로젝트별 로컬 슬롯(`%LOCALAPPDATA%/Walking_Simulator_TestGame/saves/`), JSON + 선택적 암호화/체크섬, 버전 필드와 마이그레이션 훅, 원자적 쓰기(임시 파일 → rename).
- **설정**: 그래픽 프리셋, 해상도, 볼륨, 마우스 감도, 키 바인딩 저장. API: `ctx.save.write(slot, data)`, `ctx.save.read(slot)`, `ctx.settings.get/set`.
- **수락 기준**: 강제 종료 중에도 세이브 파일 손상 없음, 설정이 재실행 후 반영됨.

### ECR-U08 [P2] 접근성 및 완성도 마감
- **로딩**: 로딩 화면 + **비동기 에셋 스트리밍**(프레임 히치 제거, 진행률 API).
- **창/성능**: 전체화면/보더리스/창 모드 전환, **VSync·FPS 상한**(프레임 페이싱, 프레임 타임 안정화).
- **접근성**: **색약 필터**(Protanopia/Deuteranopia/Tritanopia 시뮬레이션·보정), 자막 크기·배경 불투명도, **모션 멀미 완화**(FOV/Head-Bob/Motion Blur 개별 토글), 입력 홀드↔토글 전환.
- **수락 기준**: 모든 옵션이 설정 메뉴에서 즉시 적용되고 저장됨.

---

# Part 4. 권장 구현 로드맵 (Phase별 우선순위)

## Phase 1 — 단기 (Immediate): 버그 수정 & 플레이어 UX 기반
| 순서 | 항목 | 이유 |
| :---: | :--- | :--- |
| 1 | ECR-01, ECR-02 | P0/P1 버그. 오디오·입력 신뢰성 확보 |
| 2 | ECR-03, ECR-06(→U02), ECR-07(→U01) | 스크립트 제어, 마우스 락, HUD. 플레이 가능한 최소 UX |
| 3 | ECR-U04, ECR-U05 | 캐릭터 컨트롤러·레이캐스트. 상호작용 기반 |
| 4 | ECR-08, ECR-09, ECR-10 | 개발 생산성·애셋·톤 개선 |
| 5 | ECR-U07, ECR-U02(게임패드) | 세이브·설정·입력 완성도 |

## Phase 2 — 중기 (Visual Leap): 지형·바다·식생·카메라
| 순서 | 항목 | 이유 |
| :---: | :--- | :--- |
| 1 | ECR-04, ECR-G01, ECR-G02 | 지형 디테일이 체감 품질을 좌우 |
| 2 | ECR-G03, ECR-G04 | 식생 밀도·바람·투과로 실사감 상승 |
| 3 | ECR-05, ECR-G05, ECR-G06 | 제주 핵심 자원인 바다 |
| 4 | ECR-G08, ECR-U03, ECR-U06 | 시네마틱 카메라·포토 모드 |
| 5 | ECR-U01(위젯 확장), ECR-U08 | UI 완성·접근성 |

## Phase 3 — 장기 (Open-World AAA): 구름·스트리밍·HLOD
| 순서 | 항목 | 이유 |
| :---: | :--- | :--- |
| 1 | ECR-G07 | 볼류메트릭 구름·동적 대기. 비용이 크므로 Phase 2 이후 |
| 2 | ECR-G09 | World Partition·HLOD·Decal·Material Layering |
| 3 | ECR-G10 | 사운드스케이프 |
| 4 | RT 반사/RT-GI 품질 확장 | 상위 옵션, 성능 예산 확인 후 |

## 의존 관계 요약
- ECR-01 → ECR-G10
- ECR-03 → ECR-G07(`setLight`), ECR-U03(`setCameraFov`)
- ECR-04/05 → ECR-G01~G05
- ECR-U04 ← ECR-G01(지형 콜라이더)
- ECR-U02 → ECR-U07(리바인딩 저장)
- ECR-G08 → ECR-U06(포토 모드 DoF/LUT)

## 완료 처리
각 ECR 항목이 구현·테스트되면 상단 요약 표의 `상태`를 `완료`로 갱신하고, 모든 항목 완료 시 파일 메타데이터(`상태`, `완료일`, `검증 메모`)를 채워 `docs/engine_requests/done/`으로 이동합니다.
