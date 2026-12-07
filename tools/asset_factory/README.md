# 에셋·재질 팩토리 (실험 B)

돌하르방(`hareubang_0`, 7개)과 초가집(`house_0` 5개, `house_1` 4개)을 고해상 메시 + `.yun.mat.json` 5종 슬롯 PBR 재질로 교체하고, 실제 `yunreal_player.exe` 에서 전/후를 실측한다. 유료 API·비밀값을 쓰지 않는다. 결과: [REPORT.md](../../docs/experiments/exp_b_asset_factory/REPORT.md)

## 실행

```powershell
node tools/asset_factory/run.mjs --engine-root C:/project/game/YunReal
```

- 선택 인자: `--player`, `--vulkan-sdk`, `--python`, `--out`, `--samples 30`, `--rounds 2`
- Python 이 numpy·Pillow 를 못 찾으면 `out/venv` 를 만들어 `requirements.txt` 를 설치한다.
- 전체 실행은 약 30분이다. 원본 캡처는 `out/asset_factory/<시각>/` (gitignore).

에셋만 만들 때:

```powershell
out/venv/Scripts/python.exe tools/asset_factory/build.py
```

## 산출물

| 경로 | 내용 | git |
| --- | --- | --- |
| `materials/asset_factory/*.yun.mat.json` | 재질 6종 | 커밋 |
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
- 적용된 상태에서는 `run.mjs` 가 전/후 비교를 거부한다.

## 재질 규약 (엔진 `0147455`)

- 슬롯: `albedo`(srgb), `normal`(linear), `metallic_roughness`(linear, G=roughness, B=metallic), `emissive`(srgb), `occlusion`(linear, R)
- 텍스처 경로는 재질 파일이 아니라 **씬 폴더**(없으면 그 상위) 기준이다.
- `MeshRenderer.material` 은 glTF 의 모든 프리미티브를 덮으므로 재질마다 glTF·엔티티를 나눴다.

## 소스·라이선스

- 메시: `geometry.py` 가 절차 생성.
- 텍스처: `textures.py` 가 절차 생성하며, 현무암 계열은 Poly Haven "Seaside Rock" (CC0, `assets/terrain/layers/L5_basalt_*`, 출처는 [THIRD_PARTY.md](../../assets/terrain/THIRD_PARTY.md))을 바탕으로 쓴다.

## 테스트

```powershell
out/venv/Scripts/python.exe -m unittest discover -s tools/asset_factory -p "test_*.py"
node --test tools/asset_factory/test.mjs tools/vlm_director/test.mjs
```
