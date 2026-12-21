"""Автономный отчёт и векторные графики на стандартной библиотеке."""

import csv
import json
import math
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean
from pathlib import Path
from string import Template

from agents import SPLITS, STATES, YELLOW
from experiment import fingerprint
from simulation import RESULTS, MODES, AMBULANCES, SIZE, WIDTH, HEIGHT
from training import MODEL

ASSETS = Path(__file__).resolve().parent

LABEL = dict(
    fixed="Фиксированные циклы",
    local="Локальные правила",
    wave="Зелёная волна",
)
COLORS = dict(
    fixed="#596c87", local="#b85821", wave="#007969", learning="#007969"
)


def read(name):
    with (RESULTS / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def fmt(value, digits=2):
    result = Decimal(str(value)).quantize(
        Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP
    )
    return f"{result:.{digits}f}".replace(".", ",")


def mean_sd(row, key, digits=2):
    """Display mean and sample standard deviation over evaluation seeds."""
    return f"{fmt(row[key], digits)} ± {fmt(row[key + '_sd'], digits)}"


def plot(curves, ymax, step, learning=False):
    """По оси X всегда физическое время или номер эпизода."""
    w, h = 948, 240
    left, right, top, bottom = 40, 918, 18, 201
    xmax = len(next(iter(curves.values()))) if learning else 600

    def x(v):
        return left + (right - left) * v / xmax

    def y(v):
        return bottom - (bottom - top) * v / ymax

    title = (
        "Очередь по эпизодам обучения"
        if learning
        else "Очередь по сети в течение 600 секунд"
    )
    parts = [
        '<svg class="line" xmlns="http://www.w3.org/2000/svg" '
        f'viewBox="0 0 {w} {h}" role="img" aria-label="{title}" '
        'font-family="Segoe UI,Arial,sans-serif" font-size="13">'
    ]
    if not learning:
        parts.append(
            f'<rect x="{x(300)}" y="{top}" width="{right-x(300)}" '
            f'height="{bottom-top}" fill="#f1f6fc"/>'
        )
    for level in range(0, ymax + 1, step):
        parts.append(
            f'<path d="M{left} {y(level)}H{right}" stroke="#dbe4e9"/>'
            f'<text x="{left-10}" y="{y(level)+4}" fill="#4a6074" '
            f'text-anchor="end">{level}</text>'
        )
    ticks = (
        sorted({1, *[round(xmax * i / 5) for i in range(1, 6)]} - {0})
        if learning
        else range(0, 601, 60)
    )
    for v in ticks:
        parts.append(
            f'<text x="{x(v)}" y="225" text-anchor="middle" '
            f'fill="#4a6074">{v}</text>'
        )
    if not learning:
        parts.append(
            f'<path d="M{x(300)} {top}V{bottom}" stroke="#75859c" '
            'stroke-dasharray="4 4"/>'
        )
    for mode, line in curves.items():
        points = " ".join(f"{x(t):.2f},{y(v):.2f}" for t, v in line)
        parts.append(
            f'<polyline data-mode="{mode}" points="{points}" '
            f'stroke="{COLORS[mode]}" stroke-width="2.4" fill="none" '
            'stroke-linejoin="round" stroke-linecap="round"/>'
        )
        if learning and len(line) == 1:
            parts.append(
                f'<circle cx="{x(1)}" cy="{y(line[0][1])}" r="3" '
                f'fill="{COLORS[mode]}"/>'
            )
    return "".join(parts) + "</svg>"


def overview(base, count):
    """Отдельный SVG можно вставить в презентацию или распечатать."""
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 454" '
        'width="960" height="454" '
        'role="img" aria-label="Сравнение трёх режимов работы светофоров" '
        'font-family="Segoe UI,Arial,sans-serif" fill="#172f45">',
        '<rect width="960" height="454" rx="18" fill="#ffffff"/>',
        '<text x="32" y="43" font-size="23" font-weight="650">'
        'Три режима управления светофорами</text>',
        f'<text x="32" y="70" font-size="15" fill="#4a6074">'
        f'SUMO · {SIZE} перекрёстков · '
        f'{int(base["fixed"]["arrived"])} машин · '
        f"среднее ± стандартное отклонение, {count} прогонов</text>",
    ]
    for j, (key, label, suffix, maximum) in enumerate(
        [
            ("wait", "Ожидание на машину", " с", None),
            ("duration", "Время поездки", " с", None),
            ("no_stop", "Без остановки между узлами", " %", 100),
        ]
    ):
        top = 111 + j * 116
        scale = maximum or max(
            base[m][key] + base[m][key + "_sd"] for m in MODES
        )
        parts.append(
            f'<text x="32" y="{top}" font-size="16" font-weight="650">'
            f'{label}</text>'
        )
        for i, m in enumerate(MODES):
            number = base[m][key]
            row = top + 24 + 24 * i
            unit = 510 / max(scale, 0.0001)
            width = unit * number
            delta = unit * base[m][key + "_sd"]
            low, high = 258 + width - delta, 258 + width + delta
            parts.append(
                f'<text x="32" y="{row}" font-size="15">{LABEL[m]}</text>'
                f'<rect x="258" y="{row-11}" width="510" height="12" '
                'rx="3" fill="#edf1f4"/>'
                f'<rect x="258" y="{row-11}" width="{width:.1f}" '
                f'height="12" rx="3" fill="{COLORS[m]}"/>'
                f'<path d="M{low:.1f} {row-5}H{high:.1f} '
                f'M{low:.1f} {row-9}v8 M{high:.1f} {row-9}v8" '
                'stroke="#172f45" fill="none"/>'
                f'<text x="922" y="{row}" text-anchor="end" '
                'font-size="16" font-weight="600">'
                f"{mean_sd(base[m], key, 1 if maximum else 2)}{suffix}</text>"
            )
    return "".join(parts) + "</svg>"


def table(headers, rows, css=""):
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>"
        for row in rows
    )
    return (
        f'<div class="scroll"><table class="{css}"><thead><tr>{head}</tr>'
        f'</thead><tbody>{body}</tbody></table></div>'
    )


def build_report():
    meta = json.loads(
        (RESULTS / "experiment.json").read_text(encoding="utf-8")
    )
    if fingerprint() != meta["files"]:
        raise ValueError(
            "Настройки или модель изменились. Выполни run.cmd compare."
        )
    seeds = meta["seeds"]
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    summary = {
        (r["scenario"], r["mode"], int(r["priority"])): {
            k: float(v)
            for k, v in r.items()
            if v and k not in ("scenario", "mode")
        }
        for r in read("summary.csv")
    }
    base = {m: summary["normal", m, 0] for m in MODES}
    fixed, local, wave = [base[m] for m in MODES]
    before = summary["untrained", "wave", 0]
    no, yes = summary["emergency", "wave", 0], summary["emergency", "wave", 1]
    metrics = []
    for m in MODES:
        p = base[m]
        metrics.append(
            [
                LABEL[m],
                mean_sd(p, "wait"),
                mean_sd(p, "duration"),
                mean_sd(p, "queue"),
                mean_sd(p, "p95", 1),
                mean_sd(p, "by600", 1),
            ]
        )
    chart = overview(base, len(seeds))
    (RESULTS / "comparison.svg").write_text(chart, encoding="utf-8")
    queues = defaultdict(lambda: defaultdict(list))
    for row in read("queues.csv"):
        t = int(row["time"])
        if t <= 600:
            queues[int(row["seed"])][row["mode"]].append(
                (t, int(row["total"]))
            )
    queue_mean = {
        m: [
            (g[0][0], mean(v for t, v in g))
            for g in zip(*(queues[s][m] for s in seeds))
        ]
        for m in MODES
    }
    ceiling = max(
        10,
        math.ceil(
            max(
                v
                for run in queues.values()
                for series in run.values()
                for t, v in series
            )
            / 10
        )
        * 10,
    )
    qchart = plot(queue_mean, ceiling, 10)
    (RESULTS / "queues.svg").write_text(qchart, encoding="utf-8")
    learn = [
        (int(r["episode"]), float(r["mean_queue"]))
        for r in read("learning.csv")
    ]
    learning = plot(
        {"learning": learn},
        max(2, math.ceil(max(v for t, v in learn) / 2) * 2),
        2,
        True,
    )
    (RESULTS / "learning.svg").write_text(learning, encoding="utf-8")
    emergency_rows, bars = [], []
    max_ambulance = max(summary["emergency", m, 0]["ambulance"] for m in MODES)
    for m in MODES:
        for flag in ([0] if m == "fixed" else [0, 1]):
            data = summary["emergency", m, flag]
            label = LABEL[m] + (" · приоритет" if flag else "")
            emergency_rows.append(
                [
                    label,
                    *[
                        fmt(data[f"ems{i+1}"], 1)
                        for i in range(len(AMBULANCES))
                    ],
                    mean_sd(data, "ambulance"),
                    mean_sd(data, "wait"),
                ]
            )
            width = 100 * data["ambulance"] / max_ambulance
            opacity = 1 if flag or m == "fixed" else 0.55
            bars.append(
                f'<div class="bar"><span>{label}</span><div>'
                f'<i style="background:{COLORS[m]};width:{width:.2f}%;'
                f'opacity:{opacity}"></i></div>'
                f'<b>{fmt(data["ambulance"])} с</b></div>'
            )
    policy = []
    for node, states in model["agents"].items():

        def action(state):
            split = SPLITS[max((1, 0, 2), key=lambda a: states[state][a])]
            return f"{split-YELLOW} / {40-split-YELLOW}"

        policy.append([node, *(action(s) for s in STATES)])
    improvement = (
        100 * (1 - wave["wait"] / fixed["wait"]) if fixed["wait"] else 0
    )
    extra = yes["wait"] - no["wait"]
    safety = sum(
        int(r["collisions"]) + int(r["teleports"]) for r in read("runs.csv")
    )
    legend = "".join(
        f'<span><i style="background:{COLORS[m]}"></i>{LABEL[m]}</span>'
        for m in MODES
    )
    opts = "".join(f'<option value="{s}">Прогон {s}</option>' for s in seeds)
    count = int(wave["arrived"])
    template = Template(
        (ASSETS / "report_template.html").read_text(encoding="utf-8")
    )
    html = template.substitute(
        styles=(ASSETS / "report.css").read_text(encoding="utf-8"),
        width=WIDTH,
        height=HEIGHT,
        run_count=meta["runs"],
        fixed_wait=fmt(fixed["wait"]),
        wave_wait=fmt(wave["wait"]),
        improvement=fmt(improvement, 1),
        comparison_chart=chart,
        metrics_table=table(
            [
                "Режим",
                "Ожидание, с",
                "Поездка, с",
                "Очередь, машин",
                "P95, с",
                "Доехали к 600 с",
            ],
            metrics,
        ),
        car_count=count,
        agent_count=SIZE,
        seed_options=opts,
        legend=legend,
        queue_chart=qchart,
        lane_count=4 * SIZE,
        initial_wait=fmt(before["wait"]),
        learning_chart=learning,
        policy_table=table(
            [
                "Агент",
                "Больше машин по вертикали",
                "Потоки близки",
                "Больше по горизонтали",
            ],
            policy,
        ),
        ambulance_gain=fmt(no["ambulance"] - yes["ambulance"]),
        extra_sign="+" if extra >= 0 else "",
        extra_wait=fmt(extra),
        ambulance_bars="".join(bars),
        emergency_table=table(
            ["Режим", "Восток", "Север", "Запад", "Юг", "Скорая", "Легковые"],
            emergency_rows,
        ),
        episodes=model["episodes"],
        first_seed=model["first_seed"],
        last_seed=model["first_seed"] + model["episodes"] - 1,
        seed_count=len(seeds),
        min_seed=min(seeds),
        max_seed=max(seeds),
        safety=safety,
        samples_json=json.dumps(dict(queues), separators=(",", ":")),
        queue_ceiling=ceiling,
    )
    out = RESULTS / "report.html"
    out.write_text(html, encoding="utf-8")
    return out
