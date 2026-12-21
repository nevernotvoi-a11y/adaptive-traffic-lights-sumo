"""Проверки правил и контроль реальных фаз SUMO без открытия окна."""

import json
import unittest
from itertools import groupby
from unittest.mock import patch

from agents import Agent, Observation, QTable, H, V, YELLOW, MIN_GREEN
from simulation import NODES, RESULTS, evaluate, traci, tc
from training import load_model


def observation(v=0, h=0, ambulance=(False, False)):
    return Observation((v, h), (v, h), (v, h), ambulance)


class Rules(unittest.TestCase):
    def test_local_changes_only_after_minimum(self):
        light = Agent("A0")
        self.assertIsNone(light.decide(5, observation(1, 8), False))
        self.assertEqual(light.decide(10, observation(1, 8), False), 1)
        self.assertEqual(light.since, 13)
        self.assertIsNone(light.decide(20, observation(10, 0), False))
        self.assertEqual(light.decide(25, observation(10, 0), False), 3)

    def test_waiting_side_has_a_limit(self):
        light = Agent("A0")
        self.assertEqual(light.decide(40, observation(12, 1), False), 1)
        self.assertEqual(light.reason, "limit")

    def test_priority_and_return(self):
        light = Agent("A0")
        busy = observation(10, 1, (False, True))
        self.assertIsNone(light.decide(10, busy, False))
        self.assertEqual(light.decide(10, busy, True), 1)
        self.assertIsNone(light.decide(25, busy, True))
        self.assertEqual(light.decide(30, observation(8, 0), True), 3)

    def test_message_changes_neighbour_plan(self):
        first, next_light = Agent("A0", QTable()), Agent("B0", QTable())
        messages = first.plan(10, observation(0, 5))
        self.assertIsNone(next_light.pulse)
        next_light.receive(messages[H])
        self.assertEqual(next_light.pulse, 30)
        next_light.plan(30, observation(1, 0))
        self.assertEqual(next_light.state, "horizontal")
        self.assertEqual(next_light.decide(30, observation(1, 0), False), 1)

    def test_terminal_update_does_not_bootstrap(self):
        model = QTable()
        model.update("balanced", 0, -4, None)
        self.assertAlmostEqual(model.q["balanced"][0], -2.4)
        model.q["vertical"] = [-3, -4, -5]
        model.update("balanced", 1, -2, "vertical")
        self.assertAlmostEqual(model.q["balanced"][1], 0.6 * (-2 - 0.55 * 3))

    def test_saved_policy_covers_all_actions(self):
        model = json.loads(
            (RESULTS / "policy.json").read_text(encoding="utf-8")
        )
        for n in NODES:
            for counts in model["visits"][n].values():
                self.assertGreater(min(counts), 0)


class Integration(unittest.TestCase):
    def test_fixed(self):
        row, _, _ = evaluate("fixed", None, measure_stops=False)
        self.assertEqual(row["arrived"], 600)
        self.assertEqual(row["messages"], 0)
        self.assertEqual(row["priority_steps"], 0)

    def test_signals_every_half_second(self):
        original_step = traci.simulationStep
        tables = load_model()
        for mode in ("local", "wave"):
            phases = {n: [] for n in NODES}
            current = 0

            def sample(target):
                nonlocal current
                while current < target:
                    original_step()
                    current += 0.5
                    for n in NODES:
                        phases[n].append(
                            traci.trafficlight.getSubscriptionResults(n)[
                                tc.TL_CURRENT_PHASE
                            ]
                        )

            with patch.object(traci, "simulationStep", sample):
                row, _, _ = evaluate(
                    mode,
                    tables,
                    emergency=True,
                    priority=True,
                    measure_stops=False,
                )
            self.assertEqual(row["collisions"] + row["teleports"], 0)
            self.assertEqual(row["arrived"], 600)
            self.assertGreater(row["priority_steps"], 0)
            self.assertEqual(row["messages"] > 0, mode == "wave")
            for node, history in phases.items():
                spans = [
                    (phase, len(list(ticks)) * 0.5)
                    for phase, ticks in groupby(history)
                ]
                self.assertGreater(len(spans), 4)
                for (phase, duration), (next_phase, _) in zip(
                    spans, spans[1:]
                ):
                    self.assertEqual(next_phase, (phase + 1) % 4, node)
                    if phase in (1, 3):
                        self.assertEqual(duration, YELLOW, node)
                    else:
                        self.assertGreaterEqual(duration, MIN_GREEN, node)


if __name__ == "__main__":
    unittest.main(verbosity=2)
