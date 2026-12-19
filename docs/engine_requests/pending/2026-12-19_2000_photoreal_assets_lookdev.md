# 엔진 요청서 — 포토리얼 에셋·룩뎁 작업 중 발견 (엔진 7edee15 기준)

| 항목 | 내용 |
| :--- | :--- |
| 작성일시 | 2026-12-19 20:00 KST |
| 상태 | 미완료 / pending |
| 출처 프로젝트 | Walking_Simulator_TestGame (브랜치 `peace03/photoreal-assets-lookdev`) |
| 대상 엔진 | YunReal origin/main `7edee15` |
| 완료일 | - |
| 검증 메모 | - |

## ECR-P01 고폴리 스캔 나무(수백만 삼각형)를 위한 가져오기 단계 LOD·솎기

- 현상: Poly Haven `island_tree_01~03`(잎이 실제 잎 모양 메시, 107만~209만 삼각형)을 그대로는 `FoliageField`·메시 렌더러에 쓸 수 없다. 이 프로젝트는 외부 스크립트(Blender 줄이기 + 파이썬 조각 단위 솎기·확대)로 우회했다.
- 요청: `asset.import`(또는 가져오기 도구)에 "조각(잎·잔가지) 단위 솎기 + 면적 보정 확대" LOD 생성을 넣어 주십시오. 경로 D의 카드 식생 변환과 같은 위치입니다.

## ECR-P02 `part_materials` 재질 이름은 glTF 재질 이름이다 (문서 보강)

- 경고 `part_materials part '<키>' matches no glTF material...` 는 생성기의 부분 키가 아니라 glTF 재질 **이름**을 요구한다(이 프로젝트에서 두 번 틀림). 스키마 문서에 "생성기 키가 아니라 glTF 안 재질 이름"이라고 명시해 주십시오.

## ECR-P03 음향 정적 콜라이더 한도(40만 삼각형) 초과 시 선택 규칙

- 현상: `Acoustics: static mesh colliders exceed 400000 triangles; the rest are left out of the acoustic geometry.` 이 뜰 때 "나머지"가 어떤 콜라이더인지 알 수 없다(실내 차폐에 쓰는 초가 벽이 빠질 수 있음).
- 요청: 음향 기하에 넣을 콜라이더를 `AudioOccluder` 태그/우선순위로 고르게 하거나, 잘린 개수를 로그에 남겨 주십시오. 이 프로젝트는 충돌 glTF 를 26만 삼각형으로 줄여 우회했다.

## ECR-P04 (참고) 바위-지형 이음새는 `terrain_blend_*` 로 해결

- 엔진 `7edee15` 의 `terrain_blend_height_m` 0.35 / `terrain_blend_depth` 0.12 를 `part_materials` 로 걸어 바위·돌담 밑동이 지형 레이어로 이어진다. 이 조합은 문서에 예시로 올려 두면 좋겠다. (엔진 문제 아님.)
