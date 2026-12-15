from dataclasses import dataclass


@dataclass
class EntrySpec:
    strategy: str
    idx: str
    side: str          # CE / PE
    exchange: str
    symbol: str
    token: int
    expiry: str
    qty: int
    entry_trigger: float   # SELL when premium falls to this
    sl_trigger: float      # BUY back when premium rises to this


class Strategy:
    """Subclass and implement entries(ctx). Return a list of EntrySpec (sell setups)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.name = cfg["name"]
        self.entry_time = cfg["window_end"]

    def entries(self, ctx):
        raise NotImplementedError
