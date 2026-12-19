"""capture_views summary.json 의 perf 를 변형별 표로: 중앙값 p50/p95(시점 p95 의 중앙값)·최악 시점 p95·GPU ms. 기준(scene) 대비 증가분도 낸다.
사용: python tools/perf_table.py out/ei/feat1/summary.json [scene]"""
import json, statistics, sys

s = json.load(open(sys.argv[1], encoding="utf8"))["perf"]
base_tag = sys.argv[2] if len(sys.argv) > 2 else "scene"


def stats(v):
    rows = v["views"]
    p50 = statistics.median(r["p50"] for r in rows)
    p95 = statistics.median(r["p95"] for r in rows)
    gpu = statistics.median(r["gpu"] for r in rows if r.get("gpu") is not None)
    return p50, p95, max(r["p95"] for r in rows), gpu, v["over_budget"] if "over_budget" in v else None


b = stats(s[base_tag])
print(f"| 변형 | p50 중앙값 | p95 중앙값 | 최악 시점 p95 | GPU ms 중앙값 | Δp50 | Δp95 | ΔGPU |")
print("|---|---|---|---|---|---|---|---|")
for tag, v in s.items():
    p50, p95, worst, gpu, _ = stats(v)
    print(f"| {tag} | {p50:.2f} | {p95:.2f} | {worst:.2f} | {gpu:.2f} | {p50 - b[0]:+.2f} | {p95 - b[1]:+.2f} | {gpu - b[3]:+.2f} |")
