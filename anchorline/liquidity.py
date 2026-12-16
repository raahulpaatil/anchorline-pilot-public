"""Liquidity filter. Returns (ok, note); the note names the rule that failed, or the numbers that passed,
and is stored so a reviewer can see why a name was excluded or admitted."""
from . import config


def check(asset, price, liq, notional):
    L = config.LIQUIDITY
    ex = (asset.get("exchange") or "").upper()
    if ex not in L["exchanges"]:
        return False, (f"excluded [rule: exchange]: {ex or 'unknown'} is not one of {'/'.join(L['exchanges'])} "
                       f"(OTC and unknown venues are not traded)")
    if price < L["min_price"]:
        return False, f"excluded [rule: min_price]: price ${price:.2f} is below the ${L['min_price']:.0f} minimum"
    adv = liq.get("avg_dollar_volume")
    if adv is None:
        why = f" (data call failed: {liq['error']})" if liq.get("error") else ""
        return False, ("excluded [rule: volume_history]: no daily volume history available, so liquidity cannot be "
                       "shown" + why)
    floor = L["min_avg_dollar_volume"] if liq.get("feed") == "sip" else L["min_avg_dollar_volume_iex"]
    if adv < floor:
        return False, (f"excluded [rule: min_avg_dollar_volume]: {liq['days']}-day average dollar volume "
                       f"${adv:,.0f} is below ${floor:,.0f} ({liq['feed']} feed)")
    pct = notional / adv * 100
    if pct > L["max_order_pct_of_adv"]:
        return False, (f"excluded [rule: max_order_pct_of_adv]: order ${notional:,.0f} is {pct:.2f}% of average daily "
                       f"dollar volume (max {L['max_order_pct_of_adv']}%)")
    return True, (f"passed: {ex}, price ${price:.2f}, {liq['days']}-day avg dollar volume ${adv:,.0f} "
                  f"({liq['feed']}), order is {pct:.3f}% of it")
