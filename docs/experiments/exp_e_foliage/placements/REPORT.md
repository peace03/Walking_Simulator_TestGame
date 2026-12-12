# 실험 E 후속: 엔진 새 식생 기능으로 우회 걷어내기

엔진 `C:/project/game/YunReal` `43ea4db` Release(빌드 없음), RTX 3070 Laptop.
`node tools/capture_views.mjs --out <dir> [--compare <before>] --perf 300 --rounds 2` (18시점).

## 바뀐 점

- 자리: 엔진 산포 거울(`tools/foliage_scatter.py`)과 배치 마스크 B·A 채널 칠하기를 없애고, 레이아웃의 나무·큰 억새 다발
  자리·yaw·크기를 종마다 `FoliageSpecies.placements` 로 그대로 넣는다(`density_per_m2: 0`, y 0 = 지형 표면, 변형 = 순번 % 변형 수).
  빠졌던 옛 자리가 모두 돌아왔다: 감귤 196, 동백 64, 야자 40, 활엽수 380, 억새 다발 1,620 = 2,300(전 2,186).
  엔진 instance 수 228,348 = 잔디·억새 226,048 + 2,300 으로 정확히 일치. 충돌 줄기·감귤 열매도 같은 자리(반올림한 자리 값)를 쓴다.
- 재질: 나무 종의 `material`(줄기·잎 공통 반투과)을 없애고 `part_materials` 로 잎 부분(`leaf_tangerine`·`leaf_camellia`·
  `leaf_forest`·`palm`)에만 `materials/foliage_leaf.yun.mat.json`(옛 foliage_tree, 반투과 0.45)을 준다. 줄기는 glTF 재질 그대로.
  줄기 반투과를 막던 COLOR_0.a = 0 우회를 걷어 A 는 모두 1.
- 노드 변환: 식생 glTF 21개(나무 LOD0/LOD1 20 + 잔디·억새 다발) 모두 노드 하나·변환 없음이라 엔진 43ea4db 의 노드 변환 적용으로
  모양이 바뀌지 않는다(테스트로 고정).
- 정리: `foliage_scatter.py`, 후보 캐시 `out/foliage_cache/`(89MB), `FOL_PICK_M`·`FOL_DENSITY`·`FOL_MAX`·채널·크기 범위,
  산포 거울 테스트 3개를 지우고 자리·부분 재질 테스트 2개로 바꿨다.

## 수치 (13+5시점 × 300프레임 × 2회, 검증 레이어 OFF)

| | p50 | p95 중앙값 / 상한 | 16.6ms 초과 | GPU p50 |
| --- | --- | --- | --- | --- |
| before (마스크 우회) | 9.78 | 65.32 / 214.76 | 1,991 / 10,800 | 3.65 |
| before, 식생 그림자 끔 | 8.97 | 47.47 / 129.60 | 1,492 | 3.22 |
| after (placements) | 8.66 | 11.01 / 44.38 | 480 / 10,800 | 3.59 |
| after, 식생 그림자 끔 | 7.30 | 9.33 / 10.61 | 10 | 3.79 |

측정 당시 부하(`nvidia-smi` 컴퓨트 앱): before 19:37 = Unity 편집기 2개 + 다른 워크트리의 `yr_rt_gi_tests`(Debug),
after 19:59~20:04 = Unity 편집기 3개, 끝날 때 `yr_pbr_tests`(Debug) 시작. 프레임 시간은 부하가 지배해 전후 비교가 안 된다.
부하에 덜 민감한 GPU p50 은 3.65 → 3.59ms(나무 114그루 늘어남)로 같은 수준. 유휴 재측정은 03:00 예정분으로 넘긴다.
재질 경고 0, Vulkan 에러 0(전후 모두, 검증 레이어 로드 확인).

## 비교 이미지

`compare_trees_near.jpg`(감귤 근경·과수원 열·동백·야자), `compare_trees_mid.jpg`(곶자왈·새별오름·한라 숲·과수원).
나무가 엔진 후보 자리(≤2m 어긋남, 엔진 난수 yaw·크기)에서 레이아웃 자리·yaw·크기로 옮겨 시점 안 위치가 바뀌었고,
모양·재질은 같다. 원시 수치 `summary_before.json`, `summary_after.json`.

## 남은 문제

- 프레임 p95 는 부하 중 측정이라 유휴 수치가 필요하다.
- 1단계 보고서의 나머지 엔진 한계(해시 알파 테스트로 가는 잎·임포스터가 성김, 임포스터 그림자 없음, 충돌 없음)와
  동백 수관 뜬 카드, 억새 이삭 깨짐은 그대로.
