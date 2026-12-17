"""Κατεβάζει δεδομένα, εκπαιδεύει τα μοντέλα και γράφει docs/data/predictions.json.

Χρήση:  python build.py            (κανονική ενημέρωση)
        python build.py --backtest (και έλεγχος ακρίβειας στο παρελθόν – πιο αργό)
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone

import numpy as np

from bettor import fetch, markets, model
from bettor.config import CACHE, OUT, SEASONS, XG_WEIGHT


def load_matches():
    rows = fetch.football_data()
    detail = fetch.espn_events(rows)
    for r in rows:
        d = detail.get((r["date"], r["home"]))
        r["goals"] = None
        if d:
            for side, pre in (("home", "h_"), ("away", "a_")):
                for k, v in d["teams"].get(side, {}).get("stats", {}).items():
                    r[pre + k] = v
            r["goals"] = d["goals"]
            if not r["referee"] and d.get("referee"):
                r["referee"] = d["referee"]
    rows.sort(key=lambda r: r["date"])
    return rows


def fit_all(matches, ref_date):
    cur = SEASONS[-1][0]
    prior = model.promoted_prior(matches, cur)
    fits = {"goals": model.fit_rates(matches, "h_gt", "a_gt", ref_date, prior)}
    for k, (hk, ak, _) in model.STATS.items():
        fits[k] = model.fit_rates(matches, hk, ak, ref_date, prior if k in ("shots", "sot") else None)
    return fits


def team_form(matches, team, n=6):
    games = [m for m in matches if team in (m["home"], m["away"])][-n:]
    out = []
    for m in reversed(games):
        home = m["home"] == team
        gf, ga = (m["hg"], m["ag"]) if home else (m["ag"], m["hg"])
        xf, xa = (m.get("hxg"), m.get("axg")) if home else (m.get("axg"), m.get("hxg"))
        out.append({"date": m["date"], "opp": m["away"] if home else m["home"], "ha": "Ε" if home else "Φ",
                    "score": f"{gf}-{ga}", "res": "Ν" if gf > ga else ("Ι" if gf == ga else "Η"),
                    "xg": None if xf is None else round(xf, 2), "xga": None if xa is None else round(xa, 2),
                    "xg_real": (m["hxg_src"] if home else m["axg_src"]) == "xg"})
    return out


AVG_KEYS = [("Γκολ", "hg", "ag"), ("xG", "hxg", "axg"), ("Σουτ", "hs", "as"), ("Σουτ στόχο", "hst", "ast"),
            ("Κόρνερ", "hc", "ac"), ("Κίτρινες", "hy", "ay"), ("Φάουλ", "hf", "af"),
            ("Οφσάιντ", "h_off", "a_off"), ("Κατοχή %", "h_poss", "a_poss"), ("Πάσες", "h_pass", "a_pass"),
            ("Τάκλιν", "h_tack", "a_tack"), ("Σέντρες", "h_cross", "a_cross")]


def team_averages(matches, team, season):
    gs = [m for m in matches if m["season"] == season and team in (m["home"], m["away"])]
    res = {}
    for where in ("all", "home", "away"):
        sub = [m for m in gs if where == "all" or (m["home"] == team) == (where == "home")]
        tab = {}
        for lab, hk, ak in AVG_KEYS:
            f, a = [], []
            for m in sub:
                h = m["home"] == team
                vf, va = (m.get(hk), m.get(ak)) if h else (m.get(ak), m.get(hk))
                if vf is not None:
                    f.append(vf)
                    a.append(va)
            tab[lab] = [round(float(np.mean(f)), 2) if f else None, round(float(np.mean(a)), 2) if a else None]
        res[where] = {"n": len(sub), "stats": tab}
    # ποσοστά αγορών
    def pct(cond):
        return round(100 * sum(cond(m) for m in gs) / len(gs)) if gs else None
    res["rates"] = {
        "Over 2.5": pct(lambda m: m["hg"] + m["ag"] > 2.5),
        "G/G": pct(lambda m: m["hg"] > 0 and m["ag"] > 0),
        "Καθαρή εστία": pct(lambda m: (m["ag"] if m["home"] == team else m["hg"]) == 0),
        "Γκολ 1ου ημιχ.": pct(lambda m: (m["hthg"] or 0) + (m["htag"] or 0) > 0),
    }
    return res


def table(matches, season):
    t = {}
    for m in matches:
        if m["season"] != season:
            continue
        for team, gf, ga in ((m["home"], m["hg"], m["ag"]), (m["away"], m["ag"], m["hg"])):
            r = t.setdefault(team, {"team": team, "p": 0, "w": 0, "d": 0, "l": 0, "gf": 0, "ga": 0, "pts": 0, "xgf": 0, "xga": 0})
            r["p"] += 1
            r["gf"] += gf
            r["ga"] += ga
            r["w"] += gf > ga
            r["d"] += gf == ga
            r["l"] += gf < ga
            r["pts"] += 3 * (gf > ga) + (gf == ga)
        r_h, r_a = t[m["home"]], t[m["away"]]
        if m.get("hxg") is not None:
            r_h["xgf"] += m["hxg"]; r_h["xga"] += m["axg"]
            r_a["xgf"] += m["axg"]; r_a["xga"] += m["hxg"]
    rows = sorted(t.values(), key=lambda r: (-r["pts"], -(r["gf"] - r["ga"]), -r["gf"]))
    for r in rows:
        r["xgf"], r["xga"] = round(r["xgf"], 1), round(r["xga"], 1)
    return rows


def h2h(matches, a, b, n=6):
    g = [m for m in matches if {m["home"], m["away"]} == {a, b}][-n:]
    return [{"date": m["date"], "home": m["home"], "away": m["away"], "score": f"{m['hg']}-{m['ag']}",
             "ht": None if m["hthg"] is None else f"{int(m['hthg'])}-{int(m['htag'])}",
             "corners": None if m.get("hc") is None else int(m["hc"] + m["ac"]),
             "cards": None if m.get("hy") is None else int(m["hy"] + m["ay"])} for m in reversed(g)]


def predict(fits, timing, H, A, inj_h, inj_a, ref_factor=1.0):
    lh, la = model.expect(fits["goals"], H, A)
    lh *= inj_h["att_mult"] * inj_a["def_mult"]
    la *= inj_a["att_mult"] * inj_h["def_mult"]
    tt = timing["team"]
    s1 = timing["first_half"]
    h1h = (tt.get(H, {}).get("for", s1) + tt.get(A, {}).get("ag", s1)) / 2
    h1a = (tt.get(A, {}).get("for", s1) + tt.get(H, {}).get("ag", s1)) / 2
    mk, M = markets.goal_markets(lh, la, h1h, h1a, timing["cdf"], H, A)
    expected = {"Γκολ": [round(lh, 2), round(la, 2)]}
    for k, (_, _, name) in model.STATS.items():
        f = fits.get(k)
        if not f:
            continue
        mh, ma = model.expect(f, H, A)
        if k in ("shots", "sot", "corners"):
            mh *= inj_h["att_mult"] ** 0.5 * inj_a["def_mult"] ** 0.5
            ma *= inj_a["att_mult"] ** 0.5 * inj_h["def_mult"] ** 0.5
        if k == "yellow":
            mh *= ref_factor
            ma *= ref_factor
        expected[name] = [round(mh, 2), round(ma, 2)]
        if k == "passes":
            mk += markets.normal_markets(name, mh, ma, np.sqrt(f["phi"] * (mh + ma) / 2), H, A, 50)
            tot = mh + ma
            expected["Κατοχή % (εκτίμηση)"] = [round(100 * mh / tot, 1), round(100 * ma / tot, 1)]
        elif k in ("tackles", "crosses", "saves"):
            mk += markets.stat_markets(name, mh, ma, f["phi"], H, A, lines_around=1)
        else:
            mk += markets.stat_markets(name, mh, ma, f["phi"], H, A)
    top = sorted(((M[i, j], i, j) for i in range(6) for j in range(6)), reverse=True)[0]
    # «μέσος αγώνας» του πρωταθλήματος (μέσες ομάδες, με έδρα) ως σημείο σύγκρισης
    AVG = "__league_average__"
    M_base = markets.score_matrix(*model.expect(fits["goals"], AVG, AVG))
    expected_base = {name: list(model.expect(fits[k], AVG, AVG)) for k, (_, _, name) in model.STATS.items() if fits.get(k)}
    picks = markets.recommend(M, M_base, mk, H, A, expected, expected_base)
    return mk, expected, f"{top[1]}-{top[2]}", picks


def backtest(matches):
    """Walk-forward: για κάθε εβδομάδα εκπαιδεύει μόνο με προηγούμενα δεδομένα και προβλέπει."""
    cur = SEASONS[-1][0]
    prev = SEASONS[-2][0]
    test = [m for m in matches if m["season"] in (prev, cur) and m["date"] >= f"20{prev[:2]}-10-01"]
    weeks = sorted({(date.fromisoformat(m["date"]) - timedelta(days=date.fromisoformat(m["date"]).weekday())).isoformat()
                    for m in test})
    res = []
    for wk in weeks:
        end = (date.fromisoformat(wk) + timedelta(days=7)).isoformat()
        fit = model.fit_rates(matches, "h_gt", "a_gt", wk, model.promoted_prior(matches, cur))
        for m in test:
            if wk <= m["date"] < end:
                lh, la = model.expect(fit, m["home"], m["away"])
                M = markets.score_matrix(lh, la)
                i, j = np.indices(M.shape)
                p = np.array([M[i > j].sum(), M[i == j].sum(), M[i < j].sum()])
                o = 0 if m["hg"] > m["ag"] else (1 if m["hg"] == m["ag"] else 2)
                oc = m["odds_close"]
                pb = None
                if all(oc):
                    pb = 1 / np.array(oc)
                    pb = pb / pb.sum()
                po = M[i + j > 2.5].sum()
                res.append({"p": p, "o": o, "pb": pb, "po": po, "over": m["hg"] + m["ag"] > 2.5,
                            "pbt": M[(i > 0) & (j > 0)].sum(), "bt": m["hg"] > 0 and m["ag"] > 0})
    ll = lambda arr: float(np.mean(arr))
    with_b = [r for r in res if r["pb"] is not None]
    rep = {
        "matches": len(res),
        "logloss_model": round(ll([-np.log(r["p"][r["o"]]) for r in with_b]), 4),
        "logloss_bookmaker": round(ll([-np.log(r["pb"][r["o"]]) for r in with_b]), 4),
        "logloss_uniform": round(float(np.log(3)), 4),
        "brier_over25": round(ll([(r["po"] - r["over"]) ** 2 for r in res]), 4),
        "brier_btts": round(ll([(r["pbt"] - r["bt"]) ** 2 for r in res]), 4),
    }
    # βαθμονόμηση: όταν το μοντέλο λέει Χ%, πόσο συχνά συμβαίνει;
    cal = []
    allp = [(r["p"][k], r["o"] == k) for r in res for k in range(3)] + [(r["po"], r["over"]) for r in res]
    for lo in np.arange(0, 1, 0.1):
        b = [y for p, y in allp if lo <= p < lo + 0.1]
        if len(b) >= 20:
            cal.append({"range": f"{int(lo * 100)}-{int(lo * 100 + 10)}%", "n": len(b), "hit": round(100 * np.mean(b), 1)})
    rep["calibration"] = cal
    return rep


def main():
    CACHE.mkdir(exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    print("• Δεδομένα αγώνων…")
    matches = load_matches()
    coef = model.add_xg_proxy(matches)
    today = datetime.now(timezone.utc).date()
    ref = (today + timedelta(days=1)).isoformat()
    print(f"  {len(matches)} αγώνες, xG proxy = {coef[0]:.3f}·σουτ στόχο + {coef[1]:.3f}·άλλα σουτ")
    print("• Εκπαίδευση μοντέλων…")
    fits = fit_all(matches, ref)
    timing = model.goal_timing(matches)
    refs, _ = model.referee_factors(matches)
    print("• Πρόγραμμα & τραυματισμοί…")
    fx = fetch.fixtures()
    players = fetch.fpl_players()
    cur = SEASONS[-1][0]
    known = set(fits["goals"]["teams"])
    out_matches = []
    inj_cache = {}
    for f in fx:
        H, A = f["home"], f["away"]
        if H not in known or A not in known:
            continue
        for t in (H, A):
            if t not in inj_cache:
                inj_cache[t] = model.injury_impact(players, t, today)
        referee, rf = None, 1.0
        s = fetch._summary(f["id"]) if (datetime.fromisoformat(f["date"].replace("Z", "+00:00")).date() - today).days <= 3 else None
        if s and s.get("referee"):
            referee = s["referee"]
            rf = refs.get(referee, {}).get("factor", 1.0)
        mk, expected, top, picks = predict(fits, timing, H, A, inj_cache[H], inj_cache[A], rf)
        g = fits["goals"]
        out_matches.append({
            "id": f["id"], "date": f["date"], "home": H, "away": A, "venue": f["venue"],
            "referee": referee, "referee_info": refs.get(referee) if referee else None,
            "expected": expected, "likely_score": top, "markets": mk, "picks": picks,
            "ratings": {t: {"att": round(float(np.exp(g["att"][t])), 2), "def": round(float(np.exp(g["def"][t])), 2)} for t in (H, A)},
            "form": {H: team_form(matches, H), A: team_form(matches, A)},
            "averages": {H: team_averages(matches, H, cur), A: team_averages(matches, A, cur)},
            "injuries": {H: inj_cache[H], A: inj_cache[A]},
            "h2h": h2h(matches, H, A),
        })
    data = {
        "updated": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "league": "Premier League", "season": f"20{cur[:2]}/{cur[2:]}",
        "model": {"xg_weight": XG_WEIGHT, "home_adv": round(float(np.exp(fits["goals"]["home"])), 3),
                  "goal_first_half_share": round(timing["first_half"], 3), "n_matches": len(matches),
                  "dispersion": {k: round(v["phi"], 2) for k, v in fits.items() if v}},
        "table": table(matches, cur),
        "matches": out_matches,
    }
    bt_path = OUT / "backtest.json"
    if "--backtest" in sys.argv:
        print("• Έλεγχος ακρίβειας (backtest)…")
        bt = backtest(matches)
        bt_path.write_text(json.dumps(bt, ensure_ascii=False, indent=1), "utf-8")
        print("  ", {k: v for k, v in bt.items() if k != "calibration"})
    if bt_path.exists():
        data["backtest"] = json.loads(bt_path.read_text("utf-8"))
    (OUT / "predictions.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    print(f"✓ {len(out_matches)} αγώνες → {OUT / 'predictions.json'}")


if __name__ == "__main__":
    main()
