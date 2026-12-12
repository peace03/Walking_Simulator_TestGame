"""씬·환경 glTF 교체와 .yun.mat.json 검증 (표준 라이브러리만).

- 원본 `assets/meshes/jeju_environment.gltf` 는 고치지 않는다. 대상 소품 노드를 뺀 사본(`jeju_environment_af.gltf`,
  같은 .bin 공유)을 만들고, 뺀 배치(translation/rotation/scale)를 새 glTF 의 인스턴스 노드로 옮긴다.
- 엔진은 MeshRenderer.material 하나를 그 glTF 의 모든 프리미티브에 덮어쓰므로, 머티리얼마다 glTF + 엔티티를 따로 둔다.
- 씬 패치는 다시 적용해도 결과가 같다(`af_` 엔티티를 지우고 다시 넣는다).
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

ENTITY_PREFIX = "af_"
ENV_SOURCE = "../assets/meshes/jeju_environment.gltf"
ENV_STRIPPED = "../assets/meshes/jeju_environment_af.gltf"

# 주 PBR 5종 슬롯과 엔진 기본 색공간 (YunReal engine/runtime/src/runtime_material.cpp kSlots)
PRIMARY_SLOTS = {"albedo": "srgb", "normal": "linear", "metallic_roughness": "linear",
                 "emissive": "srgb", "occlusion": "linear"}
# JPEG 색변환은 G(roughness)를 B(metallic)로 흘리므로 MR 만 무손실로 저장한다.
SLOT_EXT = {slot: "png" if slot == "metallic_roughness" else "jpg" for slot in PRIMARY_SLOTS}
OPTIONAL_SLOTS = {"detail_albedo": "srgb", "detail_normal": "linear"}
TOP_KEYS = {"$schema", "version", "shader", "alpha_mode", "alpha_cutoff", "double_sided", "scalars", "vectors",
            "textures"}


def read_json(path: Path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def strip_environment(env: dict, mesh_names) -> tuple[dict, dict]:
    """대상 메시를 쓰는 노드를 뺀 glTF 문서와, 메시 이름별 배치 목록을 돌려준다."""
    out = copy.deepcopy(env)
    placements: dict[str, list] = {name: [] for name in mesh_names}
    kept = []
    for node in out["nodes"]:
        name = out["meshes"][node["mesh"]]["name"] if "mesh" in node else None
        if name in placements:
            if "children" in node or "matrix" in node:
                raise ValueError(f"지원하지 않는 노드 구조: {name}")
            placements[name].append({k: node[k] for k in ("translation", "rotation", "scale") if k in node})
        else:
            kept.append(node)
    if any("children" in n for n in kept):
        raise ValueError("환경 glTF 에 계층 노드가 있어 재색인할 수 없습니다.")
    out["nodes"] = kept
    out["scenes"][0]["nodes"] = list(range(len(kept)))
    missing = [name for name, p in placements.items() if not p]
    if missing:
        raise ValueError(f"환경 glTF 에 배치가 없는 대상: {missing}")
    return out, placements


def patch_scene(scene: dict, entities: list[dict]) -> dict:
    """환경 엔티티를 스트립 사본으로 바꾸고 교체 엔티티를 넣은 새 씬. entities: {id, mesh, material[, renderer]}
    (renderer: MeshRenderer 에 덮어쓸 추가 필드, 예: lod1_distance)."""
    out = copy.deepcopy(scene)
    out["entities"] = [e for e in out["entities"] if not e["id"].startswith(ENTITY_PREFIX)]
    env = [e for e in out["entities"]
           if e["components"].get("MeshRenderer", {}).get("mesh") in (ENV_SOURCE, ENV_STRIPPED)]
    if len(env) != 1:
        raise ValueError(f"환경 엔티티는 1개여야 합니다: {len(env)}개")
    env = env[0]
    env["components"]["MeshRenderer"]["mesh"] = ENV_STRIPPED
    for spec in entities:
        renderer = copy.deepcopy(env["components"]["MeshRenderer"])
        renderer.update(mesh=spec["mesh"], material=spec["material"], **spec.get("renderer", {}))
        out["entities"].append({
            "id": spec["id"], "name": spec["id"], "tags": ["asset_factory"],
            "components": {"Transform": copy.deepcopy(env["components"]["Transform"]), "MeshRenderer": renderer},
        })
    return out


def resolve_asset(scene_dir: Path, rel: str) -> Path | None:
    """엔진 resolve_scene_asset_path 규칙: 절대 경로 -> 씬 폴더 -> 씬 폴더의 부모. (머티리얼 폴더 기준이 아니다.)"""
    p = Path(rel)
    if p.is_absolute():
        return p if p.is_file() else None
    for base in (Path(scene_dir), Path(scene_dir).parent):
        if (base / p).is_file():
            return base / p
    return None


def validate_material(doc: dict, scene_dir: Path, require_primary: bool = True) -> list[str]:
    """yun.mat.schema.json 제약 + 이 파이프라인의 요구(5종 슬롯, 기본 색공간, 파일 존재). 오류 목록."""
    errors = []
    errors += [f"알 수 없는 최상위 키: {k}" for k in doc if k not in TOP_KEYS]
    if doc.get("version") != "1.0":
        errors.append('version 은 "1.0" 이어야 합니다')
    if not doc.get("shader"):
        errors.append("shader 가 없습니다")
    if doc.get("alpha_mode", "opaque") not in ("opaque", "mask", "blend"):
        errors.append("alpha_mode 값이 잘못됐습니다")
    for key, value in doc.get("scalars", {}).items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            errors.append(f"scalars.{key} 는 숫자여야 합니다")
    for key, value in doc.get("vectors", {}).items():
        if not isinstance(value, list) or not 2 <= len(value) <= 4:
            errors.append(f"vectors.{key} 는 길이 2~4 배열이어야 합니다")
    textures = doc.get("textures", {})
    if require_primary:
        # emissive 는 발광하는 재질(vectors.emissive)만 필요하다. 생략하면 glTF 의 발광 0 이 유지된다.
        needed = [s for s in PRIMARY_SLOTS if s != "emissive" or "emissive" in doc.get("vectors", {})]
        errors += [f"주 PBR 슬롯 누락: {s}" for s in needed if s not in textures]
    for slot, ref in textures.items():
        default = PRIMARY_SLOTS.get(slot) or OPTIONAL_SLOTS.get(slot)
        if default is None:
            errors.append(f"알 수 없는 텍스처 슬롯: {slot}")
            continue
        if not isinstance(ref, dict) or set(ref) - {"path", "color_space", "sampler"} or not ref.get("path"):
            errors.append(f"{slot}: {{path, color_space}} 객체여야 합니다")
            continue
        if ref.get("color_space") != default:
            errors.append(f"{slot}: color_space 는 {default} 여야 합니다")
        if resolve_asset(scene_dir, ref["path"]) is None:
            errors.append(f"{slot}: 파일을 찾지 못했습니다: {ref['path']}")
    return errors


def texture_bytes(docs: list[dict], scene_dir: Path) -> int:
    """재질들이 참조하는 고유 텍스처의 GPU 메모리 추정: 엔진은 RGBA8 비압축 + 전체 mip 으로 올린다."""
    from PIL import Image
    total = 0
    for path in {resolve_asset(scene_dir, ref["path"]).resolve() for d in docs for ref in d.get("textures", {}).values()}:
        with Image.open(path) as image:
            w, h = image.size
        while True:
            total += w * h * 4
            if w == h == 1:
                break
            w, h = max(1, w // 2), max(1, h // 2)
    return total
