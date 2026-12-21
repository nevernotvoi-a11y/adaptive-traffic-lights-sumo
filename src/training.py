"""Независимый табличный Q-learning на реальных эпизодах SUMO."""

import csv
import json
from statistics import mean

from agents import QTable, SPLITS, STATES
from simulation import RESULTS, NODES, binary, options, run_episode, traci

MODEL = RESULTS / "policy.json"


def load_model(path=MODEL):
    if not path.exists():
        raise FileNotFoundError(
            "Нет policy.json. Сначала выполните run.cmd train."
        )
    data = json.loads(path.read_text(encoding="utf-8"))
    if data["splits"] != list(SPLITS) or set(data["agents"]) != set(NODES):
        raise ValueError(
            "Параметры модели не совпадают со схемой. Повторите обучение."
        )
    return {n: QTable(data["agents"][n]) for n in NODES}


def train(episodes=80, folder=RESULTS):
    if episodes < 1:
        raise ValueError("Нужно хотя бы одно обучение")
    folder.mkdir(exist_ok=True, parents=True)
    tables = {n: QTable() for n in NODES}
    history = []
    for i in range(episodes):
        seed = 1000 + i
        epsilon = 0.04 + 0.86 * (1 - i / max(episodes - 1, 1)) ** 1.6
        args = options(seed)
        if i == 0:
            traci.start([binary(False)] + args)
        else:
            traci.load(args)
        try:
            series, _, _, _ = run_episode(
                "wave", tables, training=True, epsilon=epsilon, seed=seed
            )
            q = mean(sum(row[1:]) for row in series if row[0] <= 600)
            history.append((i + 1, seed, round(epsilon, 5), round(q, 4)))
            if (i + 1) % 10 == 0 or i in (0, episodes - 1):
                print(
                    f"Эпизод {i+1}/{episodes}   "
                    f"Средняя очередь по сети {q:.2f}",
                    flush=True,
                )
        except BaseException:
            traci.close()
            raise
    traci.close()
    model = dict(
        episodes=episodes,
        first_seed=1000,
        splits=SPLITS,
        agents={n: t.q for n, t in tables.items()},
        visits={n: t.counts for n, t in tables.items()},
    )
    (folder / MODEL.name).write_text(
        json.dumps(model, indent=2), encoding="utf-8"
    )
    with (folder / "learning.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as file:
        writer = csv.writer(file)
        writer.writerow(["episode", "seed", "epsilon", "mean_queue"])
        writer.writerows(history)
    print("Выбранные интервалы по горизонтали для трёх состояний", STATES)
    for name, table in tables.items():
        print(name, [SPLITS[table.choose(s, None, 0)] for s in STATES])
    return tables
