"""Poly Haven 스캔 메시(blender_decimate.py 로 줄인 glTF)를 jeju_gltf.Mesh 로 읽는다. 위치·노말·UV 만 쓰고
텍스처는 assets/textures/ph_<id>_{albedo,normal,mr}.jpg (ph_textures() 가 원본에서 한 번 만든다)."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

from jeju_gltf import Mesh, m_scale, m_translate

ROOT = Path(__file__).resolve().parents[1]
OPT = ROOT / "assets" / "ph_opt"
RAW = ROOT / "assets" / "ph"
TEX = ROOT / "assets" / "textures"
_CT = {5120: np.int8, 5121: np.uint8, 5122: np.int16, 5123: np.uint16, 5125: np.uint32, 5126: np.float32}
_NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}


def _acc(doc, binb, i):
    a = doc["accessors"][i]
    bv = doc["bufferViews"][a["bufferView"]]
    dt = np.dtype(_CT[a["componentType"]])
    nc = _NC[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = bv.get("byteStride", dt.itemsize * nc)
    if stride == dt.itemsize * nc:
        return np.frombuffer(binb, dt, a["count"] * nc, off).reshape(a["count"], nc).copy()
    raw = np.frombuffer(binb, np.uint8, stride * a["count"], off).reshape(a["count"], stride)[:, :dt.itemsize * nc]
    return raw.copy().view(dt).reshape(a["count"], nc)


def load_parts(name: str) -> dict[str, Mesh]:
    """glTF 안 메시 노드마다 Mesh 하나 (노드 이동 적용, 노드 이름이 키). 좌표는 미터, Y 위."""
    f = OPT / f"{name}.gltf"
    doc = json.loads(f.read_text(encoding="utf-8"))
    binb = (OPT / doc["buffers"][0]["uri"]).read_bytes()
    out = {}
    for nd in doc["nodes"]:
        if "mesh" not in nd:
            continue
        m = Mesh()
        for prim in doc["meshes"][nd["mesh"]]["primitives"]:
            at = prim["attributes"]
            p = _acc(doc, binb, at["POSITION"]).astype(np.float64)
            n = _acc(doc, binb, at["NORMAL"]).astype(np.float64)
            uv = _acc(doc, binb, at["TEXCOORD_0"]).astype(np.float64)
            idx = _acc(doc, binb, prim["indices"]).reshape(-1).astype(np.int64)
            p = p + np.array(nd.get("translation", (0, 0, 0)))
            m.add(p, n, uv, idx)
        out[nd.get("name", str(len(out)))] = m
    return out


def tri_count(m: Mesh) -> int:
    return len(m.arrays()[3]) // 3


def fit(m: Mesh, height=None, width=None, ground=True) -> Mesh:
    """원점을 바닥 중앙으로 옮기고 height(Y)·width(최대 XZ) 중 하나에 맞춰 크기를 조절한 사본."""
    p = m.arrays()[0]
    lo, hi = p.min(0), p.max(0)
    s = 1.0
    if height:
        s = height / (hi[1] - lo[1])
    elif width:
        s = width / max(hi[0] - lo[0], hi[2] - lo[2])
    c = np.array([(lo[0] + hi[0]) / 2, lo[1] if ground else (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2])
    m4 = m_scale(s) @ m_translate(*(-c))
    r = Mesh()
    r.extend(m, m4)
    return r


def ph_textures(pid: str, res="1k", gain=1.0, sat=1.0, stem=None, out=None):
    """assets/ph/<id>/textures/<id>_{diff,nor_gl,arm}_<res>.jpg -> assets/textures/ph_<id>_{albedo,normal,mr}.jpg (arm 의 R(AO)은 알베도에 약하게 곱함)."""
    src = RAW / pid / "textures"
    out = out or pid
    pid_ = pid
    pid = stem or pid
    alb = Image.open(src / f"{pid}_diff_{res}.jpg").convert("RGB")
    arm_f = src / f"{pid}_arm_{res}.jpg"
    if arm_f.exists():
        arm = np.asarray(Image.open(arm_f).convert("RGB"), np.float32) / 255.0
    else:  # 거칠기만 있는 에셋 (rock_moss_set_01): AO 없음, 비금속
        r = np.asarray(Image.open(src / f"{pid}_rough_{res}.jpg").convert("L"), np.float32) / 255.0
        arm = np.stack([np.ones_like(r), r, np.zeros_like(r)], -1)
    a = np.asarray(alb, np.float32) / 255.0 * (0.5 + 0.5 * arm[..., :1])
    lum = a.mean(-1, keepdims=True)
    a = (lum + (a - lum) * sat) * gain
    Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8)).save(TEX / f"ph_{out}_albedo.jpg", quality=90, optimize=True)
    Image.open(src / f"{pid}_nor_gl_{res}.jpg").convert("RGB").save(TEX / f"ph_{out}_normal.jpg", quality=92, optimize=True)
    mr = arm.copy()
    mr[..., 0] = 1.0
    Image.fromarray((mr * 255 + .5).astype(np.uint8)).save(TEX / f"ph_{out}_mr.jpg", quality=90, optimize=True)


TREES = ROOT / "out" / "ph_trees"  # blender_tree.py 출력(잎 원본 포함이라 큼, 저장소 제외)


def _components(t):
    """삼각형 -> 연결 조각 번호 (잎·잔가지는 정점 번호가 조각별로 이어진다)."""
    mn, mx = t.min(1), t.max(1)
    o = np.argsort(mn, kind="stable")
    run = np.maximum.accumulate(mx[o])
    start = np.r_[True, mn[o][1:] > run[:-1]]
    lab = np.empty(len(t), np.int64)
    lab[o] = np.cumsum(start) - 1
    return lab


def _subsample(p, n, uv, idx, keep, grow, seed):
    """조각(잎·잔가지)을 keep 비율만 남기고 각자 무게중심을 기준으로 grow 배 키운다 (수관 밀도 유지)."""
    t = idx.reshape(-1, 3)
    lab = _components(t)
    nc = lab.max() + 1
    rng = np.random.default_rng(seed)
    sel = rng.random(nc) < keep
    tm = sel[lab]
    t = t[tm]
    lab = lab[tm]
    used, inv = np.unique(t.reshape(-1), return_inverse=True)
    p2, n2, uv2 = p[used].copy(), n[used], uv[used]
    t2 = inv.reshape(-1, 3)
    vlab = np.empty(len(used), np.int64)
    vlab[t2.reshape(-1)] = np.repeat(lab, 3)
    cnt = np.bincount(vlab, minlength=nc).astype(np.float64)
    cen = np.zeros((nc, 3))
    for k in range(3):
        cen[:, k] = np.bincount(vlab, weights=p2[:, k], minlength=nc) / np.maximum(cnt, 1)
    p2 = cen[vlab] + (p2 - cen[vlab]) * grow
    return p2, n2, uv2, t2.reshape(-1)


def tree_parts(pid: str, height: float, lod: int, seed=7):
    """Poly Haven 나무 -> {'bark': 줄기, 'twig': 가지, 'leaf_ph': 잎} Mesh (바닥 중앙 원점, 높이 height m).
    lod 0 = 근경(잎 7%·가지 50% 남김), 1 = 중경(잎 2%·가지 20%, 더 크게)."""
    f = TREES / f"{pid}.gltf"
    doc = json.loads(f.read_text(encoding="utf-8"))
    binb = (TREES / doc["buffers"][0]["uri"]).read_bytes()
    raw = {}
    for pr in doc["meshes"][0]["primitives"] if len(doc["meshes"]) == 1 else [q for m in doc["meshes"] for q in m["primitives"]]:
        name = doc["materials"][pr["material"]]["name"]
        key = "leaf_ph" if "leaves" in name else "twig" if "branch" in name else "bark"
        at = pr["attributes"]
        arr = [_acc(doc, binb, at["POSITION"]).astype(np.float64), _acc(doc, binb, at["NORMAL"]).astype(np.float64),
               _acc(doc, binb, at["TEXCOORD_0"]).astype(np.float64), _acc(doc, binb, pr["indices"]).reshape(-1).astype(np.int64)]
        if key in raw:  # 같은 재질 조각이 여러 prim 이면 이어 붙임
            q = raw[key]
            arr[3] = np.concatenate([q[3], arr[3] + len(q[0])])
            arr = [np.concatenate([a, b]) if i < 3 else arr[3] for i, (a, b) in enumerate(zip(q, arr))]
        raw[key] = arr
    allp = np.concatenate([v[0] for v in raw.values()])
    lo, hi = allp.min(0), allp.max(0)
    s = height / (hi[1] - lo[1])
    trunk_p = raw["bark"][0]
    base = trunk_p[trunk_p[:, 1] < lo[1] + 0.1 * (hi[1] - lo[1])]
    c = np.array([base[:, 0].mean(), lo[1], base[:, 2].mean()])
    keep = {0: {"leaf_ph": (0.12, 2.35), "twig": (0.6, 1.0)}, 1: {"leaf_ph": (0.04, 3.5), "twig": (0.25, 1.0)}}[lod]
    out = {}
    for key, (p, n, uv, idx) in raw.items():
        if key != "bark":
            kp, gr = keep[key]
            p, n, uv, idx = _subsample(p, n, uv, idx, kp, gr, seed)
        m = Mesh()
        m.add((p - c) * s, n, uv, idx)
        out[key] = m
    return out
