"""Парные эксперименты с одинаковыми seed и спросом."""

import csv
import hashlib
import json
from statistics import mean, stdev

from agents import QTable
from simulation import (
    CONFIG,
    ROOT,
    NODES,
    MODES,
    NETWORK,
    ROUTES,
    RESULTS,
    evaluate,
)
from training import MODEL, load_model

SEEDS = tuple(range(42, 52))
METRICS = (
    "arrived",
    "by600",
    "wait",
    "p95",
    "duration",
    "queue",
    "max_queue",
    "no_stop",
    "collisions",
    "teleports",
    "messages",
    "priority_steps",
    "ambulance",
    "ems1",
    "ems2",
    "ems3",
    "ems4",
)


def save_csv(file, header, rows):
    with file.open("w", newline="", encoding="utf-8-sig") as out:
        writer = csv.writer(out)
        writer.writerow(header)
        for row in rows:
            writer.writerow(
                round(v, 6) if isinstance(v, float) else v for v in row
            )


def fingerprint():
    files = [
        CONFIG,
        ROUTES,
        NETWORK,
        MODEL,
        ROOT / "src/agents.py",
        ROOT / "src/simulation.py",
    ]
    # Git may convert line endings on checkout. Hash the text consistently.
    return {
        p.name: hashlib.sha256(
            p.read_bytes().replace(b"\r\n", b"\n")
        ).hexdigest()
        for p in files
    }


def describe(rows, metric):
    """Return mean and sample standard deviation of an available metric."""
    values = [row[metric] for row in rows if row.get(metric) is not None]
    if not values:
        return None, None
    return mean(values), stdev(values) if len(values) > 1 else None


def compare(seeds=SEEDS):
    learned = load_model()
    initial = {n: QTable() for n in NODES}
    checksums = fingerprint()
    runs, queues, trace = [], [], []
    scenarios = [("normal", m, False) for m in MODES]
    # Диагностика вклада обучения при тех же сообщениях и сдвиге фаз.
    scenarios.append(("untrained", "wave", False))
    scenarios += [("emergency", m, False) for m in MODES]
    scenarios += [("emergency", m, True) for m in ("local", "wave")]
    for seed in seeds:
        for scenario, mode, priority in scenarios:
            normal = scenario == "normal"
            sample = seed == seeds[0] and (normal or priority)
            row, series, events = evaluate(
                mode,
                initial if scenario == "untrained" else learned,
                seed=seed,
                emergency=scenario == "emergency",
                priority=priority,
                trace=sample,
                measure_stops=normal,
            )
            row["scenario"] = scenario
            runs.append(row)
            if normal:
                queues.extend((seed, mode, *s, sum(s[1:])) for s in series)
            if sample:
                trace.extend((seed, mode, int(priority), *e) for e in events)
            extra = (
                f"  скорая {row['ambulance']:.2f} с"
                if row["emergency"]
                else ""
            )
            print(
                f"{len(runs):2d}/{len(scenarios)*len(seeds)}  "
                f"seed={seed}  {scenario:10} "
                f"{mode:6}  {'+' if priority else '-'}   "
                f"ожидание {row['wait']:.2f} с{extra}",
                flush=True,
            )
    if checksums != fingerprint():
        raise RuntimeError(
            "Настройки изменились. Запустите сравнение заново."
        )
    summary = []
    for scenario, mode, priority in scenarios:
        subset = [
            r
            for r in runs
            if (r["scenario"], r["mode"], r["priority"])
            == (scenario, mode, priority)
        ]
        statistics = [describe(subset, key) for key in METRICS]
        averages, deviations = zip(*statistics)
        summary.append(
            (
                scenario,
                mode,
                int(priority),
                len(subset),
                *averages,
                *deviations,
            )
        )
    save_csv(
        RESULTS / "summary.csv",
        [
            "scenario",
            "mode",
            "priority",
            "runs",
            *METRICS,
            *(f"{key}_sd" for key in METRICS),
        ],
        summary,
    )
    save_csv(
        RESULTS / "runs.csv",
        ["scenario", "mode", "priority", "seed", *METRICS],
        (
            (
                r["scenario"],
                r["mode"],
                int(r["priority"]),
                r["seed"],
                *(r.get(k) for k in METRICS),
            )
            for r in runs
        ),
    )
    save_csv(
        RESULTS / "queues.csv",
        ["seed", "mode", "time", *NODES, "total"],
        queues,
    )
    save_csv(
        RESULTS / "decisions.csv",
        (
            "seed",
            "mode",
            "priority",
            "time",
            "agent",
            "queue_v",
            "queue_h",
            "ambulance_v",
            "ambulance_h",
            "reason",
            "phase",
            "state",
            "horizontal_until",
            "next_pulse",
        ),
        trace,
    )
    (RESULTS / "experiment.json").write_text(
        json.dumps(
            {"files": checksums, "seeds": seeds, "runs": len(runs)}, indent=2
        ),
        encoding="utf-8",
    )
    return runs
