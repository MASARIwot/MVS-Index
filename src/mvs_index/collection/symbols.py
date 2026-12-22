def stooq_symbol(yahoo_symbol: str) -> str:
    """Map a Yahoo-style ticker to the Stooq CSV symbol."""
    symbol = yahoo_symbol.strip()
    if symbol.upper().endswith(".T"):
        return f"{symbol[:-2].lower()}.jp"
    if "." in symbol:
        return symbol.lower()
    return f"{symbol.lower()}.us"
