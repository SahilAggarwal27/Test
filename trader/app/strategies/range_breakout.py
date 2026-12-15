"""Range breakout sell.
At window_end: index = nearest weekly expiry; CE strike just above spot, PE strike just below.
Entry: SELL when premium breaks the window low. SL: window high. Carried overnight.
Non-expiry day: no fresh entry on a side that is still open. Expiry day: fresh entry always taken;
everything expiring is closed at schedule.expiry_squareoff by the engine.
"""
from datetime import date

from .base import EntrySpec, Strategy


class RangeBreakout(Strategy):
    def entries(self, ctx):
        p = self.cfg
        idx = min(p["indices"], key=ctx.nearest_expiry)
        expiry = ctx.nearest_expiry(idx)
        if expiry == date.max:
            ctx.log(f"{self.name}: no live expiry found")
            return []
        expiry_day = expiry == ctx.today

        if p.get("max_vix"):
            vix = ctx.vix()
            if vix and vix > p["max_vix"]:
                ctx.log(f"{self.name}: VIX {vix} > {p['max_vix']}, no fresh entry")
                return []

        spot = ctx.spot(idx)
        opts = [o for o in ctx.options(idx) if o["expiry"] == expiry]
        specs = []
        for side in p.get("sides", ["CE", "PE"]):
            if not expiry_day and ctx.has_open(self.name, idx, side):
                ctx.log(f"{self.name}: {idx} {side} already open, skip fresh entry")
                continue
            cands = [o for o in opts if o["instrument_type"] == side]
            if side == "CE":
                strike = min((o["strike"] for o in cands if o["strike"] > spot), default=None)
            else:
                strike = max((o["strike"] for o in cands if o["strike"] < spot), default=None)
            if strike is None:
                ctx.log(f"{self.name}: no {side} strike found for {idx} spot {spot}")
                continue
            inst = next(o for o in cands if o["strike"] == strike)
            lo, hi = ctx.window_hl(inst["instrument_token"], p["window_start"], p["window_end"])
            if lo is None:
                ctx.log(f"{self.name}: no candles for {inst['tradingsymbol']}")
                continue
            specs.append(EntrySpec(
                strategy=self.name, idx=idx, side=side, exchange=ctx.meta(idx)["opt_exchange"],
                symbol=inst["tradingsymbol"], token=inst["instrument_token"], expiry=str(expiry),
                qty=int(p.get("lots", 1)) * int(inst["lot_size"]), entry_trigger=lo, sl_trigger=hi))
        return specs
