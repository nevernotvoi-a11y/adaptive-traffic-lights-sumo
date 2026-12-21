"""Run matched seeds per strategy and grid; draw reproducible charts."""

import argparse
import csv
import os
from pathlib import Path
import subprocess
import sys
from statistics import mean, stdev

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results"
METRICS = ("wait", "duration", "queue", "by600", "no_stop", "messages")
MODES = ("fixed", "local", "wave")


def write(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def measure(size):
    os.environ["SUMO_GRID_SIZE"] = str(size)
    sys.path.insert(0, str(ROOT / "src"))
    from simulation import evaluate
    from training import load_model

    policy = load_model()
    rows = []
    for seed in range(42, 52):
        for mode in MODES:
            result, *_ = evaluate(mode, policy, seed=seed)
            rows.append(dict(agents=size, **result))
        print(size, seed, flush=True)
    write(OUT / f"scale_{size}.csv", rows)


def charts():
    rows = []
    for size in (4, 6, 9):
        with (OUT / f"scale_{size}.csv").open(encoding="utf-8-sig") as stream:
            rows.extend(csv.DictReader(stream))
    write(OUT / "scale_runs.csv", rows)
    summary = []
    for size in (4, 6, 9):
        for mode in MODES:
            sample = [
                r
                for r in rows
                if int(r["agents"]) == size and r["mode"] == mode
            ]
            assert {int(r["seed"]) for r in sample} == set(
                range(42, 52)
            ) and len(sample) == 10
            entry = dict(agents=size, mode=mode, runs=len(sample))
            for key in METRICS:
                values = [float(r[key]) for r in sample]
                entry[key] = round(mean(values), 5)
                entry[key + "_sd"] = round(stdev(values), 5)
            summary.append(entry)
    write(OUT / "scale_summary.csv", summary)
    colors = dict(fixed="#556780", local="#af5725", wave="#087467")
    labels = dict(fixed="Таймер", local="Локальный", wave="Координация")
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="920" height="800" '
        'viewBox="0 0 920 800" font-family="Arial" fill="#183043">'
        '<rect width="920" height="800" fill="white"/>',
        '<text x="30" y="40" font-size="26">'
        'Влияние размера сети на движение</text>',
        '<text x="30" y="70">'
        'Среднее ± выборочное стандартное отклонение по 10 прогонам</text>',
    ]
    for j, (key, title) in enumerate(
        [
            ("wait", "Ожидание за поездку, с"),
            ("duration", "Длительность поездки, с"),
            ("queue", "Очередь на всей сети, машин"),
        ]
    ):
        start = 110 + 230 * j
        peak = max(r[key] + r[key + "_sd"] for r in summary)
        svg.append(f'<text x="30" y="{start}" font-size="20">{title}</text>')
        for i, r in enumerate(summary):
            y = start + 19 + 21 * i
            width = 420 * r[key] / peak
            delta = 420 * r[key + "_sd"] / peak
            end = 225 + width
            svg.append(
                f'<text x="35" y="{y+5}">{r["agents"]} · '
                f'{labels[r["mode"]]}</text>'
                f'<rect x="225" y="{y-7}" width="{width:.2f}" height="13" '
                f'fill="{colors[r["mode"]]}"/>'
                f'<path d="M{end-delta} {y}h{2*delta}m0 -4v8m{-2*delta} -8v8" '
                'fill="none" stroke="#15202a"/>'
                f'<text x="695" y="{y+5}">'
                f'{r[key]:.2f} ± {r[key+"_sd"]:.2f}</text>'
            )
    (OUT / "scale.svg").write_text("".join(svg) + "</svg>", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, choices=(4, 6, 9))
    parser.add_argument("--charts-only", action="store_true")
    args = parser.parse_args()
    if args.size:
        measure(args.size)
    else:
        if not args.charts_only:
            for n in (4, 6, 9):
                subprocess.run(
                    [sys.executable, __file__, "--size", str(n)], check=True
                )
        charts()
