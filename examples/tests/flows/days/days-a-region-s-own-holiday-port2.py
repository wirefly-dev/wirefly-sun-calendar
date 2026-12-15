def on_message(msg, send):
    """Which output of the node the message came out of."""
    msg["port"] = 2
    return msg
