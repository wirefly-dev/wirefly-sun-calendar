MSGS = [{'date': '2026-02-30'}]


async def on_message(msg, send):
    """The messages of the check: each one the inject's, with these properties set."""
    for extra in MSGS:
        await send({**msg, **extra})
