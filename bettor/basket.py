"""Μοντέλο μπάσκετ.

Πόντοι = ρυθμός (κατοχές αγώνα) × αποδοτικότητα (πόντοι ανά 100 κατοχές).
  κατοχές  = μ + ρυθμός_γηπ + ρυθμός_φιλ
  απόδοση  = μ + έδρα + επίθεση_ομάδας + άμυνα_αντιπάλου
Τα υπόλοιπα (ριμπάουντ, ασίστ, τρίποντα, κλεψίματα, κοψίματα, λάθη, φάουλ) με αντίστοιχο προσθετικό μοντέλο.
Όλα με χρονική απόσβεση (οι πρόσφατοι αγώνες μετράνε περισσότερο) και συρρίκνωση προς τον μέσο όρο.
Αβεβαιότητα: κανονική κατανομή με τυπικές αποκλίσεις που μετρήθηκαν στα πραγματικά αποτελέσματα.
"""
from datetime import date, timedelta

import numpy as np
from scipy.stats import norm

HALF_LIFE = 200
TEAM_STATS = {"reb": "Ριμπάουντ", "ast": "Ασίστ", "fg3m": "Τρίποντα", "stl": "Κλεψίματα", "blk": "Κοψίματα",
              "tov": "Λάθη", "pf": "Φάουλ", "fta": "Βολές (προσπάθειες)", "oreb": "Επιθ. ριμπάουντ"}
PLAYER_STATS = {"pts": "Πόντοι", "reb": "Ριμπάουντ", "ast": "Ασίστ", "fg3m": "Τρίποντα", "pra": "Π+Ρ+Α",
                "stl": "Κλεψίματα", "blk": "Κοψίματα"}


def _days(d1, d2):
    return (date.fromisoformat(d2[:10]) - date.fromisoformat(d1[:10])).days


def prepare(games):
    """Μετατρέπει αγώνες σε γραμμές με κλειδιά ομάδων και παράγωγα μεγέθη."""
    names = {}
    for g in sorted(games, key=lambda g: g["date"]):
        for side in ("home", "away"):
            names[f'{g["lg"]}:{g[side + "_id"]}'] = g[side]   # το πιο πρόσφατο όνομα (αλλάζουν οι χορηγοί)
    rows = []
    for g in games:
        g["hk"], g["ak"] = f'{g["lg"]}:{g["home_id"]}', f'{g["lg"]}:{g["away_id"]}'
        if not g["played"]:
            continue
        r = {"id": g["id"], "date": g["date"][:10], "season": g["season"], "home": g["hk"], "away": g["ak"],
             "hp": g["hs"], "ap": g["as"], "q": g.get("q")}
        b = g.get("box")
        if b and len(b.get("teams", {})) == 2:
            th, ta = b["teams"]["home"], b["teams"]["away"]
            pos = lambda t: t["fg2a"] + t["fg3a"] + 0.44 * t["fta"] - t["oreb"] + t["tov"]
            r["poss"] = (pos(th) + pos(ta)) / 2
            if r["poss"] > 40:
                r["h_eff"], r["a_eff"] = 100 * g["hs"] / r["poss"], 100 * g["as"] / r["poss"]
            for k in TEAM_STATS:
                r["h_" + k], r["a_" + k] = th.get(k), ta.get(k)
        rows.append(r)
    rows.sort(key=lambda r: r["date"])
    return rows, names


def fit_additive(rows, hk, ak, ref, home=True, ridge=3.0, half_life=HALF_LIFE, pair=False):
    """y_h = μ + έδρα + o[γηπ] + d[φιλ],  y_a = μ + o[φιλ] + d[γηπ]   (ή, με pair=True, y = μ + o[γηπ] + o[φιλ])."""
    rs = [r for r in rows if r.get(hk) is not None and (pair or r.get(ak) is not None) and r["date"] < ref]
    if len(rs) < 25:
        return None
    teams = sorted({r["home"] for r in rs} | {r["away"] for r in rs})
    ix = {t: i for i, t in enumerate(teams)}
    n = len(teams)
    X, y, w = [], [], []
    for r in rs:
        wt = 0.5 ** (_days(r["date"], ref) / half_life)
        if pair:
            x = np.zeros(1 + n)
            x[0] = 1
            x[1 + ix[r["home"]]] += 1
            x[1 + ix[r["away"]]] += 1
            X.append(x); y.append(r[hk]); w.append(wt)
            continue
        for val, o, d, h in ((r[hk], r["home"], r["away"], 1), (r[ak], r["away"], r["home"], 0)):
            x = np.zeros(2 + 2 * n)
            x[0], x[1] = 1, h if home else 0
            x[2 + ix[o]] = 1
            x[2 + n + ix[d]] = 1
            X.append(x); y.append(val); w.append(wt)
    X, y, w = np.array(X), np.array(y, float), np.array(w)
    sw = np.sqrt(w)
    k = X.shape[1]
    reg = np.sqrt(ridge) * np.eye(k)
    reg[0, 0] = 0
    if not pair:
        reg[1, 1] = 0
    A = np.vstack([X * sw[:, None], reg])
    b = np.concatenate([y * sw, np.zeros(k)])
    beta = np.linalg.lstsq(A, b, rcond=None)[0]
    res = y - X @ beta
    sd = float(np.sqrt(np.average(res ** 2, weights=w)))
    if pair:
        return {"mu": beta[0], "o": dict(zip(teams, beta[1:])), "sd": sd, "teams": teams, "n": len(rs)}
    return {"mu": beta[0], "home": beta[1] if home else 0.0, "o": dict(zip(teams, beta[2:2 + n])),
            "d": dict(zip(teams, beta[2 + n:])), "sd": sd, "teams": teams, "n": len(rs)}


def expect_add(f, H, A):
    if not f:
        return None, None
    if "d" not in f:
        return f["mu"] + f["o"].get(H, 0) + f["o"].get(A, 0), None
    eh = f["mu"] + f["home"] + f["o"].get(H, 0) + f["d"].get(A, 0)
    ea = f["mu"] + f["o"].get(A, 0) + f["d"].get(H, 0)
    return eh, ea


class Model:
    def __init__(self, rows, ref, ridge=3.0):
        self.ref = ref
        self.pace = fit_additive(rows, "poss", None, ref, pair=True, ridge=ridge)
        self.eff = fit_additive(rows, "h_eff", "a_eff", ref, ridge=ridge)
        self.pts = fit_additive(rows, "hp", "ap", ref, ridge=ridge)          # εφεδρικό: μόνο πόντοι
        self.stats = {k: fit_additive(rows, "h_" + k, "a_" + k, ref, ridge=ridge) for k in TEAM_STATS}
        self._residuals(rows)

    def points(self, H, A):
        known = lambda t: t == "__avg__" or t in self.eff["o"]
        if self.pace and self.eff and known(H) and known(A):
            p, _ = expect_add(self.pace, H, A)
            eh, ea = expect_add(self.eff, H, A)
            return p * eh / 100, p * ea / 100, p
        eh, ea = expect_add(self.pts, H, A)
        return eh, ea, None

    def _residuals(self, rows):
        rs = [r for r in rows if r["date"] < self.ref][-600:]
        dh, da, qt, qm, qshare = [], [], [], [], [[], [], [], []]
        for r in rs:
            eh, ea, _ = self.points(r["home"], r["away"])
            if eh is None:
                continue
            dh.append(r["hp"] - eh)
            da.append(r["ap"] - ea)
            if r.get("q") and len(r["q"]) == 4 and all(None not in x for x in r["q"]):
                reg_tot = sum(a + b for a, b in r["q"])
                for i, (a, b) in enumerate(r["q"]):
                    qshare[i].append((a + b) / max(reg_tot, 1))
        dh, da = np.array(dh), np.array(da)
        self.sd_h, self.sd_a = float(dh.std()), float(da.std())
        self.rho = float(np.corrcoef(dh, da)[0, 1])
        self.sd_margin = float(np.std(dh - da))
        self.sd_total = float(np.std(dh + da))
        self.qshare = [float(np.mean(x)) if x else 0.25 for x in qshare]
        s = sum(self.qshare)
        self.qshare = [x / s for x in self.qshare]
        # διασπορά ανά δεκάλεπτο (από τα πραγματικά δεκάλεπτα)
        qd, qt_ = [], []
        for r in rs:
            if r.get("q") and len(r["q"]) == 4 and all(None not in x for x in r["q"]):
                reg_h = sum(a for a, _ in r["q"]); reg_a = sum(b for _, b in r["q"])
                for i, (a, b) in enumerate(r["q"]):
                    qd.append((a - b) - self.qshare[i] * (reg_h - reg_a))
                    qt_.append((a + b) - self.qshare[i] * (reg_h + reg_a))
        within_m, within_t = (np.var(qd), np.var(qt_)) if qd else (40.0, 40.0)
        self.q_sd_margin = [float(np.sqrt(within_m + (sh * self.sd_margin) ** 2)) for sh in self.qshare]
        self.q_sd_total = [float(np.sqrt(within_t + (sh * self.sd_total) ** 2)) for sh in self.qshare]
        h1 = self.qshare[0] + self.qshare[1]
        self.h1_sd_margin = float(np.sqrt(2 * within_m + (h1 * self.sd_margin) ** 2))
        self.h1_sd_total = float(np.sqrt(2 * within_t + (h1 * self.sd_total) ** 2))


# ---------------------------------------------------------------- αγορές
def _sel(group, name, p, note=None):
    p = float(min(max(p, 1e-4), 1 - 1e-4))
    d = {"group": group, "sel": name, "p": round(p, 4), "fair": round(1 / p, 2)}
    if note:
        d["note"] = note
    return d


def p_over(mu, sd, line):
    return float(1 - norm.cdf(line, mu, sd))


def half_lines(center, span, step):
    c = np.floor(center) + 0.5
    return [float(c + k * step) for k in range(-span, span + 1)]


def game_markets(mh, ma, M, H, A, team_exp):
    """mh, ma: αναμενόμενοι πόντοι. M: Model (τυπικές αποκλίσεις, δεκάλεπτα)."""
    out = []
    mm, mt = mh - ma, mh + ma
    sm, st = M.sd_margin, M.sd_total
    p_tie = norm.cdf(0.5, mm, sm) - norm.cdf(-0.5, mm, sm)
    p_h = 1 - norm.cdf(0.5, mm, sm)
    g = "Νικητής αγώνα (με παράταση)"
    out += [_sel(g, f"1 ({H})", p_h + p_tie * (0.5 + 0.02 * np.sign(mm))), _sel(g, f"2 ({A})", 1 - p_h - p_tie * (0.5 + 0.02 * np.sign(mm)))]
    g = "Τελικό αποτέλεσμα κανονικής διάρκειας (1X2)"
    out += [_sel(g, f"1 ({H})", p_h), _sel(g, "X", p_tie), _sel(g, f"2 ({A})", 1 - p_h - p_tie)]
    g = "Χάντικαπ πόντων"
    for L in half_lines(mm, 4, 2):
        # «H −L» κερδίζει όταν διαφορά > L
        out.append(_sel(g, f"{H} {-L:+g}", p_over(mm, sm, L)))
        out.append(_sel(g, f"{A} {L:+g}", 1 - p_over(mm, sm, L)))
    g = "Over/Under πόντων"
    for L in half_lines(mt, 4, 3):
        po = p_over(mt, st, L)
        out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
    for team, mu, sd in ((H, mh, M.sd_h), (A, ma, M.sd_a)):
        g = f"Πόντοι ομάδας – {team}"
        for L in half_lines(mu, 2, 3):
            po = p_over(mu, sd, L)
            out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
    g = "Περιθώριο νίκης"
    bands = [(1, 5), (6, 10), (11, 15), (16, 20), (21, 99)]
    for team, sgn in ((H, 1), (A, -1)):
        for a, b in bands:
            lo, hi = (a - 0.5, b + 0.5) if sgn > 0 else (-b - 0.5, -a + 0.5)
            p = norm.cdf(hi, mm, sm) - norm.cdf(lo, mm, sm)
            out.append(_sel(g, f"{team} {a}-{b}" if b < 99 else f"{team} {a}+", p))
    # ημίχρονο
    h1 = M.qshare[0] + M.qshare[1]
    m1, t1 = h1 * mm, h1 * mt
    g = "1ο ημίχρονο"
    pt1 = norm.cdf(0.5, m1, M.h1_sd_margin) - norm.cdf(-0.5, m1, M.h1_sd_margin)
    ph1 = 1 - norm.cdf(0.5, m1, M.h1_sd_margin)
    out += [_sel(g, f"1 ημιχρόνου ({H})", ph1), _sel(g, "X ημιχρόνου", pt1), _sel(g, f"2 ημιχρόνου ({A})", 1 - ph1 - pt1)]
    for L in half_lines(m1, 2, 2):
        out += [_sel(g, f"{H} {-L:+g} ημιχρόνου", p_over(m1, M.h1_sd_margin, L)), _sel(g, f"{A} {L:+g} ημιχρόνου", 1 - p_over(m1, M.h1_sd_margin, L))]
    for L in half_lines(t1, 2, 2):
        po = p_over(t1, M.h1_sd_total, L)
        out += [_sel(g, f"Over {L:g} ημιχρόνου", po), _sel(g, f"Under {L:g} ημιχρόνου", 1 - po)]
    # δεκάλεπτα
    for i in range(4):
        g = f"{i + 1}ο δεκάλεπτο"
        qm, qt = M.qshare[i] * mm, M.qshare[i] * mt
        sdm, sdt = M.q_sd_margin[i], M.q_sd_total[i]
        ptq = norm.cdf(0.5, qm, sdm) - norm.cdf(-0.5, qm, sdm)
        phq = 1 - norm.cdf(0.5, qm, sdm)
        out += [_sel(g, f"1 ({H})", phq), _sel(g, "X", ptq), _sel(g, f"2 ({A})", 1 - phq - ptq)]
        out += [_sel(g, f"{H} {-L:+g}", p_over(qm, sdm, L)) for L in half_lines(qm, 1, 2)]
        for L in half_lines(qt, 1, 2):
            po = p_over(qt, sdt, L)
            out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
    # προσομοίωση για ημίχρονο/τελικό και ημίχρονο με τους περισσότερους πόντους
    rng = np.random.default_rng(7)
    N = 20000
    q = []
    for i in range(4):
        dm = rng.normal(M.qshare[i] * mm, M.q_sd_margin[i], N)
        dt = rng.normal(M.qshare[i] * mt, M.q_sd_total[i], N)
        q.append((np.round(dm), np.round(dt)))
    h1m = q[0][0] + q[1][0]
    ftm = h1m + q[2][0] + q[3][0]
    h1t, h2t = q[0][1] + q[1][1], q[2][1] + q[3][1]
    lab = lambda x: np.where(x > 0, "1", np.where(x < 0, "2", "X"))
    ftl = np.where(ftm == 0, np.where(rng.random(N) < 0.5, "1", "2"), lab(ftm))
    combo = np.char.add(np.char.add(lab(h1m), "/"), ftl)
    g = "Ημίχρονο/Τελικό"
    vals, cnt = np.unique(combo, return_counts=True)
    for v, c in sorted(zip(vals, cnt), key=lambda x: -x[1]):
        out.append(_sel(g, str(v), c / N))
    g = "Ημίχρονο με τους περισσότερους πόντους"
    out += [_sel(g, "1ο", np.mean(h1t > h2t)), _sel(g, "Ισοπαλία", np.mean(h1t == h2t)), _sel(g, "2ο", np.mean(h1t < h2t))]
    qt_all = np.stack([x[1] for x in q])
    best = np.argmax(qt_all + rng.random(qt_all.shape) * 0.01, axis=0)
    g = "Δεκάλεπτο με τους περισσότερους πόντους"
    out += [_sel(g, f"{i + 1}ο", np.mean(best == i)) for i in range(4)]
    # στατιστικά ομάδων
    for k, name in TEAM_STATS.items():
        if k not in team_exp:
            continue
        (eh, ea), sd = team_exp[k]
        g = f"{name} – σύνολο"
        for L in half_lines(eh + ea, 2, 2 if eh + ea > 15 else 1):
            if L <= 0:
                continue
            po = p_over(eh + ea, sd * np.sqrt(2), L)
            out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
        for team, mu in ((H, eh), (A, ea)):
            g = f"{name} – {team}"
            for L in half_lines(mu, 1, 1 if mu < 15 else 2):
                if L <= 0:
                    continue
                po = p_over(mu, sd, L)
                out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
        g = f"{name} – ποιος θα έχει περισσότερα"
        d = eh - ea
        pt = norm.cdf(0.5, d, sd * np.sqrt(2)) - norm.cdf(-0.5, d, sd * np.sqrt(2))
        ph = 1 - norm.cdf(0.5, d, sd * np.sqrt(2))
        out += [_sel(g, H, ph), _sel(g, "Ίσα", pt), _sel(g, A, 1 - ph - pt)]
    return out


# ---------------------------------------------------------------- παίκτες
def player_projections(games, team_key, opp_key, model, H_is_home, ref, team_exp, team_avg, n_recent=12):
    """Προβολή για κάθε παίκτη της ομάδας: λεπτά × ρυθμός ανά λεπτό, προσαρμοσμένα στον αντίπαλο."""
    tg = [g for g in games if g["played"] and g.get("box") and team_key in (g["hk"], g["ak"]) and g["date"][:10] < ref]
    tg = sorted(tg, key=lambda g: g["date"])[-n_recent:]
    if not tg:
        return []
    last2 = {g["id"] for g in tg[-2:]}
    per = {}
    for idx, g in enumerate(tg):
        side = "home" if g["hk"] == team_key else "away"
        w = 0.85 ** (len(tg) - 1 - idx)
        for p in g["box"]["players"]:
            if p["side"] != side:
                continue
            d = per.setdefault(p["id"], {"name": p["name"], "games": [], "last": None})
            d["games"].append((w, p, g["id"]))
            d["last"] = g["date"][:10]
    out = []
    # προσαρμογή αντιπάλου: αναμενόμενα στατιστικά ομάδας σε αυτόν τον αγώνα / μέσος όρος ομάδας
    adj = {k: (team_exp.get(k, team_avg.get(k)) / team_avg[k]) if team_avg.get(k) else 1.0 for k in ("pts", "reb", "ast", "fg3m", "stl", "blk")}
    for pid, d in per.items():
        gs = [(w, p) for w, p, _ in d["games"] if p["min"] > 0]
        if len(gs) < 2:
            continue
        W = sum(w for w, _ in gs)
        mins = sum(w * p["min"] for w, p in gs) / W
        if mins < 8:
            continue
        missed_recent = not any(gid in last2 for _, _, gid in d["games"])
        row = {"id": pid, "name": d["name"], "min": round(mins, 1), "gp": len(gs), "missing": missed_recent, "props": {}}
        for k in ("pts", "reb", "ast", "fg3m", "stl", "blk", "pra"):
            val = lambda p: p["pts"] + p["reb"] + p["ast"] if k == "pra" else p[k]
            rate = sum(w * val(p) for w, p in gs) / sum(w * p["min"] for w, p in gs)
            a = adj["pts"] if k == "pra" else adj.get(k, 1.0)
            mu = rate * mins * (1 + 0.6 * (a - 1))
            xs = np.array([val(p) for _, p in gs], float)
            sd = max(float(xs.std()) if len(xs) > 2 else 0, np.sqrt(max(mu, 0.3)), 0.8)
            avg = float(xs.mean())
            row["props"][k] = {"mu": round(mu, 2), "sd": round(sd, 2), "avg": round(avg, 1)}
        out.append(row)
    out.sort(key=lambda r: -r["min"])
    return out[:12]


def player_markets(players, team):
    out = []
    for p in players:
        if p["missing"]:
            continue
        for k, name in PLAYER_STATS.items():
            pr = p["props"].get(k)
            if not pr or pr["mu"] < (0.6 if k in ("stl", "blk", "fg3m") else 1.5):
                continue
            L = float(np.floor(pr["mu"]) + 0.5)
            po = p_over(pr["mu"], pr["sd"], L)
            g = f"Παίκτες – {name}"
            out += [_sel(g, f"{p['name']} ({team}) Over {L:g}", po), _sel(g, f"{p['name']} ({team}) Under {L:g}", 1 - po)]
    return out


# ---------------------------------------------------------------- προτάσεις
TIERS = [("safe", "Ασφαλής επιλογή", 0.66, 0.85, 0.74), ("main", "Βασική πρόταση", 0.52, 0.66, 0.58),
         ("risk", "Μεγαλύτερη απόδοση", 0.30, 0.50, 0.40)]


def recommend(mh, ma, base_h, base_a, M, H, A, team_exp, team_base, players):
    mm, mt = mh - ma, mh + ma
    bm, bt = base_h - base_a, base_h + base_a
    sm, st = M.sd_margin, M.sd_total
    c = []
    p_h = p_over(mm, sm, 0)
    c.append(("Νικητής αγώνα (με παράταση)", f"1 ({H})", p_h, p_over(bm, sm, 0), "res", f"νίκη {H}"))
    c.append(("Νικητής αγώνα (με παράταση)", f"2 ({A})", 1 - p_h, 1 - p_over(bm, sm, 0), "res", f"νίκη {A}"))
    for L in half_lines(mm, 4, 2):
        c.append(("Χάντικαπ πόντων", f"{H} {-L:+g}", p_over(mm, sm, L), p_over(bm, sm, L), "hcp",
                  f"η {H} να κερδίσει με {L + 0.5:g}+ πόντους" if L > 0 else f"η {H} να μη χάσει με {-L + 0.5:g}+ πόντους"))
        c.append(("Χάντικαπ πόντων", f"{A} {L:+g}", 1 - p_over(mm, sm, L), 1 - p_over(bm, sm, L), "hcp",
                  f"η {A} να μη χάσει με {L + 0.5:g}+ πόντους" if L > 0 else f"η {A} να κερδίσει με {-L + 0.5:g}+ πόντους"))
    for L in half_lines(mt, 4, 3):
        c.append(("Over/Under πόντων", f"Over {L:g}", p_over(mt, st, L), p_over(bt, st, L), "tot", f"{L + 0.5:g}+ πόντοι συνολικά"))
        c.append(("Over/Under πόντων", f"Under {L:g}", 1 - p_over(mt, st, L), 1 - p_over(bt, st, L), "tot", f"έως {L - 0.5:g} πόντοι συνολικά"))
    for team, mu, bmu, sd in ((H, mh, base_h, M.sd_h), (A, ma, base_a, M.sd_a)):
        for L in half_lines(mu, 2, 3):
            c.append((f"Πόντοι ομάδας – {team}", f"Over {L:g}", p_over(mu, sd, L), p_over(bmu, sd, L), "team", f"η {team} να φτάσει τους {L + 0.5:g}+"))
            c.append((f"Πόντοι ομάδας – {team}", f"Under {L:g}", 1 - p_over(mu, sd, L), 1 - p_over(bmu, sd, L), "team", f"η {team} να μείνει έως {L - 0.5:g}"))
    picks, used = [], set()
    for key, title, lo, hi, target in TIERS:
        best, bs = None, -9
        for group, sel, p, base, fam, why in c:
            if not (lo <= p <= hi) or fam in used:
                continue
            sc = (p - base) - 0.5 * abs(p - target)
            if sc > bs:
                best, bs = (group, sel, p, base, fam, why), sc
        if best:
            group, sel, p, base, fam, why = best
            used.add(fam)
            picks.append({"tier": key, "title": title, "group": group, "sel": sel, "p": round(p, 4), "p_eff": round(p, 4),
                          "fair": round(1 / p, 2), "base": round(base, 4), "why": why, "covers": []})
    # στατιστικό ομάδας: εκεί που ο αγώνας αποκλίνει περισσότερο από τον μέσο όρο
    bestst = None
    for k, name in TEAM_STATS.items():
        if k not in team_exp or k not in team_base or k in ("oreb", "fta", "pf"):
            continue
        (eh, ea), sd = team_exp[k]
        (bh, ba), _ = team_base[k]
        z = ((eh + ea) - (bh + ba)) / (sd * np.sqrt(2))
        if bestst is None or abs(z) > abs(bestst[0]):
            bestst = (z, k, name, eh + ea, bh + ba, sd * np.sqrt(2))
    if bestst:
        z, k, name, mu, bmu, sd = bestst
        side = "Over" if z > 0 else "Under"
        target = 0.64
        L = float(np.floor(mu + (norm.ppf(1 - target) * sd if side == "Over" else -norm.ppf(1 - target) * sd)) + 0.5)
        p = p_over(mu, sd, L) if side == "Over" else 1 - p_over(mu, sd, L)
        base = p_over(bmu, sd, L) if side == "Over" else 1 - p_over(bmu, sd, L)
        picks.append({"tier": "stat", "title": name, "group": f"{name} – σύνολο", "sel": f"{side} {L:g}", "p": round(p, 4),
                      "p_eff": round(p, 4), "fair": round(1 / p, 2), "base": round(base, 4), "covers": [], "custom": True,
                      "why": f"αναμένονται {mu:.1f} – μέσος αγώνας {bmu:.1f}"})
    # παίκτης: η μεγαλύτερη θετική απόκλιση προβολής από τον μέσο όρο του
    bestp = None
    for team, pl in players.items():
        for p in pl:
            if p["missing"] or p["gp"] < 4:
                continue
            for k in ("pts", "reb", "ast", "pra"):
                pr = p["props"][k]
                if pr["mu"] < 4:
                    continue
                z = (pr["mu"] - pr["avg"]) / pr["sd"]
                if bestp is None or z > bestp[0]:
                    bestp = (z, p, k, team)
    if bestp:
        z, p, k, team = bestp
        pr = p["props"][k]
        L = float(np.floor(pr["avg"] - 0.3 * pr["sd"]) + 0.5)
        pp = p_over(pr["mu"], pr["sd"], L)
        if 0.5 < pp < 0.9:
            picks.append({"tier": "stat", "title": f"Παίκτης – {PLAYER_STATS[k]}", "group": f"Παίκτες – {PLAYER_STATS[k]}",
                          "sel": f"{p['name']} ({team}) Over {L:g}", "p": round(pp, 4), "p_eff": round(pp, 4),
                          "fair": round(1 / pp, 2), "base": round(p_over(pr["avg"], pr["sd"], L), 4), "covers": [], "custom": True,
                          "why": f"προβολή {pr['mu']:.1f} (μ.ό. {pr['avg']:.1f}, {p['min']:.0f}′ ανά αγώνα) – ευνοϊκός αντίπαλος"})
    for pk in picks:
        pk["score"] = round(float((pk["p_eff"] - pk["base"]) * 0.6 + 0.5 * (pk["p_eff"] - 0.6)), 4)
    legs = [{"group": g, "sel": sel, "p": round(float(p), 4), "fair": round(1 / p, 2), "base": round(float(b), 4), "why": why}
            for g, sel, p, b, fam, why in c if 0.3 <= p <= 0.9]
    legs += [{k: pk[k] for k in ("group", "sel", "p", "fair", "base", "why")} for pk in picks if pk["tier"] == "stat" and not pk["group"].startswith("Παίκτες")]
    return picks, legs
