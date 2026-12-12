"""YunReal 엔진 루트 해석 (tools/engine_root.mjs 의 Python 사본, 같은 우선순위).

1. 환경 변수 YUNREAL_ROOT (옛 이름 YUNREAL_ENGINE_ROOT)
2. git 에 올리지 않는 yunreal.local.json 의 engine_root
3. yunreal.project.json 의 engine_root (저장소 기본값)
상대 경로는 프로젝트 폴더 기준.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parents[1]
LOCAL_CONFIG = "yunreal.local.json"
ENV_VARS = ("YUNREAL_ROOT", "YUNREAL_ENGINE_ROOT")


def _abs(path: Path) -> Path:
    return Path(os.path.abspath(path))  # engine_root.mjs 의 path.resolve 처럼 링크는 따라가지 않는다


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def resolve_engine_root(project_dir: Path = PROJECT_DIR, env=None) -> tuple[Path, str]:
    """(절대 경로, 출처)."""
    env = os.environ if env is None else env
    project_dir = Path(project_dir)
    for name in ENV_VARS:
        if env.get(name):
            return _abs(project_dir / env[name]), name
    local = project_dir / LOCAL_CONFIG
    if local.is_file() and _read(local).get("engine_root"):
        return _abs(project_dir / _read(local)["engine_root"]), LOCAL_CONFIG
    value = _read(project_dir / "yunreal.project.json").get("engine_root")
    if not value:
        raise RuntimeError(f"엔진 루트가 없습니다: {ENV_VARS[0]} 나 {LOCAL_CONFIG} 의 engine_root 를 설정하세요")
    return _abs(project_dir / value), "yunreal.project.json"


if __name__ == "__main__":
    print(resolve_engine_root()[0])
