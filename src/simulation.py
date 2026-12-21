"""Подключение SUMO через TraCI, обмен сообщениями и измерения."""

import math
import os
import random
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from statistics import mean

from agents import Agent, Observation, H, V, TICK, YELLOW

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "01_fixed.sumocfg"
ROUTES = ROOT / "data" / "traffic.rou.xml"
RESULTS = ROOT / "results"
SUMO_DIR = Path(os.environ.get("SUMO_HOME") or r"C:\Program Files\SUMO")
if (SUMO_DIR / "tools").is_dir():
    os.environ["SUMO_HOME"] = str(SUMO_DIR)
    # Prefer the pinned package in the virtual environment.
    sys.path.append(str(SUMO_DIR / "tools"))
try:
    import traci
    import traci.constants as tc
except ImportError as exc:
    raise SystemExit(
        "Не найден TraCI. Проверьте SUMO_HOME и папку SUMO/tools."
    ) from exc

SIZE = int(os.environ.get("SUMO_GRID_SIZE", "4"))
WIDTH, HEIGHT = {4: (2, 2), 6: (3, 2), 9: (3, 3)}[SIZE]
NODES = tuple(
    chr(65 + x) + str(y) for x in range(WIDTH) for y in range(HEIGHT)
)
NETWORK = ROOT / "data" / "area.net.xml"
if SIZE != 4:
    NETWORK = ROOT / "data" / f"grid{SIZE}.net.xml"
    ROUTES = ROOT / "data" / f"grid{SIZE}.rou.xml"
    RESULTS = RESULTS / f"grid{SIZE}"

MODES = ("fixed", "local", "wave")
# Четыре отдельных выезда, по одному в каждом направлении.
AMBULANCES = ((75, "east0"), (210, "north1"), (360, "west1"), (490, "south0"))
HORIZON = 600


def neighbours(node, axis):
    """Adjacent signals along the requested road axis."""
    x, y = ord(node[0]) - 65, int(node[1:])
    offsets = ((0, -1), (0, 1)) if axis == V else ((-1, 0), (1, 0))
    return [
        chr(65 + x + dx) + str(y + dy)
        for dx, dy in offsets
        if 0 <= x + dx < WIDTH and 0 <= y + dy < HEIGHT
    ]


INNER = {
    other + n + "_0"
    for n in NODES
    for d in (V, H)
    for other in neighbours(n, d)
}


def make_emergency_routes(destination):
    """Вставляем скорые в копию спроса в порядке времени выезда."""
    doc = ET.parse(ROUTES)
    root = doc.getroot()
    root.insert(
        0,
        ET.Element(
            "vType",
            id="ambulance",
            vClass="emergency",
            guiShape="emergency",
            color="255,36,68",
            length="5.8",
            speedFactor="1.0",
            speedDev="0",
        ),
    )
    demand = [item for item in root if item.tag in ("flow", "vehicle")]
    for item in demand:
        root.remove(item)
    for i, (depart, route) in enumerate(AMBULANCES, start=1):
        demand.append(
            ET.Element(
                "vehicle",
                id=f"ems{i}",
                type="ambulance",
                route=route,
                depart=str(depart),
                departSpeed="max",
            )
        )
    root.extend(
        sorted(demand, key=lambda a: float(a.get("begin") or a.get("depart")))
    )
    doc.write(destination, encoding="utf-8", xml_declaration=True)


def binary(gui):
    program = "sumo-gui" if gui else "sumo"
    local = SUMO_DIR / "bin" / (program + (".exe" if os.name == "nt" else ""))
    if local.is_file():
        return str(local)
    if found := shutil.which(program):
        return found
    raise FileNotFoundError("Не найден SUMO. Проверьте переменную SUMO_HOME.")


def options(seed, gui=False, delay=45):
    args = [
        "-c",
        str(CONFIG),
        "--seed",
        str(seed),
        "--duration-log.statistics",
        "false",
        "--no-step-log",
        "true",
        "--time-to-teleport",
        "-1",
    ]
    if SIZE != 4:
        args += ["--net-file", str(NETWORK), "--route-files", str(ROUTES)]
    if gui:
        args += ["--start", "--quit-on-end", "--delay", str(delay)]
    return args


def detectors(controlled):
    """Выбираем уникальные входные полосы по схеме сигналов."""
    tls = traci.trafficlight
    if set(tls.getIDList()) != set(NODES):
        raise ValueError(f"Ожидались перекрёстки {', '.join(NODES)}.")
    inputs = {}
    for node in NODES:
        phases = tls.getAllProgramLogics(node)[0].phases
        expected = [
            "GGgrrrGGgrrr",
            "yyyrrryyyrrr",
            "rrrGGgrrrGGg",
            "rrryyyrrryyy",
        ]
        if [p.state for p in phases] != expected or any(
            phases[i].duration != YELLOW for i in (1, 3)
        ):
            raise ValueError(f"{node}: план сигналов отличается от схемы.")
        if controlled:
            tls.setPhaseDuration(node, 3600)
            tls.subscribe(node, (tc.TL_CURRENT_PHASE,))
        lanes = tls.getControlledLanes(node)
        pair = []
        for axis in (V, H):
            ids = {
                lane
                for lane, light in zip(lanes, phases[2 * axis].state)
                if light in "Gg"
            }
            if len(ids) != 2:
                raise ValueError(f"Invalid detector layout at {node}")
            pair.append(tuple(sorted(ids)))
            for lane in ids:
                traci.lane.subscribe(
                    lane,
                    (
                        tc.LAST_STEP_VEHICLE_HALTING_NUMBER,
                        tc.LAST_STEP_VEHICLE_ID_LIST,
                    ),
                )
        inputs[node] = pair
    traci.simulation.subscribe((tc.VAR_MIN_EXPECTED_VEHICLES,))
    return inputs


def observe(pairs, snapshot, previous, emergency, dispatch):
    q, vehicles, arrivals, special = [], [], [], []
    for outer, inner in pairs:
        a, b = snapshot[outer], snapshot[inner]
        q.append(
            a[tc.LAST_STEP_VEHICLE_HALTING_NUMBER]
            + b[tc.LAST_STEP_VEHICLE_HALTING_NUMBER]
        )
        ids = set(a[tc.LAST_STEP_VEHICLE_ID_LIST]) | set(
            b[tc.LAST_STEP_VEHICLE_ID_LIST]
        )
        external = set().union(
            *(
                snapshot[lane][tc.LAST_STEP_VEHICLE_ID_LIST]
                for lane in (outer, inner)
                if lane not in INNER
            )
        )
        arrivals.append(len(external - previous.get(outer, set())))
        previous[outer] = external
        all_ids = ids.union(b[tc.LAST_STEP_VEHICLE_ID_LIST])
        vehicles.append(len(all_ids))
        special.append(
            emergency
            and (
                bool({outer, inner} & dispatch)
                or any(i.startswith("ems") for i in all_ids)
            )
        )
    return Observation(
        tuple(q), tuple(vehicles), tuple(arrivals), tuple(special)
    )


def run_episode(
    mode,
    tables=None,
    *,
    training=False,
    epsilon=0,
    seed=42,
    emergency=False,
    priority=False,
    trace=False,
    gui=False,
):
    """Один и тот же цикл измерения для всех трёх режимов."""
    if mode not in MODES or (mode == "wave" and tables is None):
        raise ValueError("Неизвестный режим или не загружены Q-таблицы")
    controlled = mode != "fixed"
    inputs = detectors(controlled)
    # В момент выезда диспетчер сообщает о скорой первому перекрёстку.
    # Дальше каждый перекрёсток отслеживает её на своих входных полосах.
    routes = (
        {
            route.get("id"): route.get("edges").split()[0] + "_0"
            for route in ET.parse(ROUTES).findall("route")
        }
        if emergency
        else {}
    )
    agents = (
        {
            n: Agent(
                n,
                tables[n] if mode == "wave" else None,
                training,
                epsilon,
                random.Random(seed * 10 + k),
            )
            for k, n in enumerate(NODES)
        }
        if controlled
        else {}
    )
    previous, series, events = {}, [], []
    marked = set()
    messages = priority_steps = 0
    for now in range(TICK, 1801, TICK):
        traci.simulationStep(now)
        snapshot = traci.lane.getAllSubscriptionResults()
        if gui and emergency:
            for vehicle in traci.vehicle.getIDList():
                if vehicle.startswith("ems") and vehicle not in marked:
                    traci.vehicle.highlight(
                        vehicle, (255, 40, 76, 115), size=14
                    )
                    marked.add(vehicle)
        dispatch = {
            routes[route]
            for depart, route in AMBULANCES
            if emergency and now - TICK < depart <= now
        }
        obs = {
            n: observe(inputs[n], snapshot, previous, emergency, dispatch)
            for n in NODES
        }
        series.append((now, *(sum(obs[n].queue) for n in NODES)))
        # Все агенты получают снимок одного момента.
        packets = []
        for n, agent in agents.items():
            if (
                traci.trafficlight.getSubscriptionResults(n)[
                    tc.TL_CURRENT_PHASE
                ]
                != 2 * agent.green
            ):
                raise RuntimeError(
                    f"{n}, t={now}: нарушена последовательность фаз"
                )
            if 0 < now - agent.since < TICK:
                # SUMO закончил жёлтую фазу за 3 с; удерживаем зелёную.
                traci.trafficlight.setPhaseDuration(n, 3600)
            packets.extend(agent.plan(now, obs[n]))
        for msg in packets:
            for dest in neighbours(msg.sender, msg.axis):
                agents[dest].receive(msg)
                messages += 1
        if gui and (now % 20 == 0 or packets):
            queues = "  ".join(f"{n}={sum(obs[n].queue)}" for n in NODES)
            route = ""
            if packets:
                emitters = sorted({m.sender for m in packets})
                route = (
                    f"    Волна от {', '.join(emitters)} "
                    f"к соседям в {packets[0].eta} с"
                )
            print(f"{now:3d} с    Стоят  {queues}{route}", flush=True)
        for n, agent in agents.items():
            yellow = agent.decide(now, obs[n], priority)
            if yellow is not None:
                traci.trafficlight.setPhase(n, yellow)
            priority_steps += int(agent.reason == "ambulance")
            if gui and agent.reason == "ambulance":
                print(
                    f"{now:3d} с    {n} пропускает скорую по "
                    + ("горизонтали" if agent.green == H else "вертикали"),
                    flush=True,
                )
            if trace:
                events.append(
                    (
                        now,
                        n,
                        *obs[n].queue,
                        *map(int, obs[n].ambulance),
                        agent.reason,
                        yellow if yellow is not None else 2 * agent.green,
                        agent.state or "",
                        agent.until,
                        agent.pulse or "",
                    )
                )
        if (
            now >= HORIZON
            and traci.simulation.getSubscriptionResults()[
                tc.VAR_MIN_EXPECTED_VEHICLES
            ]
            == 0
        ):
            break
    else:
        raise RuntimeError(
            "За 1800 с часть машин не доехала. Проверьте очереди."
        )
    for agent in agents.values():
        agent.learn(None)
    return series, events, messages, priority_steps


def summarize(folder, series):
    stats = ET.parse(folder / "stats.xml").getroot()
    trips = ET.parse(folder / "trips.xml").getroot().findall("tripinfo")
    cars = [t for t in trips if t.get("vType") != "ambulance"]
    ems = [t for t in trips if t.get("vType") == "ambulance"]
    expected = sum(
        int(f.get("number")) for f in ET.parse(ROUTES).findall("flow")
    )
    if len(cars) != expected or int(stats.find("vehicles").get("running")):
        raise RuntimeError(f"Доехали только {len(cars)} из {expected} машин")
    stopped = set()
    if (folder / "positions.xml").exists():
        for _, step in ET.iterparse(folder / "positions.xml"):
            if step.tag != "timestep":
                continue
            for v in step:
                if v.get("lane") in INNER and float(v.get("speed")) < 0.1:
                    stopped.add(v.get("id"))
            step.clear()
    queues = [sum(row[1:]) for row in series if row[0] <= HORIZON]
    waits = sorted(float(t.get("waitingTime")) for t in cars)
    row = dict(
        arrived=len(cars),
        by600=sum(float(t.get("arrival")) <= HORIZON for t in cars),
        wait=mean(waits),
        p95=waits[math.ceil(0.95 * len(waits)) - 1],
        duration=mean(float(t.get("duration")) for t in cars),
        queue=mean(queues),
        max_queue=max(queues),
        no_stop=(
            100 * sum(t.get("id") not in stopped for t in cars) / len(cars)
            if (folder / "positions.xml").exists()
            else None
        ),
        collisions=int(stats.find("safety").get("collisions")),
        teleports=int(stats.find("teleports").get("total")),
    )
    for t in ems:
        row[t.get("id")] = float(t.get("duration")) + float(
            t.get("departDelay")
        )
    row["ambulance"] = mean(row[t.get("id")] for t in ems) if ems else None
    return row


def evaluate(
    mode,
    tables,
    seed=42,
    gui=False,
    delay=45,
    emergency=False,
    priority=False,
    trace=False,
    measure_stops=True,
):
    if priority and (not emergency or mode == "fixed"):
        raise ValueError(
            "Приоритет доступен для local и wave в сценарии со скорыми"
        )
    with tempfile.TemporaryDirectory(prefix="sumo-agents-") as tmp:
        folder = Path(tmp)
        args = options(seed, gui, delay) + [
            "--tripinfo-output",
            str(folder / "trips.xml"),
            "--statistic-output",
            str(folder / "stats.xml"),
        ]
        if emergency:
            make_emergency_routes(folder / "extra.rou.xml")
            if "--route-files" in args:
                args[args.index("--route-files") + 1] = str(
                    folder / "extra.rou.xml"
                )
            else:
                args += ["--route-files", str(folder / "extra.rou.xml")]
        if measure_stops:
            args += [
                "--fcd-output",
                str(folder / "positions.xml"),
                "--fcd-output.attributes",
                "id,speed,lane",
                "--precision",
                "4",
            ]
        traci.start([binary(gui)] + args)
        try:
            series, log, messages, overrides = run_episode(
                mode,
                tables,
                seed=seed,
                emergency=emergency,
                priority=priority,
                trace=trace,
                gui=gui,
            )
        finally:
            traci.close()
        row = summarize(folder, series)
        if emergency and not all(
            f"ems{i+1}" in row for i in range(len(AMBULANCES))
        ):
            raise RuntimeError("Не все скорые завершили маршрут")
        row.update(
            seed=seed,
            mode=mode,
            emergency=emergency,
            priority=priority,
            messages=messages,
            priority_steps=overrides,
        )
        return row, series, log
