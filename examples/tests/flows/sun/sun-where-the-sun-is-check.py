import asyncio

LABEL = 'Sun · Where the sun is'
SETTLE = 0.5  # seconds to wait after the first message, for the ones that follow


def verdict(msgs):
    s = msgs[0]['sun']
    return (round(s['elevation']), round(s['azimuth']), s['sunrise'][:15], s['sunset'][:15]) == (65, 184, '2026-06-21T05:4', '2026-06-21T21:5'), s


async def decide(send):
    await asyncio.sleep(SETTLE)
    msgs = context.get("msgs")
    try:
        ok, shown = verdict(msgs)
    except Exception as exc:  # a message of the wrong shape fails the check
        ok, shown = False, f"{type(exc).__name__}: {exc}"
    ok = bool(ok)
    node.status("green" if ok else "red", "as expected" if ok else f"got {shown!r}"[:120])
    await send({"payload": shown, "ok": ok, "topic": LABEL})


def on_message(msg, send):
    msgs = context.get("msgs", []) + [msg]
    context.set("msgs", msgs)
    if len(msgs) == 1:
        context.set("task", asyncio.ensure_future(decide(send)))
