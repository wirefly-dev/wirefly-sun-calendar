MSGS = [{'time': '2026-12-15T12:00:00+01:00'}]


async def on_message(msg, send):
    """The messages of the check: each one the inject's, with these properties set."""
    for extra in MSGS:
        await send({**msg, **extra})
