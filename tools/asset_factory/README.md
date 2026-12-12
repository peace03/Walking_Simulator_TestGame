# 에셋·재질 팩토리 (실험 B·C)

돌하르방(`hareubang_0`, 7개)과 초가집(`house_0` 5개, `house_1` 4개)을 고해상 메시 + `.yun.mat.json` 5종 슬롯 PBR 재질로 교체하고, 실제 `yunreal_player.exe` 에서 기준점(실험 B, 커밋 `2f4fb14`) 대비 현재 에셋을 실측한다. 유료 API·비밀값을 쓰지 않는다. 결과: [실험 C](../../docs/experiments/exp_c_asset_polish/REPORT.md), [실험 B](../../docs/experiments/exp_b_asset_factory/REPORT.md)

## 실행

```powershell
node tools/asset_factory/run.mjs   # 엔진 루트는 YUNREAL_ROOT 또는 yunreal.local.json (AGENTS.md)
```

- 선택 인자: `--player`, `--vulkan-sdk`, `--python`, `--out`, `--samples 30`, `--rounds 2`
- `--perf-only <out/asset_factory/시각>`: 촬영은 두고 프레임 측정만 다시 해 리포트를 갱신한다(측정 때 PC 가 바빴을 때).
- 기준점 에셋은 `out/baseline_2f4fb14/` 에 처음 한 번 다시 만든다.
- Python 이 numpy·Pillow 를 못 찾으면 `out/venv` 를 만들어 `requirements.txt` 를 설치한다.
- 원본 캡처는 `out/asset_factory/<시각>/` (gitignore).

에셋만 만들 때:

```powershell
out/venv/Scripts/python.exe tools/asset_factory/build.py
```

## 산출물

| 경로 | 내용 | git |
| --- | --- | --- |
| `materials/asset_factory/*.yun.mat.json` | 재질 8종 | 커밋 |
| `assets/asset_factory/` | 메시 glTF, PBR 텍스처 | 제외 (재생성) |
| `assets/meshes/jeju_environment_af.gltf` | 대상 노드를 뺀 환경 | 제외 (재생성) |
| `scenes/asset_factory.yun.scene.json` | 교체 적용 실험 씬 | 제외 (재생성) |

같은 입력으로 다시 만들면 생성 에셋은 바이트 단위로 같았다.

## 기존 월드 생성기와의 관계, 재적용

`tools/generate_jeju_world.py` 가 `assets/meshes/jeju_environment.gltf` 와 본편 씬의 원본이다. 팩토리는 그 출력을 읽기만 한다. 환경 glTF 에서 대상 메시의 배치(위치·회전·스케일)를 읽어 `af_` 접두 엔티티로 옮기고, 해당 노드를 뺀 사본을 환경으로 쓴다.

월드 생성기를 다시 돌렸다면 `build.py` 를 다시 실행한다. 대상 메시 이름이 사라지면 오류로 멈춘다. 패치는 여러 번 적용해도 결과가 같다.

본편 씬에 적용하려면:

```powershell
out/venv/Scripts/python.exe tools/asset_factory/build.py --scene-out scenes/main.yun.scene.json
```

주의:

- 생성 에셋이 gitignore 상태라, 적용한 본편 씬을 커밋하면 다른 체크아웃에서는 먼저 `build.py` 를 돌려야 한다. 본편 채택 시에는 에셋 커밋(또는 LFS) 여부를 정해야 한다.
- 충돌체는 바꾸지 않았다.
- 적용된 상태에서는 `run.mjs` 가 비교를 거부한다.

## 재질 규약 (엔진 `fd307a8`)

- 슬롯: `albedo`(srgb), `normal`(linear), `metallic_roughness`(linear, G=roughness, B=metallic), `emissive`(srgb), `occlusion`(linear, R)
- 텍스처 경로는 재질 파일이 아니라 **씬 폴더**(없으면 그 상위) 기준이다.
- `MeshRenderer.material` 은 glTF 의 모든 프리미티브를 덮으므로 재질마다 glTF·엔티티를 나눴다.
- 발광이 없는 재질은 `emissive` 슬롯을 쓰지 않는다(엔진은 재질 텍스처를 RGBA8 비압축으로 올린다).
- `choga_stone_damp`·`choga_gap`·`choga_rope` 는 다른 재질의 텍스처에 `base_color` 틴트만 준다.

## 엔진에서 확인한 주의점

- 메시 캐시의 키는 `MeshRenderer.mesh` 문자열이다. 한 프로세스에서 같은 상대 경로를 쓰는 다른 폴더의 씬을 이어 로드하면 앞 씬의 메시가 재사용된다. 그래서 기준점 씬의 메시 경로를 고유 문자열로 바꾼다.
- `scene.patch` 는 카메라만 옮겨도 다음 프레임에 수 초가 걸린다. 프로파일링은 `render.profile_frame` 의 `camera_entity` 로 시점을 고른다.
- 부조처럼 급경사가 있는 격자는 삼각형마다 와인딩을 뒤집지 않는다. 뒤집힌 삼각형은 컬링돼 구멍이 된다.

## 소스·라이선스

- 메시: `geometry.py` 가 절차 생성.
- 텍스처: `textures.py` 가 절차 생성하며, 현무암 계열은 Poly Haven "Seaside Rock" (CC0, `assets/terrain/layers/L5_basalt_*`, 출처는 [THIRD_PARTY.md](../../assets/terrain/THIRD_PARTY.md))을 바탕으로 쓴다.

## 전후 비교·프레임 측정 (capture_views)

```powershell
node tools/capture_views.mjs --scene scenes/asset_factory.yun.scene.json --views all --out out/views/after --compare out/views/before
node tools/capture_views.mjs --scene scenes/asset_factory.yun.scene.json --views asset --out out/views/perf --perf 300 --perf-variants scene
```

`--views asset` 은 눈높이 5시점(`eye/*`)과 돌하르방·초가의 고정 6방위(`hareubang/*`, `choga/*`)다. 프레임 수치는 호스트 부하에 민감하니 측정 직전에 다른 빌드·GPU 테스트가 없는지 확인한다.

## LOD

엔진이 2000 삼각형 이상 메시마다 meshoptimizer 로 LOD1(50%)·LOD2(20%)를 자동으로 만든다. 초가 엔티티는 `build.py` 의 `CHOGA_LOD` 로 전환 거리를 집 전체가 같게 24m / 60m 로 고정한다(자동이면 파트마다 47~58m / 116~144m).

## 테스트

```powershell
out/venv/Scripts/python.exe -m unittest discover -s tools/asset_factory -p "test_*.py"
node --test tools/asset_factory/test.mjs tools/vlm_director/test.mjs
```
