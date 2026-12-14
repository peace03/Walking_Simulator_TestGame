# 실험 F — 식생 잔여 그래픽 결함 마감

엔진 688319f (공용 C:/project/game/YunReal). 같은 시점(`tools/capture_views.mjs`)으로 전·후 비교.

## 바뀐 점
1. **동백 윤곽**: 수관 카드 배치를 `_crown(... shell_r=(0.4, 0.72), tilt=14)` 로 안쪽으로 모으고(바깥 껍질 반경 1.0 -> 0.72, 카드 기울기 ±32 -> ±14°),
   수관 타원체를 (1.35,1.6) -> (1.55,1.7), 카드 80 -> 150 장(크기 0.8 -> 0.78)으로 키워 크기·덩어리는 유지. 윤곽 밖으로 삐져나와 옆으로 선 카드 조각이 사라짐. 감귤·곶자왈 수관(기본 인자)은 그대로.
   LOD0 698 -> 978 tris, LOD1 658 tris (동백 32그루).
   `camellia.jpg` (왼쪽 전 / 오른쪽 후).
2. **억새**: 평면 카드 14장(84 tris) -> 끝이 뾰족한 휜 잎 띠 20장 + 이삭 카드 6장(196 tris), LOD1 92 tris(30 m 이후, `lod1_mesh`).
   텍스처는 잎 띠(왼쪽 반, 밑동 짙은 녹색 -> 끝 황금빛, 세로 결·잎맥·V 법선)와 이삭(오른쪽 반, 줄기+깃털)으로 새로 구움. 인스턴스 수는 그대로(1620 배치 + 마스크 산포).
   `eulalia_close.jpg`, `eulalia_far.jpg`.
3. 엔진 요청서: `docs/engine_requests/pending/2026-12-14_1350_foliage_impostor_shadow_palm_shading.md` (ECR-G11 임포스터 줄기 밑 그림자, ECR-G12 야자 유리 셰이딩, 전 스크린샷 `before_*.jpg`).
4. `tools/engine_root.mjs`: `tsc` 가 더는 `.yunreal-engine` 링크를 만들지 않고(`out/tsconfig.check.json`), `unlink` 명령과 정리 전 링크 끊기 경고(AGENTS.md·도구 출력) 추가. 링크는 IDE 용 선택 사항.
5. `capture_views.mjs` 시점 3개 추가: `palm_close`, `palm_far_shadow`, `saebyeol_close`.

## 측정 (`summary_perf_after.json`: 시점 4곳 x 300프레임 x 3라운드, 검증 레이어 끔)
- p95: spawn 7.5 / orchard_close 9.0 / camellia 8.4 / saebyeol_close 7.9 ms (p95 중앙값 7.4, 최대 9.0) — 16.67 이하.
- 측정 당시 부하: CPU 약 35 %, GPU 다른 프로그램(브라우저 등) 포함 약 20~50 %. 앞선 8시점 2라운드 측정에서는 한 번 spawn p95 33 ms 가 나왔으나 같은 조건의 재측정(3라운드)에서 사라진 외부 부하성 스파이크.
- 재질 경고 0, Vulkan 에러 0. 테스트(python 12, node 5) 통과, `engine_root.mjs tsc` 통과.
- 한계: 변경 전 p95 는 같은 조건으로 재지 않음(전 스크린샷만 있음).

## 엔진 e46b306 (ECR-G11 임포스터 밑동 그림자, ECR-G12 야자 잎 셰이딩) 반영 후 확인
엔진은 공용 C:/project/game/YunReal (Release 빌드 완료, 이 작업에서 빌드 안 함). 같은 시점·1280x720 으로 `after_palm_*.jpg` 촬영.
- 밑동 그림자 (`before/after_palm_far_shadow.jpg`): 100 m 밖 임포스터 야자의 줄기 밑 그림자 누락이 눈에 띄게 달라지진 않음(이 시점은 차이가 미세). 줄기 밑동 접지감은 동일 수준으로 유지, 회귀 없음.
- 잎 색 (`before/after_palm_close.jpg`): 감기 불신 잎의 뒷면 법선이 고쳐져 중앙 엽축이 검정 -> 황금색, 잎 전체가 파란 유리빛에서 푸른 기가 줄고 녹색이 돎.
- 게임 쪽 조정(`after_palm_close_tex.jpg`): `tools/jeju_textures.py` `tex_palm` 소엽 폭 0.30 -> 0.40 (소엽 틈 40 % -> 약 20 %), 알베도 알파만 재생성. 잎이 더 녹색으로 보임. alpha_cutoff 는 0.5 유지.
- 남은 문제: 근경 잎이 여전히 점묘(디더)처럼 반투명하게 비침. UV 3:1 로 늘어난 소엽 줄무늬가 mip 에서 알파 평균이 cutoff 근처가 되는 것으로 보이며, 텍스처 쪽 한계라 엔진 측(알파 커버리지 보존 mip 등) 확인 필요.
- 성능(spawn·halla_forest·palm_close·palm_far_shadow, 300프레임 x 2라운드, 검증 레이어 끔): p95 최대 7.9 ms (중앙값 7.2) <= 16.67. 재질 경고 0, Vulkan 에러 0. 일시 스파이크(max 23~39 ms)는 외부 부하성, p95 에는 영향 없음.

## 동백 윤곽 카드 조각 마감 (엔진 e46b306)
원인: 수관 카드가 껍질 반경 0.72 까지 놓이고 한 변이 0.78x(0.75~1.2) 라 카드 절반이 윤곽 밖으로 나가, 좌우 가장자리에 작은 조각으로 보임.
수정(`tools/jeju_props.py camellia_tree`): 카드 150 -> 190 장, 크기 0.78 -> 0.66, 껍질 반경 (0.4,0.72) -> (0.3,0.56), 기울기 ±14 -> ±10°. alpha_cutoff 0.5·LOD 거리는 그대로.
`camellia_cards.jpg` (왼쪽 전 / 오른쪽 후): 좌우 조각 제거, 윤곽이 매끈해짐. 수관이 약간 작아 보이고 가지 밑동이 더 드러남.
측정(camellia + halla_forest, 300프레임, `--perf`): p95 중앙값 7.59 / 최대 8.04 ms (<=16.67), 재질 경고 0, Vulkan 에러 0.

## 엔진 c40b515 (ECR-G13 알파 mip 커버리지) 반영 후 확인
엔진은 공용 C:/project/game/YunReal (c40b515, Release 빌드 완료, 이 작업에서 빌드 안 함). 같은 시점·1280x720.
- 엔진만 반영 (`after2_palm_close.jpg` vs 이전 `after_palm_close_tex.jpg`): 점묘 반투명이 거의 그대로(평균 픽셀 차 3/255). 소엽 틈 20 % 텍스처에서는 효과가 작았음.
- 텍스처 조정 (`after3_palm_close.jpg`): `tools/jeju_textures.py tex_palm` 소엽 폭 0.40 -> 0.46 (몸통 틈 약 8 %), 알베도 알파만 재생성. 하늘 비침·점묘가 거의 사라지고 잎이 꽉 찬 녹색 면으로 보임(가장자리에 미세한 알갱이만 남음).
- 먼 잎 그림자 (`after2/after3_palm_far_shadow.jpg`): 임포스터 야자 수관이 과하게 꽉 차지 않고 소엽 결이 남음. 그림자 이상 없음.
- 성능(palm_close·palm_far_shadow·spawn·camellia·halla_forest, 300프레임 --perf): p95 최대 7.9 ms (중앙값 6.5~7.0) <= 16.67. 재질 경고 0, Vulkan 에러 0. max 17~22 ms 는 일시 스파이크.
- 남은 문제: 잎 가장자리에 미세 알갱이(TAA 노이즈) 잔존. 소엽 결이 줄어 잎이 약간 밋밋함.
