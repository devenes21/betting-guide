"""Μπάσκετ: δεδομένα -> μοντέλο -> προβλέψεις/αγορές/προτάσεις -> docs/data/{bel,gbl}.json + γραμμές για το index."""
import json
from datetime import date, datetime, timedelta, timezone

import numpy as np
from scipy.stats import norm

from . import basket as B
from . import basket_fetch as BF
from .config import OUT

BASKET_LEAGUES = {  # key: (όνομα, σημαία, μέρες μπροστά)
    "bel": ("EuroLeague", "🏀", 14),
    "gbl": ("Basket League", "🇬🇷🏀", 14),
}
AVG = "__avg__"
AVG_KEYS = [("Πόντοι", "pts"), ("Ριμπάουντ", "reb"), ("Επιθ. ριμπάουντ", "oreb"), ("Ασίστ", "ast"), ("Τρίποντα", "fg3m"),
            ("Προσπ. τριπόντων", "fg3a"), ("Βολές", "fta"), ("Κλεψίματα", "stl"), ("Κοψίματα", "blk"), ("Λάθη", "tov"), ("Φάουλ", "pf")]


def _team_games(games, key, season=None):
    return [g for g in games if g["played"] and key in (g["hk"], g["ak"]) and (season is None or g["season"] == season)]


def form(games, key, names, n=6):
    out = []
    for g in sorted(_team_games(games, key), key=lambda g: g["date"])[-n:][::-1]:
        home = g["hk"] == key
        pf, pa = (g["hs"], g["as"]) if home else (g["as"], g["hs"])
        out.append({"date": g["date"][:10], "opp": names.get(g["ak"] if home else g["hk"]), "ha": "Ε" if home else "Φ",
                    "score": f"{pf}-{pa}", "res": "Ν" if pf > pa else "Η", "total": pf + pa})
    return out


def averages(games, key, season):
    gs = _team_games(games, key, season)
    res = {}
    for where in ("all", "home", "away"):
        sub = [g for g in gs if where == "all" or (g["hk"] == key) == (where == "home")]
        tab = {}
        for lab, k in AVG_KEYS:
            f, a = [], []
            for g in sub:
                b = g.get("box")
                if k == "pts":
                    vf, va = (g["hs"], g["as"]) if g["hk"] == key else (g["as"], g["hs"])
                elif b:
                    me, op = ("home", "away") if g["hk"] == key else ("away", "home")
                    vf, va = b["teams"][me].get(k), b["teams"][op].get(k)
                else:
                    continue
                f.append(vf); a.append(va)
            tab[lab] = [round(float(np.mean(f)), 1) if f else None, round(float(np.mean(a)), 1) if a else None]
        qs = [g["q"] for g in sub if g.get("q") and len(g["q"]) >= 4]
        for i in range(4):
            if qs:
                tab[f"{i + 1}ο δεκάλεπτο"] = [round(float(np.mean([q[i][0] if g["hk"] == key else q[i][1] for g, q in zip([g for g in sub if g.get('q') and len(g['q']) >= 4], qs)])), 1),
                                            round(float(np.mean([q[i][1] if g["hk"] == key else q[i][0] for g, q in zip([g for g in sub if g.get('q') and len(g['q']) >= 4], qs)])), 1)]
        wins = sum(1 for g in sub if (g["hs"] > g["as"]) == (g["hk"] == key))
        res[where] = {"n": len(sub), "w": wins, "stats": tab}
    tot = [g["hs"] + g["as"] for g in gs]
    res["rates"] = {"Μ.Ο. συνόλου πόντων": round(float(np.mean(tot)), 1) if tot else None,
                    "Νίκες %": round(100 * res["all"]["w"] / len(gs)) if gs else None}
    return res


def table(games, season, names, phase=None):
    t = {}
    for g in games:
        if not g["played"] or g["season"] != season or (phase and g["phase"] != phase):
            continue
        for k, pf, pa in ((g["hk"], g["hs"], g["as"]), (g["ak"], g["as"], g["hs"])):
            r = t.setdefault(k, {"team": names[k], "p": 0, "w": 0, "l": 0, "pf": 0, "pa": 0})
            r["p"] += 1; r["pf"] += pf; r["pa"] += pa
            r["w"] += pf > pa; r["l"] += pf < pa
    rows = sorted(t.values(), key=lambda r: (-r["w"], r["l"], -(r["pf"] - r["pa"])))
    for r in rows:
        r["diff"] = r["pf"] - r["pa"]
    return rows


def h2h(games, a, b, names, n=6):
    g = sorted([g for g in games if g["played"] and {g["hk"], g["ak"]} == {a, b}], key=lambda g: g["date"])[-n:]
    return [{"date": x["date"][:10], "home": names[x["hk"]], "away": names[x["ak"]], "score": f"{x['hs']}-{x['as']}",
             "total": x["hs"] + x["as"]} for x in reversed(g)]


def team_expect(M, H, A):
    exp, base = {}, {}
    for k in B.TEAM_STATS:
        f = M.stats.get(k)
        if not f:
            continue
        eh, ea = B.expect_add(f, H, A)
        bh, ba = B.expect_add(f, AVG, AVG)
        exp[k] = ((eh, ea), f["sd"])
        base[k] = ((bh, ba), f["sd"])
    return exp, base


def predict(M, games, H, A, ref, names=None):
    mh, ma, pace = M.points(H, A)
    bh, ba, _ = M.points(AVG, AVG)
    texp, tbase = team_expect(M, H, A)
    # προβολές παικτών: τα αναμενόμενα της ομάδας σε αυτόν τον αγώνα / τα αναμενόμενα απέναντι σε μέσο αντίπαλο
    players = {}
    for key, opp, is_home, mu in ((H, A, True, mh), (A, H, False, ma)):
        e_vs = {"pts": mu}
        e_avg = {"pts": (M.points(key, AVG)[0] if is_home else M.points(AVG, key)[1])}
        for k in ("reb", "ast", "fg3m", "stl", "blk"):
            if k in texp:
                e_vs[k] = texp[k][0][0 if is_home else 1]
                f = M.stats[k]
                e_avg[k] = B.expect_add(f, key, AVG)[0] if is_home else B.expect_add(f, AVG, key)[1]
        players[key] = B.player_projections(games, key, opp, M, is_home, ref, e_vs, e_avg)
    mk = B.game_markets(mh, ma, M, (names or {}).get(H, H), (names or {}).get(A, A), texp)
    return mh, ma, pace, texp, tbase, players, mk, bh, ba


def backtest(rows, days=400):
    last = date.fromisoformat(rows[-1]["date"])
    start = (last - timedelta(days=days)).isoformat()
    test = [r for r in rows if r["date"] >= start]
    weeks = sorted({(date.fromisoformat(r["date"]) - timedelta(days=date.fromisoformat(r["date"]).weekday())).isoformat() for r in test})
    res = []
    for wk in weeks:
        end = (date.fromisoformat(wk) + timedelta(days=7)).isoformat()
        try:
            M = B.Model(rows, wk)
        except Exception:
            continue
        if not M.eff and not M.pts:
            continue
        for r in test:
            if wk <= r["date"] < end:
                eh, ea, _ = M.points(r["home"], r["away"])
                if eh is None:
                    continue
                ph = 1 - norm.cdf(0, eh - ea, M.sd_margin)
                res.append({"ph": ph, "hw": r["hp"] > r["ap"], "em": eh - ea, "m": r["hp"] - r["ap"], "et": eh + ea,
                            "t": r["hp"] + r["ap"], "sdt": M.sd_total})
    if not res:
        return None
    hw_rate = np.mean([r["hw"] for r in res])
    ll = lambda p, y: -np.log(p if y else 1 - p)
    rep = {
        "matches": len(res),
        "logloss_model": round(float(np.mean([ll(np.clip(r["ph"], 0.01, 0.99), r["hw"]) for r in res])), 4),
        "logloss_home_rate": round(float(np.mean([ll(hw_rate, r["hw"]) for r in res])), 4),
        "winner_hit": round(100 * float(np.mean([(r["ph"] > 0.5) == r["hw"] for r in res])), 1),
        "mae_margin": round(float(np.mean([abs(r["em"] - r["m"]) for r in res])), 2),
        "mae_total": round(float(np.mean([abs(r["et"] - r["t"]) for r in res])), 2),
        "mae_total_naive": round(float(np.mean([abs(np.mean([x["t"] for x in res]) - r["t"]) for r in res])), 2),
        "over_hit": round(100 * float(np.mean([(r["t"] > r["et"]) for r in res])), 1),
    }
    cal = []
    allp = [(r["ph"], r["hw"]) for r in res] + [(1 - r["ph"], not r["hw"]) for r in res]
    for lo in np.arange(0, 1, 0.1):
        b = [y for p, y in allp if lo <= p < lo + 0.1]
        if len(b) >= 15:
            cal.append({"range": f"{int(lo * 100)}-{int(lo * 100 + 10)}%", "n": len(b), "hit": round(100 * float(np.mean(b)), 1)})
    rep["calibration"] = cal
    return rep


def build(index, do_bt=False):
    today = datetime.now(timezone.utc)
    ref = (today.date() + timedelta(days=1)).isoformat()
    sources = {"bel": BF.euroleague, "gbl": BF.greek_league}
    for lkey, fetcher in sources.items():
        name, flag, days = BASKET_LEAGUES[lkey]
        try:
            games = fetcher()
        except Exception as e:  # ένα πρόβλημα στο site δεν πρέπει να ρίξει όλη την ενημέρωση
            print(f"  ! {name}: {e}")
            continue
        rows, names = B.prepare(games)
        if len(rows) < 50:
            print(f"  ! {name}: λίγα δεδομένα ({len(rows)})")
            continue
        M = B.Model(rows, ref)
        cur = max(g["season"] for g in games)
        bt_path = OUT / f"backtest_{lkey}.json"
        if do_bt or not bt_path.exists():
            bt = backtest(rows)
            bt_path.write_text(json.dumps(bt, ensure_ascii=False, indent=1), "utf-8")
            print("   backtest:", {k: v for k, v in (bt or {}).items() if k != "calibration"})
        bt = json.loads(bt_path.read_text("utf-8"))
        since = (today.date() - timedelta(days=400)).isoformat()
        counts = {}
        for r in rows:
            if r["date"] >= since:
                for t in (r["home"], r["away"]):
                    counts[t] = counts.get(t, 0) + 1
        horizon = (today + timedelta(days=days)).isoformat()
        fx = [g for g in games if not g["played"] and today.isoformat()[:16] <= g["date"][:16] <= horizon]
        out = []
        for g in sorted(fx, key=lambda g: g["date"]):
            H, A = g["hk"], g["ak"]
            mh, ma, pace, texp, tbase, players, mk, bh, ba = predict(M, games, H, A, ref, names)
            if mh is None:
                continue
            Hn, An = names[H], names[A]
            pl_named = {Hn: players[H], An: players[A]}
            mk += B.player_markets(players[H], Hn) + B.player_markets(players[A], An)
            picks, legs = B.recommend(mh, ma, bh, ba, M, Hn, An, texp, tbase, pl_named)
            ph = 1 - norm.cdf(0, mh - ma, M.sd_margin)
            expected = {"Πόντοι": [round(mh, 1), round(ma, 1)]}
            if pace:
                expected["Κατοχές (ρυθμός)"] = [round(pace, 1), round(pace, 1)]
            for k, nm in B.TEAM_STATS.items():
                if k in texp:
                    expected[nm] = [round(texp[k][0][0], 1), round(texp[k][0][1], 1)]
            for i in range(4):
                expected[f"{i + 1}ο δεκάλεπτο"] = [round(M.qshare[i] * mh, 1), round(M.qshare[i] * ma, 1)]
            likely = f"{round(mh)}-{round(ma)}"
            rel = min(counts.get(H, 0), counts.get(A, 0))
            eff = M.eff or {}
            full = {
                "id": g["id"], "league": lkey, "sport": "basket", "date": g["date"], "home": Hn, "away": An,
                "venue": g.get("venue"), "round": g.get("round"), "expected": expected, "likely_score": likely,
                "markets": mk, "picks": {"picks": picks}, "data_n": rel,
                "ratings": {Hn: {"off": round(eff.get("mu", 0) + eff.get("o", {}).get(H, 0), 1) if eff else None,
                                 "def": round(eff.get("mu", 0) + eff.get("d", {}).get(H, 0), 1) if eff else None},
                            An: {"off": round(eff.get("mu", 0) + eff.get("o", {}).get(A, 0), 1) if eff else None,
                                 "def": round(eff.get("mu", 0) + eff.get("d", {}).get(A, 0), 1) if eff else None}},
                "form": {Hn: form(games, H, names), An: form(games, A, names)},
                "averages": {Hn: averages(games, H, cur), An: averages(games, A, cur)},
                "players": pl_named,
                "h2h": h2h(games, H, A, names),
            }
            out.append(full)
            index["matches"].append({
                "id": g["id"], "league": lkey, "sport": "basket", "date": g["date"], "home": Hn, "away": An,
                "p": [round(float(ph), 4), round(float(1 - ph), 4)], "pts": expected["Πόντοι"], "likely_score": likely,
                "total": round(mh + ma, 1), "spread": round(mh - ma, 1), "data_n": rel, "_legs": legs,
                "picks": [{k: v for k, v in pk.items() if k in ("tier", "title", "group", "sel", "p_eff", "fair", "base", "why", "score")}
                          for pk in picks],
            })
        model_info = {"sport": "basket", "n_matches": len(rows), "with_box": sum(1 for r in rows if "poss" in r),
                      "home_adv": round(float(M.eff["home"] * (M.pace["mu"] if M.pace else 72) / 100), 2) if M.eff else None,
                      "pace": round(float(M.pace["mu"]), 1) if M.pace else None, "sd_margin": round(M.sd_margin, 1),
                      "sd_total": round(M.sd_total, 1), "qshare": [round(x, 3) for x in M.qshare]}
        phase = "RS" if lkey == "bel" else "00000001"
        (OUT / f"{lkey}.json").write_text(json.dumps({
            "league": lkey, "sport": "basket", "name": name, "season": cur, "model": model_info, "backtest": bt,
            "table": table(games, cur, names, phase), "matches": out}, ensure_ascii=False, separators=(",", ":")), "utf-8")
        index["leagues"].append({"key": lkey, "name": name, "flag": flag, "n": len(out), "sport": "basket"})
        print(f"  ✓ {name}: {len(out)} αγώνες ({len(rows)} στο ιστορικό)")
