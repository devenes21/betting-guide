"""Στατιστικά μοντέλα.

Για κάθε μέγεθος (γκολ/xG, σουτ, κόρνερ, κάρτες, οφσάιντ, ...) εκτιμάται ένα πολλαπλασιαστικό
μοντέλο τύπου Poisson με χρονική απόσβεση:

    E[τιμή γηπεδούχου] = exp(μ + έδρα + επίθεση_γηπ + άμυνα_φιλ)
    E[τιμή φιλοξενούμενου] = exp(μ + επίθεση_φιλ + άμυνα_γηπ)

Τα γκολ εκτιμώνται από μείγμα xG και πραγματικών γκολ (το xG είναι πιο σταθερός δείκτης ποιότητας).
"""
from datetime import date

import numpy as np
from scipy.optimize import minimize

from .config import HALF_LIFE_DAYS, RIDGE, XG_WEIGHT

# μέγεθος -> (κλειδί γηπεδούχου, κλειδί φιλοξενούμενου, ελληνική ονομασία)
STATS = {
    "shots": ("hs", "as", "Σουτ"),
    "sot": ("hst", "ast", "Σουτ στον στόχο"),
    "corners": ("hc", "ac", "Κόρνερ"),
    "fouls": ("hf", "af", "Φάουλ"),
    "yellow": ("hy", "ay", "Κίτρινες κάρτες"),
    "offsides": ("h_off", "a_off", "Οφσάιντ"),
    "passes": ("h_pass", "a_pass", "Πάσες"),
    "tackles": ("h_tack", "a_tack", "Τάκλιν"),
    "saves": ("h_sav", "a_sav", "Αποκρούσεις"),
    "crosses": ("h_cross", "a_cross", "Σέντρες"),
}


def _days(d1, d2):
    return (date.fromisoformat(d2) - date.fromisoformat(d1)).days


def fit_rates(matches, hkey, akey, ref_date, prior=None, half_life=HALF_LIFE_DAYS, ridge=RIDGE):
    rows = [m for m in matches if m.get(hkey) is not None and m.get(akey) is not None
            and m["date"] < ref_date]
    teams = sorted({m["home"] for m in rows} | {m["away"] for m in rows})
    if len(rows) < 30:
        return None
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    hi = np.array([ix[m["home"]] for m in rows])
    ai = np.array([ix[m["away"]] for m in rows])
    yh = np.array([m[hkey] for m in rows], float)
    ya = np.array([m[akey] for m in rows], float)
    w = np.array([0.5 ** (_days(m["date"], ref_date) / half_life) for m in rows])
    pa = np.zeros(n)
    pd = np.zeros(n)
    if prior:
        for t, (a0, d0) in prior.items():
            if t in ix:
                pa[ix[t]], pd[ix[t]] = a0, d0
    mu0 = np.log(max((np.average(yh, weights=w) + np.average(ya, weights=w)) / 2, 1e-3))

    def f(x):
        mu, h, att, dfn = x[0], x[1], x[2:2 + n], x[2 + n:]
        lh = np.exp(mu + h + att[hi] + dfn[ai])
        la = np.exp(mu + att[ai] + dfn[hi])
        loss = np.sum(w * (lh - yh * np.log(lh))) + np.sum(w * (la - ya * np.log(la)))
        loss += ridge * (np.sum((att - pa) ** 2) + np.sum((dfn - pd) ** 2))
        rh, ra = w * (lh - yh), w * (la - ya)
        g = np.zeros_like(x)
        g[0] = rh.sum() + ra.sum()
        g[1] = rh.sum()
        ga = np.bincount(hi, rh, n) + np.bincount(ai, ra, n) + 2 * ridge * (att - pa)
        gd = np.bincount(ai, rh, n) + np.bincount(hi, ra, n) + 2 * ridge * (dfn - pd)
        g[2:2 + n], g[2 + n:] = ga, gd
        return loss, g

    x0 = np.concatenate([[mu0, 0.1], pa, pd])
    res = minimize(f, x0, jac=True, method="L-BFGS-B")
    x = res.x
    mu, h = x[0], x[1]
    att = dict(zip(teams, x[2:2 + n]))
    dfn = dict(zip(teams, x[2 + n:]))
    # υπερδιασπορά (variance/mean) από τα κατάλοιπα
    lh = np.exp(mu + h + x[2:2 + n][hi] + x[2 + n:][ai])
    la = np.exp(mu + x[2:2 + n][ai] + x[2 + n:][hi])
    resid = np.concatenate([(yh - lh) ** 2 / lh, (ya - la) ** 2 / la])
    ww = np.concatenate([w, w])
    phi = float(max(np.average(resid, weights=ww), 0.5))
    return {"mu": float(mu), "home": float(h), "att": att, "def": dfn, "phi": phi,
            "n": len(rows), "teams": teams}


def expect(fit, home, away):
    a, d = fit["att"], fit["def"]
    lh = np.exp(fit["mu"] + fit["home"] + a.get(home, 0) + d.get(away, 0))
    la = np.exp(fit["mu"] + a.get(away, 0) + d.get(home, 0))
    return float(lh), float(la)


def add_xg_proxy(matches, coef=None, xg_weight=None):
    xw = XG_WEIGHT if xg_weight is None else xg_weight
    """Όπου λείπει xG (παλαιότερες σεζόν), το εκτιμά από σουτ/σουτ στον στόχο
    με γραμμική παλινδρόμηση στους αγώνες που έχουν πραγματικό xG."""
    X, y = [], []
    for m in matches:
        for s, st, xg in (("hs", "hst", "hxg"), ("as", "ast", "axg")):
            if m.get(xg) is not None and m.get(s) is not None:
                X.append([m[st], m[s] - m[st]])
                y.append(m[xg])
    if coef is None:
        coef = np.linalg.lstsq(np.array(X), np.array(y), rcond=None)[0] if len(X) > 50 else np.array([0.2, 0.07])
    coef = np.asarray(coef)
    for m in matches:
        for s, st, xg in (("hs", "hst", "hxg"), ("as", "ast", "axg")):
            m[xg + "_src"] = "xg" if m.get(xg) is not None else "proxy"
            if m.get(xg) is None and m.get(s) is not None:
                m[xg] = float(coef[0] * m[st] + coef[1] * (m[s] - m[st]))
        m["h_gt"] = xw * m["hxg"] + (1 - xw) * m["hg"] if m.get("hxg") is not None else m["hg"]
        m["a_gt"] = xw * m["axg"] + (1 - xw) * m["ag"] if m.get("axg") is not None else m["ag"]
    return [float(c) for c in coef]


def promoted_prior(matches, current_season):
    """Ομάδες χωρίς προηγούμενη σεζόν στην κατηγορία ξεκινούν πιο αδύναμες."""
    prev = {m["home"] for m in matches if m["season"] != current_season}
    cur = {m["home"] for m in matches if m["season"] == current_season}
    return {t: (-0.25, 0.25) for t in cur - prev}


def uefa_prior(matches, prior_by_comp):
    """Ευρώπη: αρχική δύναμη ανάλογα με την πιο πρόσφατη διοργάνωση που έπαιξε η ομάδα."""
    last = {}
    for m in sorted(matches, key=lambda m: m["date"]):
        for t in (m["home"], m["away"]):
            last[t] = m["comp"]
    return {t: prior_by_comp.get(c, (0, 0)) for t, c in last.items()}


# ---------------------------------------------------------------- χρονισμός γκολ
def goal_timing(matches, team_k=25):
    """Κατανομή γκολ ανά λεπτό. Επιστρέφει F(t)=ποσοστό γκολ μέχρι το λεπτό t και
    ποσοστό γκολ στο 1ο ημίχρονο ανά ομάδα (σκοραρισμένα/δεχόμενα, με συρρίκνωση)."""
    mins = []
    tf = {}
    for m in matches:
        for g in m.get("goals") or []:
            t = min(g["min"], 45) if g["period"] == 1 else max(46, min(g["min"], 90))
            mins.append(t)
            if g["side"] in ("home", "away"):
                sc = m["home"] if g["side"] == "home" else m["away"]
                cc = m["away"] if g["side"] == "home" else m["home"]
                for key in ((sc, "for"), (cc, "ag")):
                    a = tf.setdefault(key, [0, 0])
                    a[0] += g["period"] == 1
                    a[1] += 1
    mins = np.array(mins)
    cdf = [float(np.mean(mins <= t)) for t in range(0, 91)]
    s1 = cdf[45]
    team = {}
    for (t, k), (h1, tot) in tf.items():
        team.setdefault(t, {})[k] = (h1 + team_k * s1) / (tot + team_k)
    return {"cdf": cdf, "first_half": s1, "team": team, "n_goals": int(len(mins))}


# ---------------------------------------------------------------- διαιτητές
def referee_factors(matches, k=8):
    tot = [(m.get("hy") or 0) + (m.get("ay") or 0) for m in matches if m.get("hy") is not None]
    league = float(np.mean(tot))
    agg = {}
    for m in matches:
        if m.get("referee") and m.get("hy") is not None:
            a = agg.setdefault(m["referee"], [0, 0, 0.0])
            a[0] += 1
            a[1] += m["hy"] + m["ay"]
            a[2] += m["hf"] + m["af"] if m.get("hf") is not None else 0
    out = {}
    for r, (n, y, f) in agg.items():
        out[r] = {"n": n, "yellow_avg": y / n, "factor": ((y + k * league) / (n + k)) / league}
    return out, league


# ---------------------------------------------------------------- τραυματισμοί
def injury_impact(players, team, today):
    """Μείωση επιθετικής δύναμης ανάλογα με το μερίδιο xG+xA των απόντων
    και αύξηση δεχόμενων ανάλογα με τα λεπτά απόντων αμυντικών/τερματοφυλάκων.
    Απουσίες που ισχύουν πάνω από ~5 εβδομάδες μετράνε λιγότερο (το rating τις έχει ήδη ενσωματώσει)."""
    sq = [p for p in players if p["team"] == team]
    xgi_tot = sum(p["xg"] + p["xa"] for p in sq) or 1
    min_def = sum(p["minutes"] for p in sq if p["pos_id"] in (1, 2)) or 1
    out, att_loss, def_loss = [], 0.0, 0.0
    for p in sq:
        if p["status"] == "a" or p["status"] == "u":
            continue
        chance = p["chance"] if p["chance"] is not None else (0 if p["status"] in ("i", "s", "n") else 50)
        miss = 1 - chance / 100
        if miss <= 0:
            continue
        age = 0
        if p.get("news_added"):
            try:
                age = (today - date.fromisoformat(p["news_added"][:10])).days
            except ValueError:
                age = 0
        fresh = 1.0 if age <= 35 else 0.4
        a_share = (p["xg"] + p["xa"]) / xgi_tot
        d_share = p["minutes"] / min_def if p["pos_id"] in (1, 2) else 0
        att_loss += miss * fresh * a_share
        def_loss += miss * fresh * d_share
        out.append({"name": p["name"], "pos": p["pos"], "status": p["status"], "chance": p["chance"],
                    "news": p["news"], "minutes": p["minutes"], "starts": p["starts"],
                    "xgi": round(p["xg"] + p["xa"], 2), "goals": p["goals"], "assists": p["assists"],
                    "importance": round(100 * max(a_share, d_share * 0.5), 1)})
    out.sort(key=lambda x: (-x["importance"], -x["minutes"]))
    # ο αντικαταστάτης καλύπτει μέρος της απώλειας
    att_mult = max(0.75, 1 - 0.55 * att_loss)
    def_mult = min(1.2, 1 + 0.25 * def_loss)
    return {"list": out, "att_mult": round(att_mult, 3), "def_mult": round(def_mult, 3),
            "att_loss_pct": round(100 * att_loss, 1)}
