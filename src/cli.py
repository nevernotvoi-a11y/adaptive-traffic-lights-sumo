"""Запуск демонстрации, обучения и сравнения. Работает из любой папки."""

import argparse
import os
import sys
import webbrowser

from experiment import compare
from simulation import RESULTS, MODES, SIZE, evaluate, traci
from training import load_model, train

NAMES = {
    "fixed": "Фиксированные циклы",
    "local": "Локальные правила",
    "wave": "Зелёная волна с Q-learning",
}


def menu():
    print(
        f"""
  SUMO   /   Перекрёстков: {SIZE}
  ────────────────────────────────────────────
  1    Фиксированные светофоры
  2    Локальное управление очередями
  3    Зелёная волна с обученными агентами
  4    Зелёная волна со скорыми без приоритета
  5    Зелёная волна с приоритетом скорых

  6    Открыть отчёт с графиками
  7    Заново обучить агентов и сравнить режимы
  0    Выход
"""
    )
    choices = {
        "0": [],
        "1": ["fixed", "--gui"],
        "2": ["local", "--gui"],
        "3": ["wave", "--gui"],
        "4": ["wave", "--gui", "--emergency"],
        "5": ["wave", "--gui", "--emergency", "--priority"],
        "6": ["open"],
        "7": ["all"],
    }
    while True:
        key = input("  Выбери номер и нажми Enter > ").strip().lstrip("\ufeff")
        if key in choices:
            return choices[key]


def run(argv):
    parser = argparse.ArgumentParser(
        description=f"Светофоры SUMO: {SIZE} агентов"
    )
    parser.add_argument(
        "command",
        choices=(*MODES, "train", "compare", "all", "report", "open"),
    )
    parser.add_argument(
        "--gui", action="store_true", help="показать симуляцию в SUMO-GUI"
    )
    parser.add_argument(
        "--delay", type=int, default=45, help="задержка кадра, мс"
    )
    parser.add_argument(
        "--seed", type=int, default=42, help="seed одиночного запуска"
    )
    parser.add_argument(
        "--emergency",
        action="store_true",
        help="добавить четыре скорые помощи",
    )
    parser.add_argument(
        "--priority",
        action="store_true",
        help="включить приоритет скорых в local/wave",
    )
    parser.add_argument(
        "--episodes", type=int, default=80, help="число эпизодов обучения"
    )
    args = parser.parse_args(argv)
    if args.delay < 0:
        parser.error("Задержка не может быть отрицательной")
    if args.command in MODES:
        mode = args.command
        tables = load_model() if mode == "wave" else None
        print(NAMES[mode], f"· seed {args.seed}", flush=True)
        if args.priority and mode == "fixed":
            parser.error(
                "Для фиксированного режима доступен только --emergency"
            )
        if args.emergency or args.priority:
            print(
                "Красные машины — скорые. Приоритет",
                "включён" if args.priority else "выключен",
            )
        try:
            result, _, _ = evaluate(
                mode,
                tables,
                args.seed,
                args.gui,
                args.delay,
                args.emergency or args.priority,
                args.priority,
            )
        except traci.exceptions.FatalTraCIError as exc:
            if not args.gui:
                raise
            print("Демонстрация прервана, этот прогон не учтён.", exc)
            return
        print(
            f"Доехало легковых машин  {result['arrived']}"
            f"\nОжидание на машину      {result['wait']:.2f} с"
            f"\nВремя поездки           {result['duration']:.2f} с"
            f"\nСредняя очередь по сети {result['queue']:.2f} машин"
            f"\nБез остановки между узлами {result['no_stop']:.1f} %"
            f"\nСообщений между узлами  {result['messages']}"
        )
        if result["emergency"]:
            print(
                f"Среднее время скорой    {result['ambulance']:.2f} с"
                f"\nРешений по приоритету   {result['priority_steps']}"
            )
        return
    if args.command in ("all", "train"):
        train(args.episodes)
        if args.command == "train":
            print("Для обновления графиков выполни run.cmd compare.")
            return
    if args.command in ("all", "compare"):
        compare()
    if args.command in ("compare", "all", "report"):
        from report import build_report

        print("Отчёт", build_report())
    if args.command == "open":
        path = RESULTS / "report.html"
        if not path.exists():
            raise FileNotFoundError("Нет отчёта. Запусти run.cmd compare.")
        if os.name == "nt":
            os.startfile(path)
        else:
            webbrowser.open(path.as_uri())


if __name__ == "__main__":
    try:
        if len(sys.argv) > 1:
            run(sys.argv[1:])
        else:
            while selection := menu():
                run(selection)
    except (KeyboardInterrupt, EOFError):
        print("\nОстановлено.")
    except traci.exceptions.FatalTraCIError as exc:
        print(
            "SUMO остановлен или закрыт до конца прогона.",
            exc,
            file=sys.stderr,
        )
        sys.exit(1)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Ошибка запуска. {exc}", file=sys.stderr)
        sys.exit(1)
