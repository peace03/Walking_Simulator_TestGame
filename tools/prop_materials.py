"""소품 재질 파일(materials/props/<이름>.yun.mat.json) <-> GltfBuilder.material 인자.

생성기(generate_jeju_world.py)는 소품 glTF 의 재질 값을 이 파일들에서 읽어 glTF 안에 굽는다.
파일은 엔진 yun.mat.schema.json 형식이고 키 뜻도 엔진과 같다:
  scalars.metallic / roughness, vectors.base_color (RGBA), vectors.emissive (HDR 방사 = glTF emissiveFactor x
  KHR_materials_emissive_strength), textures.albedo / normal / metallic_roughness (경로는 이 파일 기준 상대 경로).
그래서 같은 파일을 MeshRenderer.material 로 걸어도 glTF 와 같은 값이 된다. glTF 재질 이름은 파일 이름이 아니라
생성기가 정한다(소품 함수의 parts 키 또는 std 재질 이름).
"""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MAT_DIR = ROOT / "materials" / "props"
MESHES = ROOT / "assets" / "meshes"

# (glTF 인자, .yun.mat.json 텍스처 슬롯, 색공간)
TEXTURE_SLOTS = (("base", "albedo", "srgb"), ("normal", "normal", "linear"), ("mr", "metallic_roughness", "linear"))
_ALPHA = {"OPAQUE": "opaque", "MASK": "mask", "BLEND": "blend"}
_DIGITS = 6  # 저장·복원 반올림 (원래 값은 소수 3자리 이하라 왕복해도 같은 float)


def path_of(name: str, mat_dir: Path = MAT_DIR) -> Path:
    return Path(mat_dir) / f"{name}.yun.mat.json"


def _rel(path: Path, start: Path) -> str:
    return os.path.relpath(path, start).replace("\\", "/")


def load(name: str, mat_dir: Path = MAT_DIR, uri_base: Path = MESHES) -> dict:
    """재질 파일 -> GltfBuilder.material(**인자). 텍스처 URI 는 uri_base(glTF 가 놓이는 폴더) 기준."""
    mat_dir = Path(mat_dir)
    doc = json.loads(path_of(name, mat_dir).read_text(encoding="utf-8"))
    scalars, vectors, textures = doc.get("scalars", {}), doc.get("vectors", {}), doc.get("textures", {})
    kw = {}
    for arg, slot, _ in TEXTURE_SLOTS:
        if slot in textures:
            kw[arg] = _rel(mat_dir / textures[slot]["path"], Path(uri_base))
    unknown = set(textures) - {s for _, s, _ in TEXTURE_SLOTS}
    if unknown:
        raise ValueError(f"{name}: 생성기가 모르는 텍스처 슬롯 {sorted(unknown)}")
    kw["color"] = tuple(vectors.get("base_color", (1.0, 1.0, 1.0, 1.0)))
    kw["metallic"] = scalars.get("metallic", 0.0)
    kw["roughness"] = scalars.get("roughness", 1.0)
    emissive = vectors.get("emissive")
    if emissive and max(emissive) > 0:
        strength = max(emissive)  # glTF emissiveFactor 는 [0, 1] 이라 가장 밝은 채널을 1 로 맞추고 나머지는 세기로
        kw["emissive"] = tuple(round(c / strength, _DIGITS) for c in emissive)
        kw["emissive_strength"] = strength
    kw["alpha"] = doc.get("alpha_mode", "opaque").upper()
    if kw["alpha"] == "MASK":
        kw["cutoff"] = doc.get("alpha_cutoff", 0.5)
    kw["double_sided"] = doc["double_sided"]  # 스키마 기본값(true)과 glTF 기본값(false)이 달라 항상 적는다
    return kw


def to_doc(kw: dict, mat_dir: Path = MAT_DIR, uri_base: Path = MESHES) -> dict:
    """GltfBuilder.material 인자 -> 재질 파일 문서 (load 의 역)."""
    alpha = kw.get("alpha", "OPAQUE")
    doc = {"version": "1.0", "shader": "pbr_forward", "alpha_mode": _ALPHA[alpha]}
    if alpha == "MASK":
        doc["alpha_cutoff"] = float(kw.get("cutoff", 0.5))
    doc["double_sided"] = bool(kw.get("double_sided", False))
    doc["scalars"] = {"metallic": float(kw.get("metallic", 0.0)), "roughness": float(kw.get("roughness", 1.0))}
    vectors = {}
    color = [float(c) for c in kw.get("color", (1, 1, 1, 1))]
    if color != [1.0, 1.0, 1.0, 1.0]:
        vectors["base_color"] = color
    emissive = kw.get("emissive", (0, 0, 0))
    if any(e > 0 for e in emissive):
        s = float(kw.get("emissive_strength", 1.0))
        vectors["emissive"] = [round(min(float(e), 1.0) * s, _DIGITS) for e in emissive]
    if vectors:
        doc["vectors"] = vectors
    textures = {slot: {"path": _rel(Path(uri_base) / kw[arg], Path(mat_dir)), "color_space": space}
                for arg, slot, space in TEXTURE_SLOTS if kw.get(arg)}
    if textures:
        doc["textures"] = textures
    return doc


def dump(doc: dict) -> str:
    return json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
