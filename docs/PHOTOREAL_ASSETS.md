# 포토리얼 에셋 출처·라이선스

모든 외부 에셋은 **Poly Haven(<https://polyhaven.com>) CC0 1.0**(퍼블릭 도메인 헌정, <https://polyhaven.com/license>)입니다.
저작자 표기 의무는 없지만 출처를 남깁니다. 재배포 가능하므로 최적화본을 저장소에 둡니다. 원본(수백 MB)은 저장소에 넣지 않습니다(`assets/ph/`, `out/` 는 git 제외).
받기·굽기: `python tools/polyhaven_fetch.py` (원본은 `out/polyhaven_src/`, `assets/ph/` 로 받고 md5 를 확인한다. Blender 5.2 CLI 로 메시를 줄인다).
받은 파일의 크기·md5 는 Poly Haven `api.polyhaven.com/files/<id>` 응답을 따르며 스크립트가 불일치 시 중단한다.

## 텍스처 (PBR: 알베도 + 노멀 GL + ARM → 알베도에 AO 를 곱하고 G=거칠기·B=금속 그대로)

| 게임 재질 | Poly Haven id | 쓰임 | 저작자(Poly Haven 표기) |
| --- | --- | --- | --- |
| `basalt` | [rock_wall_08](https://polyhaven.com/a/rock_wall_08) 2k | 오두막·초가 현무암 벽·기단·부뚜막 | Rob Tuytel |
| `thatch` | [reed_roof_04](https://polyhaven.com/a/reed_roof_04) 2k | 초가지붕 (밝기 x1.15, 채도 x1.45 로 황금빛 보정) | Rob Tuytel |
| `wood` | [weathered_planks](https://polyhaven.com/a/weathered_planks) 2k | 마루·문·창살·들보 | Rob Tuytel |
| `plaster` | [white_plaster_rough_01](https://polyhaven.com/a/white_plaster_rough_01) 2k | 실내 회반죽 벽·칸막이 | Rob Tuytel |
| `bark` | [bark_brown_01](https://polyhaven.com/a/bark_brown_01) 2k | 귤나무·동백·야자 줄기 | Rob Tuytel |
| `rockface` | [dark_rock_02](https://polyhaven.com/a/dark_rock_02) 2k (밝기 x2.1) | 돌하르방·등대 기단·주상절리·제단·방사탑 | Rob Tuytel |

## 모델 (glTF 1k → Blender 로 삼각형 줄임, 위치·노말·UV 만 사용)

| 에셋 | 쓰임 | 줄인 삼각형 | 저작자 |
| --- | --- | --- | --- |
| [rock_07](https://polyhaven.com/a/rock_07) | 돌담(밭담) 돌, 현무암 바위 (어둡게·탈채도 보정) | 320 / 1,600 | Rob Tuytel |
| [rock_moss_set_01](https://polyhaven.com/a/rock_moss_set_01) | 이끼 낀 큰 바위 2종 (rock03·rock04) | 400 / 1,800 | Kless Gyzen |
| [ceramic_pot](https://polyhaven.com/a/ceramic_pot) | 오두막 실내 옹기(바닥 3개) | 3,000 | Rob Tuytel |
| [planter_pot_clay](https://polyhaven.com/a/planter_pot_clay) | 실내 선반 토기 3개 | 2,500 | Rob Tuytel |
| [island_tree_01·02·03](https://polyhaven.com/a/island_tree_01) | 곶자왈 활엽수(forest 3종)·협재 마을 동백 자리(camellia 2종: 02·03) | 원본 107만~209만 → 줄기 6천·가지 3만으로 줄이고 잎·잔가지는 조각 단위로 솎음, LOD0 약 6~9만 / LOD1 약 1.5~3만 | Rob Tuytel(사진), Rico Cilliers(모델링) |

모델 저작자 표기는 Poly Haven 에셋 페이지 기준이며 CC0 라 표기 의무는 없습니다. 개인정보·계정 정보는 포함하지 않습니다.

## 가공 파이프라인

1. `tools/polyhaven_fetch.py` — 받기(md5 확인), 텍스처 굽기(`assets/textures/*.jpg`), Blender 호출.
2. `tools/blender_decimate.py` — 스캔 돌·옹기 줄이기(UV 유지, 텍스처 내보내기 없음) → `assets/ph_opt/*.gltf`(커밋, 합계 약 2.6 MB).
3. `tools/blender_tree.py` — 나무를 재질별로 나눠 줄기·가지만 줄임 → `out/ph_trees/`(저장소 제외, 잎 원본 포함이라 큼).
4. `tools/jeju_ph.py` — 줄인 glTF 를 읽어 크기·원점을 맞추고, 나무는 잎·잔가지를 조각 단위로 솎아 키운다(`tree_parts`).
5. `python tools/generate_jeju_world.py --fast` 로 환경·식생 glTF 와 씬을 다시 만든다.

## 아직 절차형(코드로 만든) 조형으로 남은 것

야자수(줄기·잎 카드)·귤나무·잔디/억새 카드·해녀 소라·진주·등대·부두·전망 데크·소형 인터랙티브(귤·바구니·테왁·갈매기·테우 배).
사유: Poly Haven 에 야자·억새·한국식 소품 CC0 스캔이 없거나(야자·억새·테왁·테우) 상호작용 로직과 모양 공식이 묶여 있어서(귤 열매 위치, 소라·진주) 이번 범위에서 제외했습니다. 후속 후보는 REPORT 참조.
