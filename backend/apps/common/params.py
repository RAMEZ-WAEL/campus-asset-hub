"""Reading loosely typed query parameters."""


def query_id(value: str | None) -> int | None:
    """Parse an id from a query string, or ``None`` when it is not a plain number.

    ``str.isdigit`` alone is not enough: it accepts characters such as ``"²"``
    that ``int`` then refuses.
    """
    if value and value.isascii() and value.isdigit():
        return int(value)
    return None
