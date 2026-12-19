"""Κουπόνια της ημέρας: δυάδα, τριάδα, funbet και μονό σημείο κοντά στο 2.00.

Η «εκτιμώμενη απόδοση» είναι λίγο κάτω από τη δίκαιη (οι bookmakers κρατούν περιθώριο),
δηλαδή περίπου όση θα βρεις στην αγορά. Η επιλογή των σημείων γίνεται με βάση:
  * την πιθανότητα του μοντέλου,
  * το πόσο ο αγώνας ξεχωρίζει από έναν μέσο αγώνα (εκεί το μοντέλο ξέρει κάτι συγκεκριμένο),
  * την αξιοπιστία (πόσους αγώνες έχουμε για τις ομάδες).
Ένα σημείο ανά αγώνα, ώστε οι επιλογές να είναι ανεξάρτητες.
"""
from datetime import datetime, timedelta, timezone
from itertools import combinations

MARGIN = 0.93            # εκτιμώμενη απόδοση = δίκαιη × 0.93 (≈7% περιθώριο bookmaker)
MIN_DATA = 10


def est(fair):
    return max(1.01, round(fair * MARGIN, 2))


def _athens(dt):
    # ώρα Ελλάδας (θερινή: τελευταία Κυριακή Μαρτίου – τελευταία Κυριακή Οκτωβρίου)
    y = dt.year
    def last_sun(m):
        d = datetime(y, m + 1, 1, tzinfo=timezone.utc) - timedelta(days=1)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    off = 3 if last_sun(3) <= dt < last_sun(10) else 2
    return dt + timedelta(hours=off)


def _quality(leg, rel):
    edge = leg["p"] - leg["base"]
    return (edge + 0.5 * (leg["p"] - 0.6)) * rel


def _pool(matches, day):
    """Όλα τα υποψήφια σημεία των αγώνων μιας μέρας (ώρα Ελλάδας)."""
    out = []
    now = datetime.now(timezone.utc)
    for m in matches:
        ko = datetime.fromisoformat(m["date"].replace("Z", "+00:00"))
        if ko <= now or _athens(ko).date().isoformat() != day or (m.get("data_n") or 0) < MIN_DATA:
            continue
        rel = min(1.0, m["data_n"] / 15)
        for lg in m.get("_legs") or []:
            if lg["p"] - lg["base"] < 0.02:          # θέλουμε ο αγώνας να «δείχνει» κάτι πέρα από τον μέσο όρο
                continue
            o = est(lg["fair"])
            if o < 1.18:
                continue
            out.append({"mid": m["id"], "league": m["league"], "date": m["date"], "home": m["home"], "away": m["away"],
                        "group": lg["group"], "sel": lg["sel"], "p": lg["p"], "fair": lg["fair"], "odds": o,
                        "base": lg["base"], "why": lg["why"], "q": _quality(lg, rel)})
    return out


def _coupon(kind, title, legs, note):
    p, fair, odds = 1.0, 1.0, 1.0
    for x in legs:
        p *= x["p"]; fair *= x["fair"]; odds *= x["odds"]
    clean = [{k: x[k] for k in ("mid", "league", "date", "home", "away", "group", "sel", "p", "fair", "odds", "why")} for x in legs]
    return {"kind": kind, "title": title, "legs": clean, "p": round(p, 4), "fair": round(fair, 2),
            "odds": round(odds, 2), "note": note}


def _combo(cands, n, lo_odds, hi_odds, exclude=()):
    """Ο καλύτερος συνδυασμός n σημείων από διαφορετικούς αγώνες με συνολική απόδοση στο εύρος."""
    cands = sorted((c for c in cands if c["mid"] not in exclude), key=lambda c: c["q"], reverse=True)[:22]
    best, bs = None, -9
    for comb in combinations(cands, n):
        if len({c["mid"] for c in comb}) < n:
            continue
        o = 1.0
        for c in comb:
            o *= c["odds"]
        if not (lo_odds <= o <= hi_odds):
            continue
        sc = sum(c["q"] for c in comb)
        if sc > bs:
            best, bs = list(comb), sc
    return best


def for_day(matches, day):
    pool = _pool(matches, day)
    if not pool:
        return None
    out = []
    # μονό κοντά στο 2.00
    single = [x for x in pool if 1.85 <= x["odds"] <= 2.20]
    if single:
        x = max(single, key=lambda x: (x["p"] - x["base"]) + 0.3 * x["q"])
        out.append(_coupon("single", "Σημείο κοντά στο 2.00", [x],
                           "Μία επιλογή με απόδοση γύρω στο 2 όπου ο αγώνας ξεχωρίζει περισσότερο από έναν μέσο αγώνα."))
    rng = lambda lo, hi: [x for x in pool if lo <= x["p"] <= hi]
    dbl = _combo(rng(0.60, 0.86), 2, 1.8, 3.5)
    if dbl:
        out.append(_coupon("double", "Δυάδα", dbl, "Δύο σίγουρα σημεία από διαφορετικούς αγώνες."))
    n_matches = len({x["mid"] for x in pool})
    used = {x["mid"] for x in dbl} if dbl and n_matches >= 6 else set()
    trb = _combo(rng(0.55, 0.84), 3, 2.6, 7.0, used)
    if trb:
        out.append(_coupon("treble", "Τριάδα", trb, "Τρία σημεία με καλή ισορροπία πιθανότητας και απόδοσης."))
    # funbet: λίγο ρίσκο, μεγάλη απόδοση
    fun = None
    for n in (4, 5, 3):
        fun = _combo(rng(0.38, 0.66), n, 9, 40) if n_matches >= n else None
        if fun:
            break
    if fun:
        out.append(_coupon("fun", "Funbet της μέρας", fun, "Για πλάκα, με μικρό ποσό: μεγάλη απόδοση, μικρή πιθανότητα."))
    return {"day": day, "coupons": out, "matches": len({x["mid"] for x in pool})} if out else None


def build(index, days=4):
    today = _athens(datetime.now(timezone.utc)).date()
    res = []
    for k in range(days):
        d = (today + timedelta(days=k)).isoformat()
        c = for_day(index["matches"], d)
        if c:
            res.append(c)
    return {"margin": MARGIN, "days": res}
