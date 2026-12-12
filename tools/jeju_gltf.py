"""glTF 2.0 작성기 + 절차적 지오메트리 유틸 (fastgltf::validate 통과 규약).

- 모든 accessor 에 min/max, bufferView 는 4바이트 정렬, 인덱스는 UNSIGNED_INT 삼각형.
- POSITION / NORMAL / TANGENT / TEXCOORD_0 항상 제공, 노멀·탄젠트 정규화, tangent.w = ±1.
- 텍스처는 외부 상대경로 PNG URI 만 사용 (YunReal extract_texture_path 규약).
- 탄젠트 규약: T = dP/du, B = cross(N, T) * w = dP/dv 방향.
  노멀맵 생성기는 ts = normalize(-df/du, -df/dv, 1) 로 이 규약에 맞춘다.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

FLOAT = 5126
UINT = 5125
ARRAY_BUFFER = 34962
ELEMENT_ARRAY_BUFFER = 34963


# --------------------------------------------------------------------------------------
# 메시 데이터
# --------------------------------------------------------------------------------------
class Mesh:
    """한 머티리얼 단위의 삼각형 묶음."""

    def __init__(self):
        self.p: list[np.ndarray] = []
        self.n: list[np.ndarray] = []
        self.uv: list[np.ndarray] = []
        self.i: list[np.ndarray] = []
        self.c: np.ndarray | None = None  # 선택: 정점별 RGBA (COLOR_0, 식생 바람 가중치). set_colors 로 통째로 단다
        self._count = 0

    def add(self, p, n, uv, idx):
        p = np.asarray(p, np.float64).reshape(-1, 3)
        n = np.asarray(n, np.float64).reshape(-1, 3)
        uv = np.asarray(uv, np.float64).reshape(-1, 2)
        idx = np.asarray(idx, np.int64).reshape(-1)
        self.p.append(p)
        self.n.append(n)
        self.uv.append(uv)
        self.i.append(idx + self._count)
        self._count += len(p)
        self.c = None
        return self

    def extend(self, other: "Mesh", m4=None):
        if not other.p:
            return self
        p, n, uv, idx = other.arrays()
        if m4 is not None:
            p = (np.c_[p, np.ones(len(p))] @ m4.T)[:, :3]
            nm = np.linalg.inv(m4[:3, :3]).T
            n = n @ nm.T
        return self.add(p, n, uv, idx)

    def arrays(self):
        return (np.concatenate(self.p), np.concatenate(self.n), np.concatenate(self.uv),
                np.concatenate(self.i))

    @property
    def empty(self):
        return self._count == 0

    def set_colors(self, rgba):
        """정점 전체의 COLOR_0 (N x 4, 0~1). 이후 add/extend 하면 지워진다."""
        rgba = np.asarray(rgba, np.float64).reshape(-1, 4)
        assert len(rgba) == self._count, "COLOR_0 개수가 정점 수와 다릅니다"
        self.c = rgba
        return self


def compute_tangents(p, n, uv, idx):
    """UV 미분 기반 탄젠트 (w 는 B=dP/dv 방향 부호)."""
    tri = idx.reshape(-1, 3)
    p0, p1, p2 = p[tri[:, 0]], p[tri[:, 1]], p[tri[:, 2]]
    w0, w1, w2 = uv[tri[:, 0]], uv[tri[:, 1]], uv[tri[:, 2]]
    e1, e2 = p1 - p0, p2 - p0
    d1, d2 = w1 - w0, w2 - w0
    r = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(r) < 1e-12, 1e-12, r)
    sdir = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) / r[:, None]
    tdir = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) / r[:, None]
    tan1 = np.zeros_like(p)
    tan2 = np.zeros_like(p)
    for k in range(3):
        np.add.at(tan1, tri[:, k], sdir)
        np.add.at(tan2, tri[:, k], tdir)
    t = tan1 - n * np.sum(n * tan1, axis=1, keepdims=True)
    ln = np.linalg.norm(t, axis=1)
    bad = ln < 1e-8
    if np.any(bad):  # 퇴화 UV: 노멀에 직교하는 임의 탄젠트
        up = np.where(np.abs(n[bad, 1:2]) < 0.999, [[0.0, 1.0, 0.0]], [[1.0, 0.0, 0.0]])
        alt = np.cross(n[bad], up)
        t[bad] = alt
        ln[bad] = np.linalg.norm(alt, axis=1)
    t = t / np.maximum(ln, 1e-12)[:, None]
    w = np.where(np.sum(np.cross(n, t) * tan2, axis=1) < 0.0, -1.0, 1.0)
    return np.c_[t, w]


def normalize(v):
    v = np.asarray(v, np.float64)
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


# --------------------------------------------------------------------------------------
# 변환 행렬
# --------------------------------------------------------------------------------------
def m_translate(x, y, z):
    m = np.eye(4)
    m[:3, 3] = [x, y, z]
    return m


def m_scale(x, y=None, z=None):
    y = x if y is None else y
    z = x if z is None else z
    return np.diag([x, y, z, 1.0])


def m_rot_x(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]], float)


def m_rot_y(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], float)


def m_rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)


def chain(*ms):
    out = np.eye(4)
    for m in ms:
        out = out @ m
    return out


def quat_from_euler_yxz(pitch, yaw, roll):
    """YunReal euler_yxz_deg 규약 R = Ry(yaw) * Rx(pitch) * Rz(roll) -> glTF (x,y,z,w)."""
    def q_axis(ax, deg):
        h = math.radians(deg) * 0.5
        s = math.sin(h)
        return np.array([ax[0] * s, ax[1] * s, ax[2] * s, math.cos(h)])

    def qmul(a, b):
        ax, ay, az, aw = a
        bx, by, bz, bw = b
        return np.array([aw * bx + ax * bw + ay * bz - az * by,
                         aw * by - ax * bz + ay * bw + az * bx,
                         aw * bz + ax * by - ay * bx + az * bw,
                         aw * bw - ax * bx - ay * by - az * bz])

    q = qmul(qmul(q_axis((0, 1, 0), yaw), q_axis((1, 0, 0), pitch)), q_axis((0, 0, 1), roll))
    return (q / np.linalg.norm(q)).tolist()


# --------------------------------------------------------------------------------------
# 기본 도형 (모두 로컬 좌표, UV 는 미터 단위 스케일 uv_scale 로 반복)
# --------------------------------------------------------------------------------------
def grid_surface(fn, nu, nv, uv_scale=(1.0, 1.0), closed_u=False):
    """fn(u, v) -> 위치 (u,v in [0,1]) 파라메트릭 곡면. 노멀은 수치 미분."""
    us = np.linspace(0.0, 1.0, nu + 1)
    vs = np.linspace(0.0, 1.0, nv + 1)
    U, V = np.meshgrid(us, vs)
    P = fn(U, V)
    e = 1e-4
    Pu = fn(np.clip(U + e, 0, 1 + (e if closed_u else 0)), V) - fn(np.clip(U - e, -(e if closed_u else 0), 1), V)
    Pv = fn(U, np.clip(V + e, 0, 1)) - fn(U, np.clip(V - e, 0, 1))
    N = np.cross(Pv, Pu)
    N = normalize(N.reshape(-1, 3))
    uv = np.stack([U * uv_scale[0], V * uv_scale[1]], -1).reshape(-1, 2)
    idx = []
    W = nu + 1
    for j in range(nv):
        for i in range(nu):
            a = j * W + i
            idx += [a, a + W, a + 1, a + 1, a + W, a + W + 1]
    return Mesh().add(P.reshape(-1, 3), N, uv, idx)


def lathe(profile, segments=24, uv_scale=(1.0, 1.0), twist_noise=None):
    """profile: [(r, y), ...] 아래->위. Y 축 회전체."""
    prof = np.asarray(profile, float)
    # 프로파일 길이 기반 v
    seg = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(prof, axis=0), axis=1))]
    circ = 2 * math.pi * max(prof[:, 0].max(), 0.05)
    nu, nv = segments, len(prof) - 1
    P = np.zeros((nv + 1, nu + 1, 3))
    UV = np.zeros((nv + 1, nu + 1, 2))
    for j, (r, y) in enumerate(prof):
        for i in range(nu + 1):
            a = 2 * math.pi * i / nu
            rr = r
            if twist_noise is not None:
                rr = r * (1.0 + twist_noise(a, y))
            P[j, i] = [rr * math.cos(a), y, rr * math.sin(a)]
            UV[j, i] = [i / nu * circ * uv_scale[0], seg[j] * uv_scale[1]]
    # 노멀: 인접 차분
    N = np.zeros_like(P)
    for j in range(nv + 1):
        for i in range(nu + 1):
            i0, i1 = (i - 1) % nu, (i + 1) % nu
            j0, j1 = max(j - 1, 0), min(j + 1, nv)
            du = P[j, i1] - P[j, i0]
            dv = P[j1, i] - P[j0, i]
            N[j, i] = np.cross(dv, du)  # 아래의 삼각형 와인딩과 같은 쪽 (아래->위 프로파일이면 바깥)
    N = N.reshape(-1, 3)
    ln = np.linalg.norm(N, axis=1)
    # 극점(r=0) 보정: 축 방향 (시작 극점은 아래, 끝 극점은 위)
    flat = ln < 1e-9
    N[flat] = [0, 1, 0]
    N[: nu + 1][flat[: nu + 1]] = [0, -1, 0]
    N = normalize(N)
    idx = []
    W = nu + 1
    for j in range(nv):
        for i in range(nu):
            a = j * W + i
            idx += [a, a + W, a + 1, a + 1, a + W, a + W + 1]
    return Mesh().add(P.reshape(-1, 3), N, UV.reshape(-1, 2), idx)


def box(sx, sy, sz, uv_scale=1.0, center=(0, 0, 0)):
    hx, hy, hz = sx / 2, sy / 2, sz / 2
    cx, cy, cz = center
    faces = [
        ((0, 0, 1), (1, 0, 0), (0, 1, 0), hz, sx, sy),
        ((0, 0, -1), (-1, 0, 0), (0, 1, 0), hz, sx, sy),
        ((1, 0, 0), (0, 0, -1), (0, 1, 0), hx, sz, sy),
        ((-1, 0, 0), (0, 0, 1), (0, 1, 0), hx, sz, sy),
        ((0, 1, 0), (1, 0, 0), (0, 0, -1), hy, sx, sz),
        ((0, -1, 0), (1, 0, 0), (0, 0, 1), hy, sx, sz),
    ]
    m = Mesh()
    for nrm, uax, vax, off, w, h in faces:
        nrm, uax, vax = np.array(nrm, float), np.array(uax, float), np.array(vax, float)
        c = nrm * off + [cx, cy, cz]
        pts = [c - uax * w / 2 - vax * h / 2, c + uax * w / 2 - vax * h / 2,
               c + uax * w / 2 + vax * h / 2, c - uax * w / 2 + vax * h / 2]
        uv = [(0, h * uv_scale), (w * uv_scale, h * uv_scale), (w * uv_scale, 0), (0, 0)]
        m.add(pts, [nrm] * 4, uv, [0, 1, 2, 0, 2, 3])
    return m


def prism(radius_bottom, radius_top, height, sides, uv_scale=1.0, cap_top=True, cap_bottom=False,
          y0=0.0, phase=0.0):
    """n각 기둥(평면 셰이딩) — 육각 주상절리·팔각 등대·각기둥."""
    m = Mesh()
    angs = [phase + 2 * math.pi * k / sides for k in range(sides + 1)]
    for k in range(sides):
        a0, a1 = angs[k], angs[k + 1]
        b0 = np.array([radius_bottom * math.cos(a0), y0, radius_bottom * math.sin(a0)])
        b1 = np.array([radius_bottom * math.cos(a1), y0, radius_bottom * math.sin(a1)])
        t0 = np.array([radius_top * math.cos(a0), y0 + height, radius_top * math.sin(a0)])
        t1 = np.array([radius_top * math.cos(a1), y0 + height, radius_top * math.sin(a1)])
        n = normalize(np.cross(t0 - b0, b1 - b0))
        if np.dot(n, (b0 + b1) * [1, 0, 1]) < 0:
            n = -n
        w = np.linalg.norm(b1 - b0)
        u0 = k * w * uv_scale
        m.add([b0, b1, t1, t0], [n] * 4,
              [(u0, height * uv_scale), (u0 + w * uv_scale, height * uv_scale), (u0 + w * uv_scale, 0), (u0, 0)],
              [0, 2, 1, 0, 3, 2])
    for cap, y, r, up in ((cap_top, y0 + height, radius_top, 1), (cap_bottom, y0, radius_bottom, -1)):
        if not cap or r <= 0:
            continue
        pts = [[0, y, 0]] + [[r * math.cos(a), y, r * math.sin(a)] for a in angs[:-1]]
        uv = [(0.5 * r * uv_scale, 0.5 * r * uv_scale)] + [
            ((0.5 + 0.5 * math.cos(a)) * r * uv_scale, (0.5 + 0.5 * math.sin(a)) * r * uv_scale) for a in angs[:-1]]
        idx = []
        for k in range(sides):
            a, b = 1 + k, 1 + (k + 1) % sides
            idx += [0, b, a] if up > 0 else [0, a, b]
        m.add(pts, [[0, up, 0]] * len(pts), uv, idx)
    return m


def ellipsoid(rx, ry, rz, rings=10, sectors=16, uv_scale=1.0, deform=None):
    def fn(U, V):
        th = U * 2 * math.pi
        ph = V * math.pi
        x = np.sin(ph) * np.cos(th)
        y = -np.cos(ph)
        z = np.sin(ph) * np.sin(th)
        P = np.stack([x * rx, y * ry, z * rz], -1)
        if deform is not None:
            P = P * (1.0 + deform(x, y, z))[..., None]
        return P
    m = grid_surface(fn, sectors, rings, uv_scale=(2 * math.pi * max(rx, rz) * uv_scale, math.pi * ry * uv_scale),
                     closed_u=True)
    # 바깥 방향 노멀 보정
    p, n, uv, idx = m.arrays()
    s = np.sign(np.sum(n * p, axis=1))
    n = n * np.where(s == 0, 1, s)[:, None]
    # 극점 노멀 보정
    pole = np.linalg.norm(p[:, [0, 2]], axis=1) < 1e-6
    n[pole] = np.c_[np.zeros(pole.sum()), np.sign(p[pole, 1]), np.zeros(pole.sum())]
    return Mesh().add(p, normalize(n), uv, idx)


def card(width, height, u0=0.0, u1=1.0, v0=0.0, v1=1.0, bend=0.0, segs=1):
    """세로 카드(XY 평면, 아래 중심 원점). bend: 끝이 +Z 로 휘는 정도(m)."""
    m = Mesh()
    pts, nrm, uv = [], [], []
    for j in range(segs + 1):
        t = j / segs
        y = height * t
        z = bend * t * t
        dz = 2 * bend * t / max(height, 1e-6)
        nn = normalize(np.array([0.0, -dz, 1.0]))
        for i, x in enumerate((-width / 2, width / 2)):
            pts.append([x, y, z])
            nrm.append(nn)
            uv.append([u0 + (u1 - u0) * i, v1 - (v1 - v0) * t])
    idx = []
    for j in range(segs):
        a = j * 2
        idx += [a, a + 1, a + 3, a, a + 3, a + 2]
    return m.add(pts, nrm, uv, idx)


# --------------------------------------------------------------------------------------
# glTF 빌더
# --------------------------------------------------------------------------------------
class GltfBuilder:
    def __init__(self, name: str):
        self.name = name
        self.bin = bytearray()
        self.doc = {
            "asset": {"version": "2.0", "generator": "JEJU OLLE generate_jeju_world.py"},
            "scene": 0, "scenes": [{"name": name, "nodes": []}],
            "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [],
            "buffers": [], "textures": [], "images": [], "samplers": [
                {"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        }
        self.ext_used: set[str] = set()
        self._img_index: dict[str, int] = {}
        self.tri_count = 0

    # ---- buffers ----
    def _view(self, data: bytes, target):
        while len(self.bin) % 4:
            self.bin.append(0)
        off = len(self.bin)
        self.bin += data
        bv = {"buffer": 0, "byteOffset": off, "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.doc["bufferViews"].append(bv)
        return len(self.doc["bufferViews"]) - 1

    def _accessor(self, arr, gl_type, target):
        if gl_type == "SCALAR":
            a = np.asarray(arr, np.uint32).reshape(-1)
            view = self._view(a.tobytes(), target)
            acc = {"bufferView": view, "componentType": UINT, "count": int(a.size), "type": "SCALAR",
                   "min": [int(a.min())], "max": [int(a.max())]}
        else:
            a = np.ascontiguousarray(arr, np.float32)
            view = self._view(a.tobytes(), target)
            acc = {"bufferView": view, "componentType": FLOAT, "count": int(a.shape[0]), "type": gl_type,
                   "min": [float(v) for v in a.min(axis=0)], "max": [float(v) for v in a.max(axis=0)]}
        self.doc["accessors"].append(acc)
        return len(self.doc["accessors"]) - 1

    # ---- textures / materials ----
    def texture(self, uri: str) -> int:
        if uri not in self._img_index:
            self.doc["images"].append({"uri": uri})
            self.doc["textures"].append({"sampler": 0, "source": len(self.doc["images"]) - 1})
            self._img_index[uri] = len(self.doc["textures"]) - 1
        return self._img_index[uri]

    def material(self, name, base=None, normal=None, mr=None, emissive_tex=None, color=(1, 1, 1, 1),
                 metallic=0.0, roughness=1.0, emissive=(0, 0, 0), emissive_strength=1.0,
                 alpha="OPAQUE", cutoff=0.5, double_sided=False, transmission=None, ior=None,
                 attenuation=None, attenuation_color=None, normal_scale=1.0) -> int:
        pbr = {"baseColorFactor": [float(c) for c in color], "metallicFactor": float(metallic),
               "roughnessFactor": float(roughness)}
        if base:
            pbr["baseColorTexture"] = {"index": self.texture(base)}
        if mr:
            pbr["metallicRoughnessTexture"] = {"index": self.texture(mr)}
        mat = {"name": name, "pbrMetallicRoughness": pbr, "alphaMode": alpha, "doubleSided": bool(double_sided)}
        if alpha == "MASK":
            mat["alphaCutoff"] = float(cutoff)
        if normal:
            mat["normalTexture"] = {"index": self.texture(normal), "scale": float(normal_scale)}
        if emissive_tex:
            mat["emissiveTexture"] = {"index": self.texture(emissive_tex)}
        if any(e > 0 for e in emissive):
            mat["emissiveFactor"] = [float(min(e, 1.0)) for e in emissive]
            if emissive_strength != 1.0:
                mat.setdefault("extensions", {})["KHR_materials_emissive_strength"] = {
                    "emissiveStrength": float(emissive_strength)}
                self.ext_used.add("KHR_materials_emissive_strength")
        if transmission is not None:
            mat.setdefault("extensions", {})["KHR_materials_transmission"] = {"transmissionFactor": float(transmission)}
            self.ext_used.add("KHR_materials_transmission")
        if ior is not None:
            mat.setdefault("extensions", {})["KHR_materials_ior"] = {"ior": float(ior)}
            self.ext_used.add("KHR_materials_ior")
        if attenuation is not None:
            vol = {"thicknessFactor": 1.0, "attenuationDistance": float(attenuation)}
            if attenuation_color is not None:
                vol["attenuationColor"] = [float(c) for c in attenuation_color]
            mat.setdefault("extensions", {})["KHR_materials_volume"] = vol
            self.ext_used.add("KHR_materials_volume")
        self.doc["materials"].append(mat)
        return len(self.doc["materials"]) - 1

    # ---- meshes / nodes ----
    def mesh(self, name, parts: list[tuple[Mesh, int]]) -> int:
        prims = []
        for m, mat in parts:
            if m.empty:
                continue
            p, n, uv, idx = m.arrays()
            n = normalize(n)
            t = compute_tangents(p, n, uv, idx)
            self.tri_count += len(idx) // 3
            attrs = {
                "POSITION": self._accessor(p, "VEC3", ARRAY_BUFFER),
                "NORMAL": self._accessor(n, "VEC3", ARRAY_BUFFER),
                "TANGENT": self._accessor(t, "VEC4", ARRAY_BUFFER),
                "TEXCOORD_0": self._accessor(uv, "VEC2", ARRAY_BUFFER),
            }
            if m.c is not None:
                attrs["COLOR_0"] = self._accessor(m.c, "VEC4", ARRAY_BUFFER)
            prims.append({"attributes": attrs, "indices": self._accessor(idx, "SCALAR", ELEMENT_ARRAY_BUFFER),
                          "material": mat, "mode": 4})
        assert prims, f"empty mesh {name}"
        self.doc["meshes"].append({"name": name, "primitives": prims})
        return len(self.doc["meshes"]) - 1

    def node(self, mesh, t=(0, 0, 0), r=None, s=None, name=None):
        nd = {"mesh": mesh, "translation": [float(v) for v in t]}
        if name:
            nd["name"] = name
        if r is not None:
            nd["rotation"] = [float(v) for v in r]
        if s is not None:
            nd["scale"] = [float(v) for v in (s if hasattr(s, "__len__") else (s, s, s))]
        self.doc["nodes"].append(nd)
        self.doc["scenes"][0]["nodes"].append(len(self.doc["nodes"]) - 1)
        return len(self.doc["nodes"]) - 1

    def save(self, path: Path):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        bin_name = path.stem + ".bin"
        while len(self.bin) % 4:
            self.bin.append(0)
        self.doc["buffers"] = [{"uri": bin_name, "byteLength": len(self.bin)}]
        for k in ("textures", "images", "materials"):
            if not self.doc[k]:
                del self.doc[k]
        if not self.doc.get("textures"):
            self.doc.pop("samplers", None)
        if self.ext_used:
            self.doc["extensionsUsed"] = sorted(self.ext_used)
        (path.parent / bin_name).write_bytes(bytes(self.bin))
        path.write_text(json.dumps(self.doc, separators=(",", ":")), encoding="utf-8")
        return {"file": path.name, "nodes": len(self.doc["nodes"]), "meshes": len(self.doc["meshes"]),
                "triangles": self.tri_count, "bytes": len(self.bin)}
