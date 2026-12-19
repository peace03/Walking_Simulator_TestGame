# 엔진 72bfba8 신기능 전면 통합 (JEJU OLLE)

브랜치 `peace03/engine-integration-2026-features` (main 병합·푸시 안 함). 2026-12-19, RTX 3070 Laptop, Release, 1080p(`--width 1920 --height 1080`).

## 엔진 빌드 (왜 빌드했나)

- 기존 엔진 빌드(12-15, `3f7ef76` 계열)에는 신기능 문자열이 0건이었다(`rock_detail`, `probe_gi_enabled`, `proc:` 등). 72bfba8 이상 빌드가 없어서 새 클론 없이 `C:/project/game/YunReal` 을 `origin/main 72bfba8` 로 `git merge --ff-only` 한 뒤 기존 `build/windows-msvc-release` 를 증분 빌드했다(1380 단계, 테스트 포함 약 10분, Rust 아님·공용 cargo 사용 없음).
- `yunreal.local.json`(git 무시)이 이 경로를 가리킨다. 빌드 폴더는 엔진 폴더 안의 기존 `build/` 이고 이 작업이 새로 만든 것은 없다.

## 적용 내역 (스위치: `tools/engine2026.py` 의 `FEATURES`)

| 영역 | 기능 | 적용 | 비고 |
| :-- | :-- | :-: | :-- |
| 자연물 | GPU 베지어 풀 `GrassField` (jeju_land, 24/m², 반경 26 m, 레이어 0·1) | 켬 | 기존 `FoliageField` 잔디 메시와 병용. 스크린샷 `gotjawal`·`orchard_close` 에서 잔풀이 눈에 띔 |
| 자연물 | 나무 Pivot 계층 바람 `pivot_wind` (나무 4종 × 변형) | 켬 | 엔진이 로드 때 피벗을 자동으로 굽는다(에셋 변경 없음). 정지 화면으로는 차이를 판별 못 함 |
| 자연물 | 잎 역광 SSS `foliage_transmission 0.4` | 켬 | `orchard_close`·`gotjawal` 에서 잎이 밝고 노랗게 비침 |
| 자연물 | 바위-지형 Height-Lerp / POM / 젖음 | 미적용 | 소품 재질이 glTF 에 구워져 `terrain_blend_*`·`parallax_*`·`height` 를 못 건다(ECR-G15). 비 장면 없음 |
| 자연물 | 폭포 Waterfall + `proc:waterfall` | 껐음 | 백록담 화구벽(56°)에 만들었지만 불투명 크림 막대로 보여 제거(ECR-G17) |
| 자연물 | FFT 바다 마감 | 이미 적용 | 직전 작업(`fft_ocean_jejuolle`)에서 JONSWAP·fetch 120·detiling 1·shallow 3 |
| 조명 | 프로브 GI(DDGI) `probe_gi_enabled`, 세기 2.0 | 켬 | 세기 1.0 은 그늘이 이전보다 어둡고 푸름 → 2.0 으로 보정(ECR-G14) |
| 조명 | ReSTIR DI `many_lights_enabled`, 후보 8 | 켬 | 점광 9개(봉수대 6·등대·소원·감귤 등불). 이 장면은 광원이 적어 고정 비용 대비 이득이 작음 |
| 사운드 | 비동기 파이프라인 + 광선 음향 + HRTF | 켬 | `acoustics` 는 박스 콜라이더만 봄 → 이 게임(mesh 콜라이더)에선 효과 미미(ECR-A01) |
| 사운드 | `proc:` 절차 소리 5종 연결 | 켬 | 아래 표 |
| 마감 | 필름 그레인 0.2, 색수차 0.002 | 켬 | |
| 마감 | `rock_detail`(암벽 층리·절리) | 껐음 | 백록담 화구벽에서 등고선 띠로 보임(1.0/0.6/0.4 모두, `shots/rock_detail_crater_off_0.6_0.4.jpg`). ECR-G16 |
| 마감 | 절차 데칼 220개(돌담 73·오두막 9채×8·바위 90 안팎) | 켬 | 이끼·균열은 보이나 어두운 현무암 벽의 물 얼룩은 거의 안 보임(ECR-G18). 비용 약 0.03 ms |
| 마감 | 오두막 창 인테리어 매핑 | 켬 | 별도 유리판 엔티티 18개(`window_pane.gltf` + `materials/window_interior.yun.mat.json`), 환경 glTF 창 앞 5 mm |
| 마감 | `surface_detail` | 껐음 | 엔진 문서대로 이득 < 비용(+0.14 ms GPU, 단독 측정). 옵션으로만 둠 |

## 음향 연결 내역

| 소리 | 엔티티 | 위치 | 구동 |
| :-- | :-- | :-- | :-- |
| 바람 침대 `proc:wind` (AmbientLayer, 볼륨 0.2) | `jeju_wind` | 전역 | 같은 엔티티 `WindSettings.strength/gust` |
| 파도 `proc:waves` ×6 (공간, 볼륨 0.35, 반경 10~160 m) | `sound_waves_1..6` | 협재 해안 3(−498,157)(−426,149)(−490,61), 섭지코지(408,350), 성산(638,52), 비양도(−674,−112) | 파고·파장·풍속은 클립에 고정(`wind_speed=9`, `wave_height=0.9`) — 엔진이 같은 엔티티 `WaterSurface` 만 읽음(ECR-A03) |
| 곶자왈 잎 `proc:leaves` ×8 (공간, 볼륨 0.4, 5~45 m) | `sound_leaves_1..8` | 곶자왈 숲 나무 수관(간격 28 m 이상) | `WindSettings.strength` |
| 발걸음 `proc:footsteps` (비공간, 볼륨 0.5) | `player_body` | 플레이어 | 캐릭터 이동량으로 보폭마다. `hardness 0.4` 고정(ECR-A02) |
| 폭포 `proc:waterfall` | 제거 | — | 시각 불량으로 같이 뺌 |

음량은 처음(볼륨 1.0 등)에 오디오 세션 피크가 0.48~0.72 로 시끄러워 위 값으로 낮췄다(최종 평균 피크 0.14~0.19, 이전 톤 소리 0.02~0.03). 귀로 음색·거리감을 확인하지는 못했다(피크 메터만).

## 성능 (1080p, `--no-validation`, 같은 프로세스에서 교대 측정, 장면 로드 후 120프레임 워밍업 제외)

### 헤드라인: 전체 적용 전/후 (13시점 × 4라운드 × 200프레임, 시점 중앙값의 중앙값)

| | p50 | p95 | GPU | 시점별 p50 범위 |
|---|---|---|---|---|
| 전(신기능 전부 끔) | 10.06 ms | 11.03 ms | 8.27 ms | 8.4~10.8 |
| 후(최종 장면) | **12.27 ms** | **13.34 ms** | 9.95 ms | 10.4~14.0 |

- 목표 충족: 1080p 중앙값 ≤ 16.67 ms ✓, 권장 ≤ 15.0 ms ✓(최악 시점 p50 14.0, p95 중앙값 13.3). 비용은 +2.2 ms(+22%).
- 시점별 표는 `data/perf_final.json`. 시점별 p95 가 16.67 을 넘는 곳은 `spawn` 한 곳(17.8 ms)뿐이고 로드 직후 첫 시점의 hitch 가 섞인 값이다(라운드마다 첫 시점). 나머지는 최대 15.6 ms(halla_forest).
- 패스별(GPU ms, 전→후): DDGI 합계 약 1.49(trace 0.61, update_dist 0.32, update_irr 0.20, upsample 0.20, sample 0.15), ReSTIR 합계 약 0.62, 데칼 `pbr_decals` 0.03. 패스 합 7.27→8.88 ms.
- 주의: 같은 장면의 절대 p50 이 실행마다 8.3~12.6 ms 로 흔들렸다(노트북 GPU 클럭·다른 작업). 비교는 같은 프로세스에서 교대한 값의 차이만 신뢰한다. 전/후 비율은 일정했다(1.22~1.35).

### 기능별 켜기 전/후 (Δ = 같은 실행 안의 기준 장면 대비, ms)

(1) 이전 장면에 기능 하나만 켬 (`data/step1_single_features_perf.json`, 23시점 × 2라운드, 기준 p50 9.19 / GPU 7.62):

| 기능 | Δp50 | ΔGPU |
|---|---|---|
| 프로브 GI(세기 1) | +1.01 | +0.66 |
| ReSTIR 다중 광원 | +1.48 | +0.90 |
| 잎 SSS | +0.19 | +0.07 |
| 마감 묶음(rock_detail 1.0 + 그레인 + 색수차) | −0.03 | +0.06 |
| surface_detail | +0.16 | +0.14 |

(2) 최종 장면에서 하나씩 끔 (`data/perf_final.json`, 13시점 × 2라운드. 음수 = 그 기능의 비용):

| 끈 기능 | Δp50 | ΔGPU | 측정 묶음 |
|---|---|---|---|
| 프로브 GI | −0.73 | −0.66 | perfF2 (기준 12.07) |
| ReSTIR | −1.13 | −1.09 | perfF2 |
| 그레인·색수차 | +0.12 | +0.25 | perfF2 (잡음 수준) |
| 잎 SSS | +0.62 | +0.04 | perfF2 (잡음 수준) |
| GrassField | −0.41 | −0.22 | perfB1 (직전 장면, 기준 12.68) |
| 데칼 220개 | −0.80 | −0.57 | perfB1 (패스 측정은 0.03 ms 라 잡음 섞임) |
| Pivot 바람 | −0.03 | −0.11 | perfC1 (직전 장면, 기준 12.03) |
| 인테리어 창 | 측정 못 함 | | 아래 ECR-R01 (DeviceLost) |

- 예산 판단: 합계가 목표 안이라 켠 기능을 낮추거나 끄지 않았다. 끈 것(폭포·rock_detail·surface_detail)은 성능이 아니라 시각 불량/이득 부족 때문이다.
- 이 변형 측정은 한 프로세스에서 `scene.load` 를 반복할 때 인테리어 판을 뺀 변형에서 간헐적 `ErrorDeviceLost` 가 나서(엔진 요청 ECR-R01) 변형 묶음을 3개씩 따로 돌렸다. 묶음 간 절대값은 비교하지 않는다.

## 전/후 스크린샷 (같은 시점, 1920x1080·32프레임 TAA, 왼쪽 전 / 오른쪽 후)

`shots/<시점>_before_after.jpg` 18장 + `shots/rock_detail_crater_off_0.6_0.4.jpg`. 픽셀 차이는 `data/shots_diff.json`.

- `gotjawal`·`orchard_close`·`spawn`: GPU 풀 잔디 증가, 잎 역광 투과로 수관이 밝고 노랗게, 오두막 균열 데칼.
- `hut_front`·`hut_window`·`hut_wall_close`: 창에 통나무 방·커튼·가구가 보임(전: 평평한 발광 사각형).
- `wall_close`·`rock_close`: 이끼·균열 데칼.
- 전반적으로 그늘 면이 이전보다 푸르다(프로브 GI, ECR-G14). 세기 2.0 으로 밝기는 맞췄지만 색은 하늘색으로 치우친다. 취향이 갈릴 수 있어 오너 판단 사항.
- 알려진 불량: 어두운 현무암 오두막 벽의 물 얼룩 데칼은 거의 안 보임.

## 검증

- 검증 레이어 켠 캡처 3회(18시점): Vulkan 오류 0, 재질 경고 0.
- 실제 창 모드(1600x900, 검증 레이어 켬, `tools/playtest/g_engine2026.mjs`, `playtest/g_result.json`): W 4초 전진 15.7 m, D 스트레이프 6.3 m, 지역 이동 6(백록담)·2(과수원) 도착, Vulkan 오류 0, 재질 경고 0, 경고 1줄(`dynamic_sky overrides environment_hdri`, 의도된 기존 경고). 창 캡처 `playtest/g0*.jpg`.
- `python -m unittest discover -s tools -p "test_*.py"` 12개 통과.

## 재현

```powershell
python tools/generate_jeju_world.py --fast                       # 장면 재생성 (FEATURES 스위치 반영)
# 전/후: 변형 old_scene = 신기능 전부 끔(같은 장면)
node tools/capture_views.mjs --out out/after --only spawn,choga --width 1920 --height 1080 --frames 32 --variants docs/experiments/engine_integration_2026/variants.json
node tools/capture_views.mjs --out out/before --apply old_scene --only spawn,choga --width 1920 --height 1080 --frames 32 --variants docs/experiments/engine_integration_2026/variants.json
node tools/capture_views.mjs --out out/perf --only spawn,choga,orchard --perf 200 --rounds 4 --frames 2 --perf-variants scene,old_scene --variants docs/experiments/engine_integration_2026/variants.json
python tools/perf_table.py out/perf/summary.json
node tools/playtest/g_engine2026.mjs                              # 실창 WASD + 음향 메터
```

`capture_views.mjs` 에 `--variants`(태그 → 엔티티별 필드 덮어쓰기, `__remove_tag:`·`__foliage_species` 특수 키), `--apply`, `--perf` 1080p 고정을 추가했다.

## 남은 과제

- 엔진 요청 9건: `docs/engine_requests/pending/2026-12-19_1030_engine_72bfba8_integration.md`.
- 바위-지형 블렌드·POM·젖음은 소품 재질을 glTF 가 아니라 `.yun.mat.json` 으로 걸어야 가능(ECR-G15). 비 연출이 없어 이번엔 미적용.
- 폭포는 수직에 가까운 절벽(섭지코지 주상절리 등)에 다시 시도할 수 있다.
- 귀로 하는 음향 튜닝(파도 파고·발걸음 경도), 광선 음향은 박스 콜라이더 추가가 필요(ECR-A01).
- 프로브 GI 의 푸른 그늘을 오너가 받아들일지 결정. 싫으면 `FEATURES["probe_gi"]=False`(−0.7 ms).
