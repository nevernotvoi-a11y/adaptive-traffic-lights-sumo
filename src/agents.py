"""Автономные решения одного перекрёстка по местным наблюдениям."""

from collections import deque
from dataclasses import dataclass
from random import Random

V, H = 0, 1
TICK = 5
YELLOW = 3
MIN_GREEN = 10
MAX_GREEN = 37
WAVE_DELAY = 20  # 240 м, примерно 17 с в пути + разгон, округление до шага
CYCLE = 2 * WAVE_DELAY
SPLITS = (15, 20, 25)  # время горизонтальной части вместе с жёлтым
STATES = ("vertical", "balanced", "horizontal")


@dataclass(frozen=True)
class Observation:
    """Local counts ordered by vertical and horizontal axes."""

    # Элемент 0 по вертикали, элемент 1 по горизонтали.
    queue: tuple
    vehicles: tuple
    arrivals: tuple
    ambulance: tuple


@dataclass(frozen=True)
class Message:
    """Forecast delivered to a direct neighbour on one axis."""

    sender: str
    axis: int
    eta: int
    demand: int


class QTable:
    """Одна таблица на агента. За один переход отвечают два соседних цикла."""

    def __init__(self, values=None):
        self.q = (
            values
            if values is not None
            else {s: [0.0] * len(SPLITS) for s in STATES}
        )
        self.counts = {s: [0] * len(SPLITS) for s in STATES}

    def choose(self, state, rng, epsilon):
        """Choose a phase split using epsilon-greedy exploration."""
        if epsilon and rng.random() < epsilon:
            return rng.randrange(len(SPLITS))
        # При равенстве оценок начинаем с симметричного плана 17 + 17.
        return max((1, 0, 2), key=lambda a: self.q[state][a])

    def update(self, state, action, reward, next_state):
        """Update the value of the action taken in the preceding cycle."""
        self.counts[state][action] += 1
        n = self.counts[state][action]
        alpha = max(0.06, 0.6 / n**0.42)
        future = 0 if next_state is None else max(self.q[next_state])
        old = self.q[state][action]
        self.q[state][action] += alpha * (reward + 0.55 * future - old)


class Agent:
    """Local signal controller with a private inbox and an optional Q-table."""

    def __init__(self, name, table=None, training=False, epsilon=0, rng=None):
        self.name = name
        self.table = table  # None означает локальный режим
        self.training, self.epsilon = training, epsilon
        self.rng = rng or Random(0)
        self.green, self.since = V, 0
        self.arrivals = deque(maxlen=20 // TICK)
        # Два узла начинают волну. Остальные получают первый сигнал от соседей.
        self.pulse = (
            10 if (ord(name[0]) - 65 + int(name[1:])) % 2 == 0 else None
        )
        self.until = 0
        self.inbox = {}
        self.state, self.action = None, None
        self.cost, self.steps = 0, 0
        self.reason = ""

    def receive(self, message):
        """Store the latest forecast from one direct neighbour."""
        self.inbox[(message.axis, message.sender)] = message
        self.pulse = message.eta

    def recent(self, axis):
        """Count arrivals at the network boundary over the last 20 seconds."""
        return sum(a[axis] for a in self.arrivals)

    def classify(self, now, obs):
        """Estimate which axis has the larger demand."""
        demand = []
        for axis in (V, H):
            incoming = sum(
                m.demand
                for m in self.inbox.values()
                if m.axis == axis and m.eta == now
            )
            demand.append(
                self.recent(axis) + incoming + 0.25 * obs.queue[axis]
            )
        if demand[H] > 1.4 * demand[V]:
            return "horizontal"
        if demand[V] > 1.4 * demand[H]:
            return "vertical"
        return "balanced"

    def learn(self, next_state):
        """Credit the preceding decision with its mean local queue cost."""
        if self.training and self.state is not None and self.steps:
            # Чем длиннее очереди за цикл, тем меньше награда.
            self.table.update(
                self.state, self.action, -self.cost / self.steps, next_state
            )
        self.cost, self.steps = 0, 0

    def plan(self, now, obs):
        """Принимает местные наблюдения, возвращает сообщения соседям."""
        self.arrivals.append(obs.arrivals)
        if self.table is None:
            return []
        if self.state is not None:
            self.cost += sum(obs.queue)
            self.steps += 1
        if self.pulse != now:
            return []
        new_state = self.classify(now, obs)
        self.learn(new_state)
        self.state = new_state
        self.action = self.table.choose(self.state, self.rng, self.epsilon)
        self.until = now + SPLITS[self.action]
        self.pulse = (
            now + CYCLE
        )  # запасной план, если следующее сообщение потеряется
        return [
            Message(
                self.name,
                axis,
                now + WAVE_DELAY,
                self.recent(axis) + obs.queue[axis],
            )
            for axis in (V, H)
        ]

    def decide(self, now, obs, priority):
        """Возвращает только номер промежуточной жёлтой фазы или None."""
        g, r = self.green, 1 - self.green
        elapsed = now - self.since
        self.reason = "hold"
        if elapsed < MIN_GREEN:
            self.reason = "minimum"
            return None
        if elapsed >= MAX_GREEN and obs.vehicles[r]:
            target, self.reason = r, "limit"
        elif priority and any(obs.ambulance):
            target = g if obs.ambulance[g] else r
            self.reason = "ambulance"
        elif self.table is None:
            target = r if obs.queue[r] > obs.queue[g] else g
            self.reason = "local"
        else:
            target = H if now < self.until else V
            self.reason = "wave"
        if target == g:
            return None
        self.green = target
        self.since = now + YELLOW
        return 2 * g + 1
