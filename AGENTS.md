# Walking_Simulator_TestGame — YunReal 외부 게임 프로젝트

이 폴더는 YunReal 엔진(`C:/Project/YunReal`)과 분리된 게임 프로젝트입니다.
엔진 소스는 수정하지 말고 이 폴더의 씬·머티리얼·스크립트만 편집하십시오.

## 구성

- `yunreal.project.json` — 프로젝트 매니페스트 (엔진 경로, 기본 씬, 해상도, RT-GI 기본값)
- `scenes/main.yun.scene.json` — 기본 씬 (`schemas/yun.scene.schema.json` 준수)
- `materials/*.yun.mat.json` — 머티리얼
- `scripts/*.ts` — TypeScript 게임플레이 (`@yunreal/sdk`): 워커 카메라, 미니게임 4종, 시간대, 디렉터
- `tools/` — 월드·애셋 생성기(`generate_jeju_world.py`)와 로직 시뮬레이터(`sim_gameplay.mjs`)
- `assets/` — 임포트한 애셋(prefab 등)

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
