"""Автономный отчёт и векторные графики. Только стандартная библиотека Python."""
import csv
import json
import math
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
from statistics import mean

from agents import SPLITS, STATES, YELLOW
from experiment import fingerprint
from simulation import RESULTS, MODES, AMBULANCES
from training import MODEL

LABEL = dict(fixed="Фиксированные циклы", local="Локальные правила", wave="Зелёная волна")
COLORS = dict(fixed="#596c87", local="#b85821", wave="#007969", learning="#007969")


def read(name):
    with (RESULTS / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def fmt(value, digits=2):
    result = Decimal(str(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP)
    return f"{result:.{digits}f}".replace(".", ",")


def plot(curves, ymax, step, learning=False):
    """По оси X всегда физическое время или номер эпизода."""
    w, h = 948, 240
    left, right, top, bottom = 40, 918, 18, 201
    xmax = len(next(iter(curves.values()))) if learning else 600
    x = lambda v: left + (right-left)*v/xmax
    y = lambda v: bottom - (bottom-top)*v/ymax
    title = "Очередь по эпизодам обучения" if learning else "Очередь по сети в течение 600 секунд"
    parts = [f'<svg class="line" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" '
             f'role="img" aria-label="{title}" font-family="Segoe UI,Arial,sans-serif" font-size="13">']
    if not learning:
        parts.append(f'<rect x="{x(300)}" y="{top}" width="{right-x(300)}" height="{bottom-top}" fill="#f1f6fc"/>')
    for level in range(0, ymax+1, step):
        parts.append(f'<path d="M{left} {y(level)}H{right}" stroke="#dbe4e9"/>'
                     f'<text x="{left-10}" y="{y(level)+4}" fill="#4a6074" text-anchor="end">{level}</text>')
    ticks = sorted({1, *[round(xmax*i/5) for i in range(1,6)]} - {0}) if learning else range(0, 601, 60)
    for v in ticks:
        parts.append(f'<text x="{x(v)}" y="225" text-anchor="middle" fill="#4a6074">{v}</text>')
    if not learning:
        parts.append(f'<path d="M{x(300)} {top}V{bottom}" stroke="#75859c" stroke-dasharray="4 4"/>')
    for mode, line in curves.items():
        points = " ".join(f"{x(t):.2f},{y(v):.2f}" for t,v in line)
        parts.append(f'<polyline data-mode="{mode}" points="{points}" stroke="{COLORS[mode]}" '
                     'stroke-width="2.4" fill="none" stroke-linejoin="round" stroke-linecap="round"/>')
        if learning and len(line) == 1:
            parts.append(f'<circle cx="{x(1)}" cy="{y(line[0][1])}" r="3" fill="{COLORS[mode]}"/>')
    return "".join(parts) + "</svg>"


def overview(base, count):
    """Отдельный SVG можно вставить в презентацию или распечатать."""
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 454" width="960" height="454" '
             'role="img" aria-label="Сравнение трёх режимов работы светофоров" '
             'font-family="Segoe UI,Arial,sans-serif" fill="#172f45">',
             '<rect width="960" height="454" rx="18" fill="#ffffff"/>',
             '<text x="32" y="43" font-size="23" font-weight="650">Три режима управления светофорами</text>',
             f'<text x="32" y="70" font-size="15" fill="#4a6074">SUMO · 4 перекрёстка · {int(base["fixed"]["arrived"])} машин · '
             f'средние по {count} прогонам каждого режима</text>']
    for j,(key,label,suffix,maximum) in enumerate([
            ("wait","Ожидание на машину"," с",None), ("duration","Время поездки"," с",None),
            ("no_stop","Второй светофор без остановки"," %",100)]):
        top = 111 + j*116
        scale = maximum or max(base[m][key] for m in MODES)
        parts.append(f'<text x="32" y="{top}" font-size="16" font-weight="650">{label}</text>')
        for i,m in enumerate(MODES):
            number = base[m][key]
            row = top+24+24*i
            width = 582*number/max(scale, 0.0001)
            parts.append(f'<text x="32" y="{row}" font-size="15">{LABEL[m]}</text>'
                         f'<rect x="258" y="{row-11}" width="582" height="12" rx="3" fill="#edf1f4"/>'
                         f'<rect x="258" y="{row-11}" width="{width:.1f}" height="12" rx="3" fill="{COLORS[m]}"/>'
                         f'<text x="922" y="{row}" text-anchor="end" font-size="16" font-weight="600">'
                         f'{fmt(number,1 if maximum else 2)}{suffix}</text>')
    return "".join(parts) + "</svg>"


def table(headers, rows, css=""):
    head = "".join(f"<th>{h}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{text}</td>" for text in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table class="{css}"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def build_report():
    meta = json.loads((RESULTS / "experiment.json").read_text(encoding="utf-8"))
    if fingerprint() != meta["files"]:
        raise ValueError("После сравнения изменились настройки или модель. Выполни run.cmd compare.")
    seeds = meta["seeds"]
    model = json.loads(MODEL.read_text(encoding="utf-8"))
    summary = {(r["scenario"],r["mode"],int(r["priority"])):
               {k:float(v) for k,v in r.items() if v and k not in ("scenario","mode")}
               for r in read("summary.csv")}
    base = {m:summary["normal",m,0] for m in MODES}
    fixed, local, wave = [base[m] for m in MODES]
    before = summary["untrained","wave",0]
    no, yes = summary["emergency","wave",0], summary["emergency","wave",1]
    normal_rows = [r for r in read("runs.csv") if r["scenario"] == "normal"]
    metrics = []
    for m in MODES:
        p = base[m]
        waits = [float(r["wait"]) for r in normal_rows if r["mode"] == m]
        metrics.append([LABEL[m],fmt(p["wait"]), f"{fmt(min(waits))}–{fmt(max(waits))}",
                        fmt(p["p95"],1), fmt(p["queue"]),fmt(p["by600"],1)])
    chart = overview(base,len(seeds))
    (RESULTS / "comparison.svg").write_text(chart, encoding="utf-8")
    queues = defaultdict(lambda: defaultdict(list))
    for row in read("queues.csv"):
        t = int(row["time"])
        if t <= 600:
            queues[int(row["seed"])][row["mode"]].append((t,int(row["total"])))
    queue_mean = {m:[(g[0][0], mean(v for t,v in g)) for g in zip(*(queues[s][m] for s in seeds))]
                  for m in MODES}
    ceiling = max(10, math.ceil(max(v for run in queues.values() for series in run.values()
                                    for t,v in series)/10)*10)
    qchart = plot(queue_mean, ceiling, 10)
    (RESULTS / "queues.svg").write_text(qchart, encoding="utf-8")
    learn = [(int(r["episode"]),float(r["mean_queue"])) for r in read("learning.csv")]
    learning = plot({"learning":learn}, max(2,math.ceil(max(v for t,v in learn)/2)*2), 2, True)
    (RESULTS / "learning.svg").write_text(learning, encoding="utf-8")
    emergency_rows, bars = [], []
    for m in MODES:
        for flag in ([0] if m=="fixed" else [0,1]):
            data = summary["emergency",m,flag]
            label = LABEL[m]+(" · приоритет" if flag else "")
            emergency_rows.append([label, *[fmt(data[f"ems{i+1}"],1) for i in range(len(AMBULANCES))],
                                   fmt(data["ambulance"]),fmt(data["wait"])])
            bars.append(f'<div class="bar"><span>{label}</span><div><i style="background:{COLORS[m]};'
                        f'width:{100*data["ambulance"]/max(summary["emergency",x,0]["ambulance"] for x in MODES):.2f}%;'
                        f'opacity:{1 if flag or m=="fixed" else 0.55}"></i></div><b>{fmt(data["ambulance"])} с</b></div>')
    policy = []
    for node,states in model["agents"].items():
        def action(state):
            split = SPLITS[max((1,0,2),key=lambda a:states[state][a])]
            return f"{split-YELLOW} / {40-split-YELLOW}"
        policy.append([node,*(action(s) for s in STATES)])
    improvement = 100*(1-wave["wait"]/fixed["wait"]) if fixed["wait"] else 0
    extra = yes["wait"]-no["wait"]
    safety = sum(int(r["collisions"])+int(r["teleports"]) for r in read("runs.csv"))
    legend = "".join(f'<span><i style="background:{COLORS[m]}"></i>{LABEL[m]}</span>' for m in MODES)
    opts = "".join(f'<option value="{s}">Прогон {s}</option>' for s in seeds)
    count = int(wave["arrived"])
    html = f"""<!doctype html>
<html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Светофоры SUMO · Сравнение режимов</title><style>{STYLE}</style>
<header><div class="wrap"><div class="tag">SUMO &nbsp; / &nbsp; Район 2 × 2 &nbsp; / &nbsp; {meta['runs']} прогонов</div>
<h1>Как меняется ожидание на светофорах</h1>
<p>Среднее время ожидания за поездку сократилось с <b>{fmt(fixed['wait'])} до {fmt(wave['wait'])} с</b>
при переходе от фиксированных циклов к координации с обученными агентами.</p>
<div class="score"><strong>−{fmt(improvement,1)}%</strong> <span>времени ожидания<br>в этой модели</span></div></div></header>
<main class="wrap">
<section><div class="figure">{chart}</div>
<p>С локальными правилами машины меньше ждут за всю поездку, но чаще останавливаются у второго светофора.
Соседи согласуют начало зелёного с учётом времени в пути. Расстояние между узлами составляет 240 м, сдвиг фаз составляет 20 с.</p>
{table(["Режим","Ожидание, с","Разброс средних, с","P95, с","В очереди, машин","Доехали к 600 с"],metrics)}
<small>Ожидание суммируется за всю поездку. Разброс показывает минимум и максимум средних по прогонам.
P95 — среднее по прогонам значение, в которое укладывается ожидание 95% машин. Все {count} машин доехали в каждом прогоне.</small></section>
<section><div class="heading"><h2>Очереди на четырёх перекрёстках</h2>
<select id="sample" aria-label="Выбрать прогон"><option value="all">Среднее по прогонам</option>{opts}</select></div>
<p>До 300-й секунды основной поток идёт по горизонтали. На голубом участке преобладает вертикальное движение.</p>
<div class="legend">{legend}</div><div class="axis">Стоящие машины, шт.</div>
<div class="scroll" id="queue">{qchart}</div><div class="axis right">Время модели, с</div>
<small>Раз в 5 секунд суммируем стоящие машины на 16 входящих полосах. Окно измерений одинаково для всех режимов.</small>
</section>
<section><div class="tag">Обучение с подкреплением</div><h2>Что даёт обучение при том же сдвиге фаз</h2>
<p>До обучения оба направления получали по 17 с зелёного. При одинаковом обмене сообщениями
ожидание изменилось с <b>{fmt(before['wait'])} до {fmt(wave['wait'])} с</b> на машину.
Каждый агент обучался на очередях своего перекрёстка.</p>
<div class="axis">Средняя очередь по сети, машин</div><div class="scroll">{learning}</div>
<div class="axis right">Эпизод обучения</div>
<small>Кривая включает случайные пробные действия. В контрольных запусках агенты всегда выбирают действие с максимальной оценкой.</small>
<h3>Выбранное время зелёного в секундах</h3>
{table(["Агент","Больше машин по вертикали","Потоки близки","Больше по горизонтали"],policy)}
<small>В каждой паре первым указано горизонтальное направление, вторым — вертикальное. Два жёлтых сигнала занимают ещё 6 с за цикл.</small>
</section>
<section><div class="tag">Отдельный эксперимент · {count} машин и 4 скорые</div>
<h2>Сколько времени выигрывает скорая</h2>
<p>Когда приоритет включён, скорая в режиме координации экономит в среднем <b>{fmt(no['ambulance']-yes['ambulance'])} с</b>.
Изменение среднего ожидания для остальных водителей составляет <b>{'+' if extra>=0 else ''}{fmt(extra)} с</b> на поездку.</p>
<div class="bars">{''.join(bars)}</div>
<details><summary>Четыре маршрута и ожидание остальных водителей</summary>
{table(["Режим","Восток","Север","Запад","Юг","Скорая","Легковые"],emergency_rows)}
<small>Все значения в секундах. Для скорой считаем время от вызова до финиша с учётом задержки выезда, для легковых — время ожидания.
Последние два столбца показывают средние значения. Отдельная скорая может не получить выигрыша.</small></details>
</section>
<section><h2>Как проверяли</h2><p>Одна сеть, восемь прямых маршрутов, одинаковое расписание выездов.
Каждая машина пересекает два перекрёстка. Доля поездок без второй остановки вычислена по скорости на участке между перекрёстками
с шагом 0,5 с. Остановкой считается скорость ниже 0,1 м/с.</p>
<p>Обучение заняло {model['episodes']} эпизодов с seed от {model['first_seed']} до {model['first_seed']+model['episodes']-1}.
Для каждого из девяти вариантов выполнено {len(seeds)} тестов с seed от {min(seeds)} до {max(seeds)}.
Суммарно зарегистрировано столкновений и принудительных переносов машин — {safety}.</p>
<p>Это учебная модель с двумя пиками спроса. На других маршрутах, при поворотах и пешеходных переходах результаты могут измениться.</p>
<nav><a href="comparison.svg">График для презентации</a><a href="summary.csv">Итоги CSV</a>
<a href="runs.csv">Все прогоны</a><a href="decisions.csv">Решения агентов</a></nav></section>
</main><script>
const samples={json.dumps(dict(queues),separators=(',',':'))};
const lines=Array.from(document.querySelectorAll('#queue polyline'));
const averages=lines.map(line=>line.getAttribute('points'));
document.getElementById('sample').addEventListener('change',function(){{
  const sample=samples[this.value];
  lines.forEach((line,i)=>{{
    const pts=sample ? sample[line.dataset.mode].map(([t,q])=>[40+878*t/600,201-183*q/{ceiling}].join(',')).join(' ') : averages[i];
    line.setAttribute('points',pts);
  }});
}});
</script></html>"""
    out = RESULTS / "report.html"
    out.write_text(html, encoding="utf-8")
    return out


STYLE = """
*{box-sizing:border-box}body{margin:0;color:#172f45;background:#eff3f5;font:16px/1.53 'Segoe UI',Arial,sans-serif;font-variant-numeric:tabular-nums}
.wrap{width:min(1050px,94%);margin:auto}header{background:#102d40;color:white}header .wrap{padding:42px 44px 38px;position:relative}
h1,h2,h3,p{margin:0 0 14px}h1{font-size:clamp(25px,3.3vw,38px);line-height:1.16;letter-spacing:-.9px;max-width:670px}
h2{font-size:24px;line-height:1.2;letter-spacing:-.45px}h3{font-size:18px;margin:26px 0 0}
.tag{font-size:12px;font-weight:700;letter-spacing:1.35px;text-transform:uppercase;color:#007969;margin-bottom:12px}
header .tag,header b,.score strong{color:#8ce5cd}header p{max-width:690px;color:#d9e8ef;margin:0}
.score{position:absolute;right:5%;top:30%;line-height:1.25}.score strong{display:block;font-size:43px;letter-spacing:-1px}.score span{font-size:15px}
main{padding:22px 0}section{padding:30px 42px;margin-bottom:18px;background:white;border-radius:16px;box-shadow:0 2px 6px #19344a09;break-inside:avoid}
.figure{margin:-16px -25px 6px;overflow:auto}svg{display:block;width:100%;height:auto}.figure svg,.line{min-width:655px}
.scroll{overflow-x:auto}table{border-collapse:collapse;font-size:14px;width:100%;text-align:right;margin:14px 0}
td,th{padding:11px 9px;border-bottom:1px solid #e1e9ed;white-space:nowrap}th{font-size:13px;font-weight:600;background:#eff4f6}
td:first-child,th:first-child{text-align:left;font-weight:600}small,.axis{display:block;font-size:14px;color:#506376}
.heading,.legend,nav{display:flex;flex-wrap:wrap;gap:10px 24px;align-items:center}.heading{justify-content:space-between;margin-bottom:14px}.heading h2{margin:0}
select{background:white;color:#19344a;padding:8px 10px;border:1px solid #b2c3cf;border-radius:7px;font:inherit;font-size:14px}
.legend{font-size:14px;margin:20px 0}.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px}
.axis{font-size:13px}.right{text-align:right;margin-bottom:10px}.bars{margin:24px 0}.bar{display:grid;grid-template-columns:235px auto 70px;gap:14px;align-items:center;font-size:15px;margin:13px 0}
.bar div{background:#edf1f4;border-radius:3px}.bar i{display:block;height:14px;border-radius:3px}.bar b{text-align:right}
summary,a{cursor:pointer;color:#006e63;font-weight:600}nav{margin-top:22px;font-size:14px}
@media(max-width:980px){header .wrap{padding:28px}.score{position:static;display:flex;align-items:center;gap:16px;margin-top:12px}section{padding:24px}.figure{margin:-12px -10px 10px}}
@media(max-width:680px){header .wrap,section{padding:20px 16px}.bar{grid-template-columns:auto 68px;gap:3px}.bar span{grid-column:span 2}.figure svg{min-width:620px}h2{font-size:21px}}
@media print{body{background:white}header,section{print-color-adjust:exact}section{padding:14px 12px}.wrap{width:100%}nav,select{display:none}.figure{margin:0}.figure svg,.line{min-width:0}.score{position:static}td,th{font-size:11px;padding:6px 3px}}
"""
