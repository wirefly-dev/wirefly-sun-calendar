"""Writes examples/tests: the test flows of the pack, run in a real Wirefly (tests/test_flows.py).

Each check is a small flow: an inject, a Function setting the message's time or date, the node under test, a
Function per output naming it (msg.port: 1 or 2), a Function gathering what comes out (messages or errors) and
deciding after SETTLE seconds, a Light on the Tests page, and a link to the Summary tab that counts them.
Sun events is not here: its messages wait for the sun (tests/test_nodes.py runs it on a fast clock).

    uv run python scripts/build_test_flows.py
"""

from __future__ import annotations

import re
import shutil
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parent.parent / "examples" / "tests"
CHANNEL = "sun-calendar-tests-results"
PARIS = {"latitude": "48.8566", "longitude": "2.3522"}


@dataclass
class Check:
    tab: str
    label: str
    type: str
    verdict: str  # body of verdict(msgs) -> (ok, shown)
    config: dict[str, Any] = field(default_factory=dict)
    msgs: list[dict[str, Any]] = field(default_factory=lambda: [{}])  # what each message sent carries
    errors: bool = False  # the node's errors go to the check (not its outputs)
    settle: float = 0.5

    @property
    def slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "-", self.label.lower()).strip("-")


TABS = {
    "sun": ("Sun", "Day or night, where the sun is, and the day's events, at a given moment in Paris and up north."),
    "days": ("Days", "Workdays, weekends and public holidays: of a country, a region, in its language."),
    "errors": ("Errors", "A wrong place, time, date or country is an error a Catch node gets, saying what is wrong."),
}

ERR = "shown = [m.get('error', {}).get('message', 'no error') for m in msgs]\n"


def at(t: str) -> list[dict[str, Any]]:
    return [{"time": t}]


def on(d: str) -> list[dict[str, Any]]:
    return [{"date": d}]


CHECKS = [
    Check(
        "sun",
        "Noon in December is day",
        "sun-state",
        "m = msgs[0]\nreturn (m['port'], m['sun']['day']) == (1, True), m['sun']",
        PARIS,
        at("2026-12-15T12:00:00+01:00"),
    ),
    Check(
        "sun",
        "Before sunrise is night",
        "sun-state",
        "m = msgs[0]\nreturn (m['port'], m['sun']['day']) == (2, False), m['sun']",
        PARIS,
        at("2026-12-15T08:30:00+01:00"),
    ),
    Check(
        "sun",
        "Dawn to dusk counts the twilight",
        "sun-state",
        "m = msgs[0]\nreturn m['port'] == 1, m['sun']",
        PARIS | {"day_is": "dawn to dusk"},
        at("2026-12-15T08:20:00+01:00"),
    ),
    Check(
        "sun",
        "An offset starts the day later",
        "sun-state",
        "m = msgs[0]\nreturn m['port'] == 2, m['sun']",
        PARIS | {"offset": 30},
        at("2026-12-15T09:00:00+01:00"),
    ),
    Check(
        "sun",
        "Where the sun is",
        "sun-state",
        "s = msgs[0]['sun']\nreturn (round(s['elevation']), round(s['azimuth']), s['sunrise'][:15], s['sunset'][:15]) == "
        "(65, 184, '2026-06-21T05:4', '2026-06-21T21:5'), s",
        PARIS,
        at("2026-06-21T14:00:00+02:00"),
    ),
    Check(
        "sun",
        "Polar day has no sunset",
        "sun-state",
        "m = msgs[0]\nreturn (m['port'], m['sun']['sunrise'], m['sun']['sunset']) == (1, None, None), m['sun']",
        {"latitude": "78.22", "longitude": "15.65"},
        at("2026-06-21T02:00:00+02:00"),
    ),
    Check(
        "days",
        "A Tuesday is a workday",
        "day-kind",
        "d = msgs[0]['day']\nreturn (msgs[0]['port'], d['weekday'], d['workday']) == (1, 'Tuesday', True), d",
        {},
        on("2026-12-15"),
    ),
    Check(
        "days",
        "A Saturday is not",
        "day-kind",
        "d = msgs[0]['day']\nreturn (msgs[0]['port'], d['weekend'], d['workday']) == (2, True, False), d",
        {},
        on("2026-12-19"),
    ),
    Check(
        "days",
        "Christmas is a holiday",
        "day-kind",
        "d = msgs[0]['day']\nreturn (msgs[0]['port'], d['holiday']) == (1, 'Christmas Day'), d",
        {"pass_on": "holiday"},
        on("2026-12-25"),
    ),
    Check(
        "days",
        "A day off is weekend or holiday",
        "day-kind",
        "return [m['port'] for m in msgs] == [1, 1, 2], [m['day'] for m in msgs]",
        {"pass_on": "day off"},
        [{"date": "2026-12-19"}, {"date": "2026-12-25"}, {"date": "2026-12-15"}],
    ),
    Check(
        "days",
        "A region's own holiday",
        "day-kind",
        "return [m['day']['holiday'] for m in msgs] == ['Good Friday', \"Saint Stephen's Day\"], [m['day'] for m in msgs]",
        {"region": "57"},
        [{"date": "2026-04-03"}, {"date": "2026-12-26"}],
    ),
    Check(
        "days",
        "Names in French",
        "day-kind",
        "return msgs[0]['day']['holiday'] == 'Fête du Travail', msgs[0]['day']",
        {"language": "fr"},
        on("2026-05-01"),
    ),
    Check(
        "errors",
        "A latitude out of range",
        "sun-state",
        ERR + "return len(msgs) == 1 and \"latitude '100': between -90 and 90\" in shown[0], shown",
        {"latitude": "100", "longitude": "2"},
        errors=True,
    ),
    Check(
        "errors",
        "Not a time",
        "sun-state",
        ERR + "return len(msgs) == 1 and \"msg.time 'soon' is not a time\" in shown[0], shown",
        PARIS,
        at("soon"),
        errors=True,
    ),
    Check(
        "errors",
        "An unknown country",
        "day-kind",
        ERR + "return len(msgs) == 1 and \"country 'XX' is not known\" in shown[0], shown",
        {"country": "XX"},
        errors=True,
    ),
    Check(
        "errors",
        "Not a date",
        "day-kind",
        ERR + "return len(msgs) == 1 and \"msg.date '2026-02-30' is not a date\" in shown[0], shown",
        {},
        on("2026-02-30"),
        errors=True,
    ),
]

CHECK_CODE = """\
import asyncio

LABEL = {label!r}
SETTLE = {settle!r}  # seconds to wait after the first message, for the ones that follow


def verdict(msgs):
{verdict}


async def decide(send):
    await asyncio.sleep(SETTLE)
    msgs = context.get("msgs")
    try:
        ok, shown = verdict(msgs)
    except Exception as exc:  # a message of the wrong shape fails the check
        ok, shown = False, f"{{type(exc).__name__}}: {{exc}}"
    ok = bool(ok)
    node.status("green" if ok else "red", "as expected" if ok else f"got {{shown!r}}"[:120])
    await send({{"payload": shown, "ok": ok, "topic": LABEL}})


def on_message(msg, send):
    msgs = context.get("msgs", []) + [msg]
    context.set("msgs", msgs)
    if len(msgs) == 1:
        context.set("task", asyncio.ensure_future(decide(send)))
"""

MSGS_CODE = '''\
MSGS = {msgs!r}


async def on_message(msg, send):
    """The messages of the check: each one the inject's, with these properties set."""
    for extra in MSGS:
        await send({{**msg, **extra}})
'''

PORT_CODE = '''\
def on_message(msg, send):
    """Which output of the node the message came out of."""
    msg["port"] = {port}
    return msg
'''

SUMMARY_CODE = '''\
TOTAL = {total}


def on_message(msg, send):
    """Counts the results of the checks (one per Light of the Tests page)."""
    results = context.get("results", {{}})
    results[msg["topic"]] = bool(msg.get("ok"))
    context.set("results", results)
    failed = sorted(k for k, ok in results.items() if not ok)
    passed = sum(results.values())
    ok = passed == TOTAL
    text = f"{{passed}}/{{TOTAL}} passed"
    if failed:
        text += " — failed: " + ", ".join(failed)
    elif len(results) < TOTAL:
        text += f" — {{TOTAL - len(results)}} waiting"
    node.status("green" if ok else ("red" if failed else "blue"), text[:120])
    return {{"payload": text, "ok": ok, "topic": "All tests"}}
'''


def node(id_: str, type_: str, x: int, y: int, config: dict[str, Any] | None = None, wires=None, **extra) -> dict:
    n = {"id": id_, "type": type_, "x": x, "y": y, "config": config or {}, "wires": wires if wires is not None else []}
    n.update(extra)
    return n


def dump(path: Path, data: Any) -> None:
    path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=110))


def build() -> None:
    if ROOT.exists():
        shutil.rmtree(ROOT)
    flows_dir = ROOT / "flows"
    flows_dir.mkdir(parents=True)
    layouts = [
        {"id": "summary-light", "x": 0, "y": 0, "w": 3, "h": 1},
        {"id": "summary-text", "x": 3, "y": 0, "w": 9, "h": 1},
    ]
    order = ["summary"]

    for tab, (title, about) in TABS.items():
        (flows_dir / tab).mkdir()
        nodes = [
            node(f"{tab}-about", "comment", 0, -90, {"name": title, "text": about}),
            node(f"{tab}-report", "link-out", 1380, -90, {"name": "to the summary", "channel": CHANNEL}),
        ]
        y = 0
        for c in [c for c in CHECKS if c.tab == tab]:
            base = f"{tab}-{c.slug}"
            label = f"{title} · {c.label}"
            check_id, light_id, nut, setter = f"{base}-check", f"{base}-light", f"{base}-node", f"{base}-msgs"
            (flows_dir / tab / f"{base}-check.py").write_text(
                CHECK_CODE.format(label=label, settle=float(c.settle), verdict=textwrap.indent(c.verdict, "    "))
            )
            nodes.append(
                node(
                    check_id,
                    "function",
                    920,
                    y,
                    {"name": f"check: {c.label}", "code": {"$file": f"{tab}/{base}-check.py"}},
                    [[light_id, f"{tab}-report"]],
                )
            )
            nodes.append(
                node(
                    light_id, "ui-light", 1150, y, {"name": c.label, "group": "Tests", "label": label, "property": "ok"}
                )
            )
            layouts.append(
                {"id": light_id, "x": 3 * (len(layouts) - 2) % 12, "y": 1 + (len(layouts) - 2) // 4, "w": 3, "h": 1}
            )
            ports = []
            if not c.errors:
                for p in (1, 2):
                    pid = f"{base}-port{p}"
                    (flows_dir / tab / f"{pid}.py").write_text(PORT_CODE.format(port=p))
                    nodes.append(
                        node(
                            pid,
                            "function",
                            690,
                            y - 30 + 60 * (p - 1),
                            {"name": f"output {p}", "code": {"$file": f"{tab}/{pid}.py"}},
                            [[check_id]],
                        )
                    )
                    ports.append([pid])
            nodes.append(node(nut, c.type, 460, y, {"name": c.label, **c.config}, ports or [[], []]))
            (flows_dir / tab / f"{setter}.py").write_text(MSGS_CODE.format(msgs=c.msgs))
            nodes.append(
                node(setter, "function", 230, y, {"name": "messages", "code": {"$file": f"{tab}/{setter}.py"}}, [[nut]])
            )
            nodes.append(
                node(f"{base}-in", "inject", 0, y, {"name": c.label, "once": True, "payload": '"go"'}, [[setter]])
            )
            if c.errors:
                nodes.append(
                    node(
                        f"{base}-error", "catch", 690, y + 60, {"scope": "selected nodes", "nodes": [nut]}, [[check_id]]
                    )
                )
            y += 160
        dump(flows_dir / f"{tab}.yaml", {"id": tab, "label": title, "nodes": nodes})
        order.append(tab)

    total = len(CHECKS)
    (flows_dir / "summary").mkdir()
    (flows_dir / "summary" / "summary-count.py").write_text(SUMMARY_CODE.format(total=total))
    dump(
        flows_dir / "summary.yaml",
        {
            "id": "summary",
            "label": "Summary",
            "nodes": [
                node(
                    "summary-about",
                    "comment",
                    0,
                    -90,
                    {"name": "Summary", "text": f"Every check reports here through the link channel `{CHANNEL}`."},
                ),
                node("summary-in", "link-in", 0, 0, {"name": "results", "channel": CHANNEL}, [["summary-count"]]),
                node(
                    "summary-count",
                    "function",
                    230,
                    0,
                    {"name": "count the results", "code": {"$file": "summary/summary-count.py"}},
                    [["summary-light", "summary-text"]],
                ),
                node(
                    "summary-light",
                    "ui-light",
                    460,
                    0,
                    {"name": "All tests", "group": "Tests", "label": "All tests", "property": "ok"},
                ),
                node("summary-text", "ui-text", 460, 90, {"name": "Results", "group": "Tests", "label": "Results"}),
            ],
        },
    )
    (ROOT / "dashboard.yaml").write_text(
        yaml.safe_dump({"pages": ["Tests"], "layouts": {"Tests": layouts}}, sort_keys=False)
    )
    (ROOT / "wirefly.yaml").write_text(yaml.safe_dump({"name": "sun-calendar-tests", "flows": order}, sort_keys=False))
    print(f"{total} checks in {len(order)} tabs → {ROOT}")


if __name__ == "__main__":
    build()
