# Walking_Simulator_TestGame — YunReal 외부 게임 프로젝트

이 폴더는 YunReal 엔진과 분리된 게임 프로젝트입니다 (엔진 위치는 아래 "엔진 경로").
엔진 소스는 수정하지 말고 이 폴더의 씬·머티리얼·스크립트만 편집하십시오.

## 구성

- `yunreal.project.json` — 프로젝트 매니페스트 (엔진 경로, 기본 씬, 해상도, RT-GI 기본값)
- `scenes/main.yun.scene.json` — 기본 씬 (`schemas/yun.scene.schema.json` 준수)
- `materials/*.yun.mat.json` — 엔진이 씬에서 직접 읽는 머티리얼 (지면·식생 덮어쓰기)
- `materials/props/*.yun.mat.json` — 소품 재질 원본 (생성기가 glTF 에 굽는다, 아래 "소품 재질")
- `materials/asset_factory/` — 실험 B·C 에셋 팩토리 생성물 (`tools/asset_factory/build.py` 가 만든다, 손으로 고치지 않음)
- `scripts/*.ts` — TypeScript 게임플레이 (`@yunreal/sdk`): 워커 카메라, 미니게임 4종, 시간대, 디렉터
- `tools/` — 월드·애셋 생성기(`generate_jeju_world.py`)와 로직 시뮬레이터(`sim_gameplay.mjs`)
- `assets/` — 임포트한 애셋(prefab 등)

## 엔진 경로

엔진 루트는 `tools/engine_root.mjs`(Python 사본 `tools/engine_root.py`) 한 곳에서 정합니다. 우선순위:

1. 환경 변수 `YUNREAL_ROOT` (옛 이름 `YUNREAL_ENGINE_ROOT` 도 인정)
2. git 에 올리지 않는 `yunreal.local.json` — `{ "engine_root": "C:/project/game/YunReal" }`
3. `yunreal.project.json` 의 `engine_root` (저장소 기본값. 플레이어와 `package.ps1` 도 이 필드를 읽으므로 지우지 마십시오)

워크트리마다 다른 엔진 클론을 쓰려면 그 워크트리에 `yunreal.local.json` 을 두거나 셸에서 `YUNREAL_ROOT` 를 설정하십시오.
배치 파일, `sim_gameplay.mjs`, `vlm_director`, `asset_factory`, `capture_views.mjs` 가 모두 이 규칙을 따릅니다.

```powershell
node tools/engine_root.mjs          # 지금 쓰는 엔진 루트 출력
node tools/engine_root.mjs tsc      # TypeScript 타입 체크 (링크 없이: out/tsconfig.check.json 이 엔진 SDK 절대 경로를 줌)
node tools/engine_root.mjs --link   # (선택, IDE 용) .yunreal-engine 링크 만들기: tsconfig.json 이 이 링크로 SDK 타입을 찾음
node tools/engine_root.mjs unlink   # .yunreal-engine 링크만 끊기 (엔진 폴더는 그대로)
```

**경고 — 정리 전에 먼저 링크를 rmdir 로 끊을 것.** `.yunreal-engine` 은 공용 엔진 폴더를 가리키는 링크(junction)입니다.
워크트리 삭제(`git worktree remove --force`)·`git clean`·`rm -rf` 전에 반드시 `node tools/engine_root.mjs unlink`
(또는 `cmd /c rmdir .yunreal-engine`)로 링크만 먼저 끊으십시오. 링크가 남은 채 재귀 삭제하면 링크를 따라
들어가 엔진 파일(.git, apps/ 등)을 지웁니다. 링크 안으로 들어가는 재귀 삭제 명령은 쓰지 마십시오. 링크가 필요 없으면 `--link` 를 쓰지 마십시오(`tsc` 는 링크가 필요 없음).

## 소품 재질

소품(돌하르방·초가·등대·나무·인터랙티브 glTF 등) 재질 30종은 `materials/props/<이름>.yun.mat.json` 에 있습니다.
엔진 스키마 형식이고 키 뜻도 엔진과 같습니다: `scalars.metallic/roughness`, `vectors.base_color`(RGBA),
`vectors.emissive`(HDR 방사 = glTF 색 x 세기), `textures.albedo/normal/metallic_roughness`(이 파일 기준 상대 경로).
어느 소품이 어느 파일을 쓰는지는 `tools/generate_jeju_world.py` 의 `STD_MATERIALS`·`INTERACTIVES` 표에 있습니다.

1. 값을 고친다 (새 재질은 파일을 추가하고 위 표에 연결).
2. `python tools/generate_jeju_world.py --fast` 로 glTF 를 다시 굽는다 (텍스처는 그대로, 약 1분).
3. `python -m unittest discover -s tools -p "test_*.py"` — 커밋된 glTF 가 재질 파일과 다르면 실패합니다.
4. 화면 확인: `node tools/capture_views.mjs --out out/views/after --compare out/views/before`
   (대표 6시점 촬영, 재질 경고·Vulkan 에러 수와 픽셀 차이를 `summary.json` 에 남김).

## 식생 (FoliageField)

나무(감귤·동백·야자·곶자왈 활엽수)와 큰 억새 다발은 환경 glTF 가 아니라 `jeju_land` 의 `FoliageField` 종으로 그립니다
(바람·그림자·LOD1·원경 임포스터). 레이아웃(`build_layout`)의 나무 자리·yaw·크기를 생성기(`place_foliage`)가
종마다 `FoliageSpecies.placements` 로 그대로 넣습니다(`density_per_m2: 0`, y 0 = 지형 표면). 잔디·억새 산포만
`assets/foliage/placement0.png`(R 잔디, G 억새) 마스크를 씁니다.

- 종 표·거리: `generate_jeju_world.py` 의 `FOL_TREES`. 변형은 레이아웃 순번 % 변형 수로 고릅니다.
  잎 `alpha_cutoff` 는 0.5(엔진 688319f 권고, 커버리지 보존 알파 테스트), 임포스터는 LOD1 바로 뒤(90~140m)입니다. `docs/experiments/exp_e_foliage/impostor/REPORT.md`.
- 잎 반투과는 `part_materials` 로 잎 부분(glTF 재질 이름 `leaf_*`, `palm`)에만 `materials/foliage_leaf.yun.mat.json` 을 줍니다.
  줄기는 glTF 재질 그대로입니다.
- 충돌(줄기)과 감귤 열매 위치는 같은 자리(`L.fol`)에서 나옵니다. 수관 모양을 바꾸면 열매 공식(`build_scene`)도 확인하십시오.
- 엔진과 맞는지: `capture_views.mjs` summary 의 `foliage.total_instances` = 잔디·억새 + 생성기가 출력한 나무 자리 합.

## 물 (바다·백록담)

- 바다: `jeju_ocean` 의 `WaterSurface`. 해안 포말 세기는 `assets/terrain/shore_foam_mask.png`(생성기 `shore_foam_mask`,
  협재 히어로 패치 안 `SHORE_FOAM_HERO_IN`, 완경사 만 `SHORE_FOAM_GENTLE`).
- 백록담: `baengnokdam_water` 의 `WaterSurface` 원판(엔진 be73580 이후 다중 수면, 엔티티 XZ = 호수 중심 `HALLA`).
  수면·반경(`radius_m`)·가장자리(`edge_softness_m`)·식생 제외 반경은 생성기 `LAKE_*` 표 한 곳에서 정합니다.
  걷기 높이는 `scripts/jeju_terrain.ts` 의 `LAKE_LEVEL` 과 'r < 40m 이면 호수' 규칙이라 수면을 바꾸면 두 곳을, 반경은 40m 미만으로.
  반사는 `planar`(화구벽 거울상), 물가 포말은 거의 끔(위에서 가는 흰 선으로 보임). 젖은 해안선·포말 마스크는 첫 수면(바다)만.
- 해변·호숫가 높이(`jeju_height`)를 바꾸면 하이트맵 `assets/terrain/jeju_h05.r16` 도 다시 만들어야 식생이 뜨지 않습니다.

## 엔진 72bfba8 신기능 (조명·사운드·마감)

`tools/engine2026.py` 의 `FEATURES` 한 곳에서 켜고 끈다(프로브 GI·ReSTIR·잎 SSS·GPU 풀·Pivot 바람·데칼·창 인테리어·`proc:` 소리·그레인).
끈 것: 폭포·`rock_detail`·`surface_detail`(이유는 REPORT). 바꾸면 `python tools/generate_jeju_world.py --fast` 로 장면을 다시 만든다.
측정·전후·음향 연결: `docs/experiments/engine_integration_2026/REPORT.md`. 전/후 변형: `capture_views.mjs --variants ... --apply old_scene`.

## 실행 (엔진 루트에서)

```powershell
# 플레이어
powershell -ExecutionPolicy Bypass -File scripts/run.ps1 -App player -Project <이 폴더>
# 에디터
powershell -ExecutionPolicy Bypass -File scripts/run.ps1 -App editor -Project <이 폴더>
# 헤드리스 검증
yunreal_player --project <이 폴더> --headless --frames 5
```

## MCP (AI 에이전트 연동)

`yunreal_player --project <이 폴더> --mcp` 로 JSON-RPC 2.0 MCP 서버를 띄웁니다.
씬 로드·검사·셰이더 재컴파일·스크린샷·체크포인트/롤백·플레이테스트 도구를 사용할 수 있습니다.

## 패키징 (엔진 루트에서)

```powershell
powershell -ExecutionPolicy Bypass -File scripts/package.ps1 -Project <이 폴더>
```

결과: `dist\Walking_Simulator_TestGame\Walking_Simulator_TestGame.exe` — 폴더째 복사해 더블클릭으로 실행합니다.
