"""생성 glTF의 삼각형 와인딩(CCW = 앞면)이 정점 법선과 같은 쪽인지 검사한다.

    python tools/check_winding.py [meshes 폴더]    # 불일치가 있으면 종료 코드 1

soft_normals() 를 쓰는 잎 카드 머티리얼은 법선이 의도적으로 면 방향과 다르므로 제외한다.
퇴화 삼각형(극점)은 면 방향이 없어 건너뛴다.
실패: 세 정점 법선이 모두 면 반대쪽 (와인딩 오류).
경고: 평균은 반대지만 일부 정점 법선은 같은 쪽 — 거친 변형 돌의 법선 편차라 실패로 치지 않고 개수만 알린다.
"""
import json
import sys
from pathlib import Path

import numpy as np

LEAF_CARDS = {"leaf_tangerine", "leaf_camellia", "leaf_forest", "palm_frond", "eulalia", "grass", "ph_citrus_leaf"}


def check(path: Path):
    """(머티리얼, 메시, 불일치 수, 경고 수, 삼각형 수) 를 프리미티브마다 낸다."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    blob = (path.parent / doc["buffers"][0]["uri"]).read_bytes()

    def read(i, width):
        a = doc["accessors"][i]
        off = doc["bufferViews"][a["bufferView"]]["byteOffset"]
        dtype = np.uint32 if a["componentType"] == 5125 else np.float32
        return np.frombuffer(blob, dtype, a["count"] * width, off).reshape(-1, width)

    for mesh in doc["meshes"]:
        for prim in mesh["primitives"]:
            mat = doc["materials"][prim["material"]]["name"]
            if mat in LEAF_CARDS:
                continue
            p = read(prim["attributes"]["POSITION"], 3).astype(np.float64)
            n = read(prim["attributes"]["NORMAL"], 3).astype(np.float64)
            tri = read(prim["indices"], 1).reshape(-1, 3)
            p0, p1, p2 = p[tri[:, 0]], p[tri[:, 1]], p[tri[:, 2]]
            face = np.cross(p1 - p0, p2 - p0)
            area = np.linalg.norm(face, axis=1)
            ok = area > 1e-10
            dots = np.einsum("ij,ikj->ik", face[ok], n[tri[ok]])
            bad = (dots < 0).all(axis=1)
            warn = ~bad & (dots.sum(axis=1) < 0)
            yield mat, mesh["name"], int(bad.sum()), int(warn.sum()), int(ok.sum())


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[1] / "assets" / "meshes"
    files = sorted(root.glob("*.gltf"))
    assert files, f"glTF 없음: {root}"
    total_bad = total_warn = 0
    for f in files:
        agg = {}
        for mat, mesh, bad, warn, count in check(f):
            total_warn += warn
            a = agg.setdefault(mat, [0, 0, set()])
            a[0] += bad
            a[1] += count
            if bad:
                a[2].add(mesh)
        for mat, (bad, count, meshes) in agg.items():
            if bad:
                print(f"FAIL {f.name:24s} {mat:16s} {bad:7d}/{count:<7d} 예: {sorted(meshes)[:4]}")
                total_bad += bad
    print(f"파일 {len(files)}개, 불일치 삼각형 {total_bad}개, 경고 {total_warn}개")
    sys.exit(1 if total_bad else 0)


if __name__ == "__main__":
    main()
