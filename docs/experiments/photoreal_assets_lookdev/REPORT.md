# 포토리얼 에셋 교체 + 룩뎁 (브랜치 peace03/photoreal-assets-lookdev)

오너 피드백: "오두막이 너무 짜치는데, 경로 D(14/14)처럼 실사 퀄리티가 나오게 오브젝트와 환경을 끌어올려라."
기준 커밋 `76590a7`, 엔진 `7edee15`(Phase B 묶음1). 출처·라이선스: [`../../PHOTOREAL_ASSETS.md`](../../PHOTOREAL_ASSETS.md).

## 한 일

| 영역 | 전 | 후 |
| --- | --- | --- |
| 오두막 재질 | 512px 절차 텍스처(`basalt`·`thatch`·`wood`·`plaster`·`bark`) | Poly Haven CC0 2k PBR(노멀·ARM, AO 는 알베도에 곱함) 6종. 초가는 황금빛으로 보정 |
| 돌담 292칸 | 타원체 덩어리 3단 | rock_07 스캔 돌 3단 쌓기(돌 하나 320삼각형, 노멀맵이 결을 담당) |
| 바위 224개 | 변형 3종 타원체 | rock_07·rock_moss_set_01 스캔(1,600~1,800삼각형) |
| 옹기·선반 소품 | 회전체 항아리 | ceramic_pot·planter_pot_clay 스캔 |
| 나무 | 곶자왈 활엽수·동백: 절차 카드 잎 | island_tree_01~03 스캔(실제 잎 메시, 줄기·가지 PBR) |
| 바위-지형 이음새 | 바위 밑동에 선이 보임 | `part_materials` + `terrain_blend_height_m 0.35`(Height-Lerp) + 약한 이끼 |
| 태양·대기 | 고도 24°, 평평한 오후광, 안개 0.0032 | 고도 15°·방위 232°(긴 그림자·림라이트), 안개 0.0042 + 공기 원근·높이 안개·하늘빛 안개·미세 그림자·따뜻한 화이트밸런스·비네팅(경로 D 설정). 시작 시각 16:20 |
| 나뭇잎 소리 | `proc:leaves` 옛 체인 기준 볼륨 0.07 | 새 체인은 같은 강도에서 RMS 약 0.6배(엔진 LOG 표) → 볼륨 0.11, density 0.7 |
| 충돌·음향 | (원래 문제 없음) | 스캔 메시 때문에 정적 콜라이더가 40만 삼각형을 넘어 줄임: 돌담=상자, 바위=저폴리, 나무 줄기=육각기둥 → 26만 |

엔진: 기존 빌드(`72bfba8`)가 `7edee15` 미만이라 `git pull --ff-only` 후 **기존 build/windows-msvc-release 에서 증분 빌드**(새 클론·클린 빌드 없음, 398개 단위; 첫 시도는 병렬 빌드 충돌로 한 번 실패 후 재실행). 엔진 소스는 수정하지 않았다.

## 가드레일

| 기준 | 결과 |
| --- | --- |
| 1080p급 p50 ≤ 15.0 ms (현재 12.93) | `capture_views --perf 300`, 32개 시점 중앙값 **p50 12.71 ms**, p95 중앙값 14.68, GPU p50 10.62. 시점별 최악: orchard_rows 15.67, hut_enter_front 14.23·hut_side 14.40·baengnokdam_rim 14.93 (근경 LOD0 나무가 겹치는 자리). 기준 12.93은 이전 기록값이라 같은 조건 재측정은 아님 |
| 검증 오류 0 | 검증 레이어 켠 전체 시점 촬영·창 모드 플레이 모두 `vulkan_errors` 0, 재질 경고 0 |
| 창 모드 WASD 진입·이동 | `tools/playtest/h_hut.mjs`: 올레 → 돌담 틈 → 문 앞 → 실내 도달(-447.9, 181.8). 야외 평균 0.0403 → 실내 0.00072 = **약 -35 dB 유지**. 로그 경고는 기존 `dynamic_sky overrides environment_hdri` 1줄뿐 |
| 단위 테스트·tsc | `python -m unittest discover -s tools -p "test_*.py"` 12/12, `node tools/engine_root.mjs tsc` 통과 |

## 전/후 캡처 (절대 경로, 오너 승인 전까지 삭제하지 않음)

기준 폴더: `C:\Users\yph20\orca\workspaces\Walking_Simulator_TestGame\photoreal-assets-lookdev\out\`

- 좌우 비교(왼쪽 전, 오른쪽 후) `out\compare\<시점>.jpg` — 오두막 외관 `hut_enter_front.jpg`·`hut_front.jpg`·`hut_window.jpg`, 오두막 실내 `hut_interior.jpg`·`hut_interior_shelf.jpg`, 해안 `hyeopjae_edge.jpg`·`palm_beach.jpg`, 숲 `gotjawal.jpg`·`orchard_rows.jpg`·`halla_forest.jpg`·`camellia.jpg`, 돌담·바위 `wall_close.jpg`·`rock_close.jpg`·`hareubang.jpg`, 시작점 `spawn.jpg`
- 원본: 전 `out\views\before\<시점>\lit.png`, 후 `out\views\after\<시점>\lit.png`, `out\views\after\summary.json`(비교·재질 경고·오류 수), 성능 `out\views\perf_after\summary.json`
- 창 모드 플레이 스크린샷: `out\playtest\photoreal_hut2_0*.png`
- 저장소에 요약 6장: `docs/experiments/photoreal_assets_lookdev/shots/`

## 솔직한 한계 (후속 제안)

경로 D(14/14)급에는 아직 못 미친다. 이번 범위는 "오두막·돌담·바위·옹기·활엽수"이고, 다음이 그대로 남아 눈에 띈다.

1. **야자수·귤나무·잔디·억새**: Poly Haven 에 CC0 야자·억새 스캔이 없다(경로 D 는 침엽수 스캔 사용). 억새는 이삭 카드 텍스처가 거칠다. 후속: ambientCG·Quixel 대체 출처 확인 또는 침엽 대신 `grass_medium_01`/`grass_bermuda_01`(CC0 모델) 클럼프로 FoliageField 억새·잔디 교체.
2. **해변 소품**: 소라·진주·바구니·테왁·테우는 상호작용 판정과 모양이 묶여 절차형 그대로(흰 덩어리처럼 보이는 소라가 해안 컷에서 가장 눈에 띔).
3. **지붕 형태**: 초가 지붕이 아직 매끈한 반구라 "벙커" 느낌이 남는다. 처마·용마루·새끼줄 격자는 별도 모델링(Blender)이 필요.
4. **나무 잎 밀도**: 근경 나무는 잎 12% 솎음·2.35배 확대라 빈틈이 보인다. LOD0 를 올리면 `orchard_rows` p50 이 15 ms 를 넘는다. 비용을 낼 의향이면 LOD0 거리 단축과 맞바꿔 조정.
5. 하늘·원경 안개 층(`LocalFogVolume` 호수 안개·계곡 안개, 경로 D 의 저안개 볼륨)은 넣지 않았다. 어려운 룩뎁 디버깅(지면 색·잔디 질감·톤매핑 대비)이 필요하면 **Opus high** 세션을 제안한다.
6. 저장소 용량: 식생 glTF 가 스캔 나무로 커졌다(`assets/meshes` 약 80 MB, 텍스처 79 MB). 필요하면 잎 솎음 비율을 낮추거나 `.bin` 을 Git LFS 로 옮긴다.

## 재현

```powershell
python tools/polyhaven_fetch.py                       # 받기 + 굽기 + Blender 줄이기 (Blender 5.2 필요)
python tools/generate_jeju_world.py --fast             # glTF·씬 재생성 (약 1분)
node tools/capture_views.mjs --views all --out out/views/after --compare out/views/before
node tools/playtest/h_hut.mjs <태그>                    # 창 모드 WASD 진입 검증
```
