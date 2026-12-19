"""Κατεβάζει δεδομένα, εκπαιδεύει τα μοντέλα (ποδόσφαιρο και μπάσκετ) και γράφει docs/data/*.json.

Χρήση:  python build.py            (κανονική ενημέρωση)
        python build.py --backtest (και έλεγχος ακρίβειας στο παρελθόν – πιο αργό)
"""
import json
import sys
from datetime import date, datetime, timedelta, timezone

import numpy as np

from bettor import fetch, markets, model
from bettor.config import CACHE, LEAGUES, MODELS, OUT, RIDGE, SEASONS, UEFA_PRIOR, XG_WEIGHT


def load_model_data(key, cfg, coef=None):
    """Όλοι οι ολοκληρωμένοι αγώνες ενός μοντέλου, σε κοινή μορφή."""
    if cfg["fd"]:
        rows = fetch.football_data(cfg["fd"])
        n = fetch.join_fd_espn(rows, cfg["espn"][0])
        print(f"  {key}: {len(rows)} αγώνες football-data, {n} ενώθηκαν με ESPN")
        cur = SEASONS[-1][0]
        for r in rows:
            r.setdefault("goals", None)
        prior = model.promoted_prior(rows, cur)
    else:
        rows = []
        for lg in cfg["espn"]:
            r, _ = fetch.espn_matches(lg)
            rows += r
        print(f"  {key}: {len(rows)} ευρωπαϊκοί αγώνες από ESPN")
        cur = str(SEASONS[-1][1])
        prior = model.uefa_prior(rows, UEFA_PRIOR)
    rows.sort(key=lambda r: r["date"])
    coef = model.add_xg_proxy(rows, coef, cfg.get("xg_weight"))
    return rows, cur, prior, coef


def fit_all(matches, ref_date, prior, ridge=RIDGE):
    fits = {"goals": model.fit_rates(matches, "h_gt", "a_gt", ref_date, prior, ridge=ridge)}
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
                    "comp": COMP_SHORT.get(m.get("comp") or m.get("_model"), ""),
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


COMP_SHORT = {"epl": "PL", "gre": "SL", "ger": "BL", "fra": "L1", "ita": "SA", "esp": "LL", "uefa.champions": "UCL", "uefa.europa": "UEL", "uefa.europa.conf": "UECL"}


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
    phis = {name: fits[k]["phi"] for k, (_, _, name) in model.STATS.items() if fits.get(k)}
    picks = markets.recommend(M, M_base, mk, H, A, expected, expected_base, phis)
    return mk, expected, f"{top[1]}-{top[2]}", picks


def backtest(matches, prior, ridge=RIDGE):
    """Walk-forward: για κάθε εβδομάδα εκπαιδεύει μόνο με προηγούμενα δεδομένα και προβλέπει."""
    last = date.fromisoformat(matches[-1]["date"])
    start = (last - timedelta(days=440)).isoformat()
    test = [m for m in matches if m["date"] >= start]
    weeks = sorted({(date.fromisoformat(m["date"]) - timedelta(days=date.fromisoformat(m["date"]).weekday())).isoformat()
                    for m in test})
    res = []
    for wk in weeks:
        end = (date.fromisoformat(wk) + timedelta(days=7)).isoformat()
        fit = model.fit_rates(matches, "h_gt", "a_gt", wk, prior, ridge=ridge)
        if not fit:
            continue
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
                res.append({"p": p, "o": o, "pb": pb, "po": M[i + j > 2.5].sum(), "over": m["hg"] + m["ag"] > 2.5,
                            "pbt": M[(i > 0) & (j > 0)].sum(), "bt": m["hg"] > 0 and m["ag"] > 0})
    mean = lambda arr: round(float(np.mean(arr)), 4) if len(arr) else None
    with_b = [r for r in res if r["pb"] is not None]
    rep = {
        "matches": len(res),
        "logloss_model": mean([-np.log(r["p"][r["o"]]) for r in res]),
        "logloss_model_vs": mean([-np.log(r["p"][r["o"]]) for r in with_b]),
        "logloss_bookmaker": mean([-np.log(r["pb"][r["o"]]) for r in with_b]),
        "logloss_uniform": round(float(np.log(3)), 4),
        "brier_over25": mean([(r["po"] - r["over"]) ** 2 for r in res]),
        "brier_btts": mean([(r["pbt"] - r["bt"]) ** 2 for r in res]),
    }
    cal = []
    allp = [(r["p"][k], r["o"] == k) for r in res for k in range(3)] + [(r["po"], r["over"]) for r in res]
    for lo in np.arange(0, 1, 0.1):
        b = [y for p, y in allp if lo <= p < lo + 0.1]
        if len(b) >= 20:
            cal.append({"range": f"{int(lo * 100)}-{int(lo * 100 + 10)}%", "n": len(b), "hit": round(100 * np.mean(b), 1)})
    rep["calibration"] = cal
    return rep


def team_counts(matches, ref):
    since = (date.fromisoformat(ref) - timedelta(days=400)).isoformat()
    c = {}
    for m in matches:
        if m["date"] >= since:
            for t in (m["home"], m["away"]):
                c[t] = c.get(t, 0) + 1
    return c


def main():
    CACHE.mkdir(exist_ok=True)
    (CACHE / "espn").mkdir(exist_ok=True)
    OUT.mkdir(parents=True, exist_ok=True)
    today = datetime.now(timezone.utc).date()
    ref = (today + timedelta(days=1)).isoformat()
    do_bt = "--backtest" in sys.argv
    print("• Δεδομένα αγώνων…")
    data, coef = {}, None
    for key in MODELS:   # η «uefa» τελευταία: χρησιμοποιεί τους συντελεστές xG της Premier League
        rows, cur, prior, c = load_model_data(key, MODELS[key], coef if key == "uefa" else None)
        if key == "epl":
            coef = c
        for r in rows:
            r["_model"] = key
        data[key] = (rows, cur, prior)
    all_rows = sorted((r for v in data.values() for r in v[0]), key=lambda r: r["date"])
    players = fetch.fpl_players()
    fpl_teams = {p["team"] for p in players}
    index = {"updated": datetime.now(timezone.utc).isoformat(timespec="minutes"), "leagues": [], "matches": []}
    for mkey, (rows, cur, prior) in data.items():
        print(f"• Μοντέλο {mkey}…")
        ridge = MODELS[mkey].get("ridge", RIDGE)
        fits = fit_all(rows, ref, prior, ridge)
        timing = model.goal_timing(rows)
        refs, _ = model.referee_factors(rows)
        counts = team_counts(rows, ref)
        bt_path = OUT / f"backtest_{mkey}.json"
        if do_bt or not bt_path.exists():
            bt = backtest(rows, prior, ridge)
            bt_path.write_text(json.dumps(bt, ensure_ascii=False, indent=1), "utf-8")
            print("   backtest:", {k: v for k, v in bt.items() if k != "calibration"})
        bt = json.loads(bt_path.read_text("utf-8")) if bt_path.exists() else None
        model_info = {"xg_weight": MODELS[mkey].get("xg_weight", XG_WEIGHT), "home_adv": round(float(np.exp(fits["goals"]["home"])), 3),
                      "goal_first_half_share": round(timing["first_half"], 3), "n_matches": len(rows),
                      "xg_real": sum(1 for r in rows if r.get("hxg_src") == "xg"),
                      "injuries": mkey == "epl"}
        for lkey, (lm, espn_code, lname, flag, days) in LEAGUES.items():
            if lm != mkey:
                continue
            fx = fetch.fixtures(espn_code, days)
            out = []
            inj_cache = {}
            for f in fx:
                H, A = f["home"], f["away"]
                for t in (H, A):
                    if t not in inj_cache:
                        inj_cache[t] = model.injury_impact(players, t, today)
                        inj_cache[t]["available"] = t in fpl_teams
                referee, rf = None, 1.0
                kick = datetime.fromisoformat(f["date"].replace("Z", "+00:00")).date()
                if (kick - today).days <= 3:
                    s = fetch.summary(espn_code, f["id"], store=False)
                    if s and s.get("referee"):
                        referee = s["referee"]
                        rf = refs.get(referee, {}).get("factor", 1.0)
                mk, expected, top, picks = predict(fits, timing, H, A, inj_cache[H], inj_cache[A], rf)
                legs = picks.pop("legs", [])
                g = fits["goals"]
                rel = min(counts.get(H, 0), counts.get(A, 0))
                full = {
                    "id": f["id"], "league": lkey, "date": f["date"], "home": H, "away": A, "venue": f["venue"],
                    "referee": referee, "referee_info": refs.get(referee) if referee else None,
                    "expected": expected, "likely_score": top, "markets": mk, "picks": picks, "data_n": rel,
                    "ratings": {t: {"att": round(float(np.exp(g["att"].get(t, 0))), 2),
                                    "def": round(float(np.exp(g["def"].get(t, 0))), 2)} for t in (H, A)},
                    "form": {H: team_form(all_rows, H), A: team_form(all_rows, A)},
                    "averages": {H: team_averages(rows, H, cur), A: team_averages(rows, A, cur)},
                    "injuries": {H: inj_cache[H], A: inj_cache[A]},
                    "h2h": h2h(all_rows, H, A),
                }
                out.append(full)
                p3 = [s["p"] for s in mk if s["group"].startswith("Τελικό")]
                index["matches"].append({
                    "id": f["id"], "league": lkey, "date": f["date"], "home": H, "away": A,
                    "p": p3, "xg": expected["Γκολ"], "likely_score": top, "data_n": rel,
                    "corners": round(sum(expected.get("Κόρνερ", [0, 0])), 1),
                    "cards": round(sum(expected.get("Κίτρινες κάρτες", [0, 0])), 1),
                    "o25": next(s["p"] for s in mk if s["sel"] == "Over 2.5" and s["group"] == "Over/Under γκολ"),
                    "btts": next(s["p"] for s in mk if s["sel"] == "G/G Ναι"),
                    "inj": len(inj_cache[H]["list"]) + len(inj_cache[A]["list"]), "_legs": legs,
                    "picks": [{k: v for k, v in pk.items() if k in ("tier", "title", "group", "sel", "p_eff", "fair", "base", "why", "score")}
                              for pk in picks["picks"]],
                })
            if mkey != "uefa":
                tab = table(rows, cur)
            else:
                tab = table([r for r in rows if r.get("comp") == espn_code and r.get("stage") == "league-phase"], cur)
            (OUT / f"{lkey}.json").write_text(json.dumps({
                "league": lkey, "name": lname, "season": cur, "model": model_info, "backtest": bt,
                "table": tab, "matches": out}, ensure_ascii=False, separators=(",", ":")), "utf-8")
            index["leagues"].append({"key": lkey, "name": lname, "flag": flag, "n": len(out)})
            print(f"  ✓ {lname}: {len(out)} αγώνες")
    print("• Μπάσκετ…")
    from bettor import basket_build
    basket_build.build(index, do_bt)
    index["matches"].sort(key=lambda m: m["date"])
    from bettor import coupons
    index["coupons"] = coupons.build(index)
    for m in index["matches"]:
        m.pop("_legs", None)
    (OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), "utf-8")
    for old in ("predictions.json", "backtest.json"):
        (OUT / old).unlink(missing_ok=True)
    print(f"✓ σύνολο {len(index['matches'])} αγώνες")


if __name__ == "__main__":
    main()
