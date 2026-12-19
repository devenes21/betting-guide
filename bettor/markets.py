"""Μετατροπή αναμενόμενων τιμών σε πιθανότητες για κάθε αγορά."""
import numpy as np
from scipy.stats import nbinom, norm, poisson

from .config import DC_RHO, MAX_GOALS


def score_matrix(lh, la, rho=DC_RHO, n=MAX_GOALS):
    ph = poisson.pmf(np.arange(n + 1), lh)
    pa = poisson.pmf(np.arange(n + 1), la)
    M = np.outer(ph, pa)
    # Dixon-Coles: διόρθωση για 0-0, 1-0, 0-1, 1-1
    M[0, 0] *= 1 - lh * la * rho
    M[0, 1] *= 1 + lh * rho
    M[1, 0] *= 1 + la * rho
    M[1, 1] *= 1 - rho
    return M / M.sum()


def _sel(group, name, p, note=None):
    p = float(min(max(p, 1e-6), 1 - 1e-6))
    d = {"group": group, "sel": name, "p": round(p, 4), "fair": round(1 / p, 2)}
    if note:
        d["note"] = note
    return d


def _ah(M, line):
    """Ασιατικό χάντικαπ για τον γηπεδούχο: επιστρέφει (κέρδος, επιστροφή)."""
    n = M.shape[0]
    diff = np.subtract.outer(np.arange(n), np.arange(n))
    adj = diff + line
    win = M[adj > 0].sum()
    push = M[np.isclose(adj, 0)].sum()
    return win, push


def goal_markets(lh, la, h1_home, h1_away, cdf, H, A):
    M = score_matrix(lh, la)
    n = M.shape[0]
    i, j = np.indices(M.shape)
    tot = i + j
    out = []
    p1, px, p2 = M[i > j].sum(), M[i == j].sum(), M[i < j].sum()
    g = "Τελικό αποτέλεσμα (1X2)"
    out += [_sel(g, f"1 ({H})", p1), _sel(g, "X", px), _sel(g, f"2 ({A})", p2)]
    g = "Διπλή ευκαιρία"
    out += [_sel(g, "1X", p1 + px), _sel(g, "X2", px + p2), _sel(g, "12", p1 + p2)]
    g = "Ισοπαλία όχι στοίχημα (DNB)"
    out += [_sel(g, f"1 ({H})", p1 / (p1 + p2)), _sel(g, f"2 ({A})", p2 / (p1 + p2))]

    g = "Over/Under γκολ"
    for L in (0.5, 1.5, 2.5, 3.5, 4.5, 5.5):
        po = M[tot > L].sum()
        out += [_sel(g, f"Over {L}", po), _sel(g, f"Under {L}", 1 - po)]

    g = "Goal/Goal (G/G)"
    bt = M[(i > 0) & (j > 0)].sum()
    out += [_sel(g, "G/G Ναι", bt), _sel(g, "G/G Όχι (NG)", 1 - bt),
            _sel(g, "G/G & Over 2.5", M[(i > 0) & (j > 0) & (tot > 2.5)].sum()),
            _sel(g, "G/G & 1", M[(i > 0) & (j > 0) & (i > j)].sum()),
            _sel(g, "G/G & 2", M[(i > 0) & (j > 0) & (i < j)].sum())]

    g = "Γκολ ομάδας"
    for team, axis, name in ((i, 0, H), (j, 1, A)):
        for L in (0.5, 1.5, 2.5):
            po = M[team > L].sum()
            out += [_sel(g, f"{name} Over {L}", po), _sel(g, f"{name} Under {L}", 1 - po)]
    g = "Καθαρή εστία / νίκη χωρίς παθητικό"
    out += [_sel(g, f"{H} καθαρή εστία", M[j == 0].sum()), _sel(g, f"{A} καθαρή εστία", M[i == 0].sum()),
            _sel(g, f"{H} νίκη χωρίς δεχθέν", M[(i > j) & (j == 0)].sum()),
            _sel(g, f"{A} νίκη χωρίς δεχθέν", M[(j > i) & (i == 0)].sum())]

    g = "Συνολικά γκολ (ακριβής αριθμός / εύρος)"
    for k in range(0, 5):
        out.append(_sel(g, f"Ακριβώς {k}", M[tot == k].sum()))
    out.append(_sel(g, "5+", M[tot >= 5].sum()))
    for a, b in ((1, 2), (1, 3), (2, 3), (2, 4), (3, 5)):
        out.append(_sel(g, f"{a}-{b} γκολ", M[(tot >= a) & (tot <= b)].sum()))
    g = "Μονά/Ζυγά γκολ"
    ev = M[tot % 2 == 0].sum()
    out += [_sel(g, "Ζυγά", ev), _sel(g, "Μονά", 1 - ev)]

    g = "Περιθώριο νίκης"
    d = i - j
    for k in (1, 2):
        out.append(_sel(g, f"{H} κατά {k}", M[d == k].sum()))
    out.append(_sel(g, f"{H} κατά 3+", M[d >= 3].sum()))
    for k in (1, 2):
        out.append(_sel(g, f"{A} κατά {k}", M[d == -k].sum()))
    out.append(_sel(g, f"{A} κατά 3+", M[d <= -3].sum()))

    g = "Ασιατικό χάντικαπ"
    for line in (-2.5, -1.5, -1.0, -0.5, 0.0, 0.5, 1.0, 1.5, 2.5):
        w, pu = _ah(M, line)
        lo = (1 - w - pu)
        if w > 0 and lo > 0:
            s = f"{line:+g}" if line else "0"
            # δίκαιη απόδοση με επιστροφή: (1-push)/win
            out.append({**_sel(g, f"{H} {s}", w), "fair": round((1 - pu) / w, 2),
                        **({"note": f"επιστροφή {100 * pu:.0f}%"} if pu > 1e-4 else {})})
            out.append({**_sel(g, f"{A} {-line:+g}" if line else f"{A} 0", lo), "fair": round((1 - pu) / lo, 2),
                        **({"note": f"επιστροφή {100 * pu:.0f}%"} if pu > 1e-4 else {})})
    g = "Ευρωπαϊκό χάντικαπ"
    for k in (1, 2):
        out += [_sel(g, f"{H} -{k}", M[d > k].sum()), _sel(g, f"Ισοπ. (-{k})", M[d == k].sum()),
                _sel(g, f"{A} +{k}", M[d < k].sum())]

    g = "Συνδυασμοί"
    for sel, cond in combo_conditions(H, A):
        out.append(_sel(g, sel, M[cond(i, j)].sum()))

    g = "Ακριβές σκορ"
    flat = sorted(((M[a, b], a, b) for a in range(7) for b in range(7)), reverse=True)[:12]
    out += [_sel(g, f"{a}-{b}", p) for p, a, b in flat]

    # ---- ημίχρονα: ανεξάρτητα Poisson ανά ημίχρονο
    l1h, l1a = lh * h1_home, la * h1_away
    l2h, l2a = lh - l1h, la - l1a
    m = 8
    H1 = np.outer(poisson.pmf(range(m), l1h), poisson.pmf(range(m), l1a))
    H2 = np.outer(poisson.pmf(range(m), l2h), poisson.pmf(range(m), l2a))
    a_, b_ = np.indices(H1.shape)
    g = "1ο ημίχρονο"
    out += [_sel(g, "1 ημιχρόνου", H1[a_ > b_].sum()), _sel(g, "X ημιχρόνου", H1[a_ == b_].sum()),
            _sel(g, "2 ημιχρόνου", H1[a_ < b_].sum())]
    for L in (0.5, 1.5, 2.5):
        po = H1[a_ + b_ > L].sum()
        out += [_sel(g, f"Over {L} ημιχρόνου", po), _sel(g, f"Under {L} ημιχρόνου", 1 - po)]
    out.append(_sel(g, "G/G 1ου ημιχρόνου", H1[(a_ > 0) & (b_ > 0)].sum()))
    g = "2ο ημίχρονο"
    out += [_sel(g, "1 2ου ημιχρόνου", H2[a_ > b_].sum()), _sel(g, "X 2ου ημιχρόνου", H2[a_ == b_].sum()),
            _sel(g, "2 2ου ημιχρόνου", H2[a_ < b_].sum())]
    for L in (0.5, 1.5, 2.5):
        po = H2[a_ + b_ > L].sum()
        out += [_sel(g, f"Over {L} 2ου ημιχρόνου", po), _sel(g, f"Under {L} 2ου ημιχρόνου", 1 - po)]
    t1 = poisson.pmf(range(m), l1h + l1a)
    t2 = poisson.pmf(range(m), l2h + l2a)
    T = np.outer(t1, t2)
    x_, y_ = np.indices(T.shape)
    g = "Ημίχρονο με τα περισσότερα γκολ"
    out += [_sel(g, "1ο", T[x_ > y_].sum()), _sel(g, "Ισοπαλία", T[x_ == y_].sum()), _sel(g, "2ο", T[x_ < y_].sum())]
    out.append(_sel("Γκολ και στα δύο ημίχρονα", "Ναι", (1 - t1[0]) * (1 - t2[0])))

    g = "Ημίχρονο/Τελικό"
    lab = {1: "1", 0: "X", -1: "2"}
    res = {}
    for x in range(m):
        for y in range(m):
            p_h1 = H1[x, y]
            if p_h1 < 1e-7:
                continue
            for u in range(m):
                for v in range(m):
                    p = p_h1 * H2[u, v]
                    k = (lab[np.sign(x - y)], lab[np.sign(x + u - y - v)])
                    res[k] = res.get(k, 0) + p
    for k in sorted(res, key=lambda k: -res[k]):
        out.append(_sel(g, f"{k[0]}/{k[1]}", res[k]))

    # ---- χρονισμός γκολ
    lt = lh + la
    g = "Γκολ πριν από το λεπτό"
    for t in (10, 15, 20, 25, 30, 35):
        p = 1 - np.exp(-lt * cdf[t])
        out += [_sel(g, f"Γκολ έως το {t}'", p), _sel(g, f"Χωρίς γκολ έως το {t}'", 1 - p)]
    g = "Γκολ στο τέλος"
    for t in (75, 80):
        out.append(_sel(g, f"Γκολ μετά το {t}'", 1 - np.exp(-lt * (1 - cdf[t]))))
    g = "Πρώτο γκολ"
    p0 = M[0, 0]
    out += [_sel(g, f"{H} σκοράρει πρώτη", lh / lt * (1 - p0)), _sel(g, f"{A} σκοράρει πρώτη", la / lt * (1 - p0)),
            _sel(g, "Κανένα γκολ", p0)]
    return out, M


# ---------------------------------------------------------------- στατιστικές αγορές
def _dist(mean, phi, k):
    if phi <= 1.05:
        return poisson.pmf(k, mean)
    nn = mean / (phi - 1)
    return nbinom.pmf(k, nn, nn / (nn + mean))


def stat_markets(name, mh, ma, phi, H, A, lines_around=2):
    """Αγορές για κόρνερ, κάρτες, σουτ κλπ με αρνητική διωνυμική κατανομή."""
    out = []
    K = np.arange(0, int(max(mh, ma) * 4 + 30))
    dh, da = _dist(mh, phi, K), _dist(ma, phi, K)
    dt = np.convolve(dh, da)[: len(K) * 2]
    tk = np.arange(len(dt))
    g = f"{name} – σύνολο"
    base = np.floor(mh + ma)
    for L in np.arange(base - lines_around, base + lines_around + 1) + 0.5:
        if L <= 0:
            continue
        po = dt[tk > L].sum()
        out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
    for team, m, d in ((H, mh, dh), (A, ma, da)):
        g = f"{name} – {team}"
        b = np.floor(m)
        for L in np.arange(max(b - 1, 0), b + 2) + 0.5:
            po = d[K > L].sum()
            out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
    J = np.outer(dh, da)
    a, b = np.indices(J.shape)
    g = f"{name} – ποιος θα έχει περισσότερα"
    out += [_sel(g, H, J[a > b].sum()), _sel(g, "Ίσα", J[a == b].sum()), _sel(g, A, J[a < b].sum())]
    return out


def normal_markets(name, mh, ma, sd_team, H, A, step):
    out = []
    tot, sd = mh + ma, sd_team * np.sqrt(2)
    g = f"{name} – σύνολο"
    base = round(tot / step) * step
    for L in (base - step, base, base + step):
        L = L + 0.5
        po = 1 - norm.cdf(L, tot, sd)
        out += [_sel(g, f"Over {L:g}", po), _sel(g, f"Under {L:g}", 1 - po)]
    return out


# ---------------------------------------------------------------- προτάσεις «τι να παίξω»
def combo_conditions(H, A):
    return [
        (f"1 & Over 1.5", lambda i, j: (i > j) & (i + j > 1.5)),
        (f"1 & Over 2.5", lambda i, j: (i > j) & (i + j > 2.5)),
        (f"1 & Under 3.5", lambda i, j: (i > j) & (i + j < 3.5)),
        (f"2 & Over 1.5", lambda i, j: (j > i) & (i + j > 1.5)),
        (f"2 & Over 2.5", lambda i, j: (j > i) & (i + j > 2.5)),
        (f"1X & Under 3.5", lambda i, j: (i >= j) & (i + j < 3.5)),
        (f"X2 & Under 3.5", lambda i, j: (j >= i) & (i + j < 3.5)),
        (f"1X & Over 1.5", lambda i, j: (i >= j) & (i + j > 1.5)),
        (f"X2 & Over 1.5", lambda i, j: (j >= i) & (i + j > 1.5)),
        (f"X & Under 2.5", lambda i, j: (i == j) & (i + j < 2.5)),
    ]


def _candidates(H, A):
    """(ομάδα αγοράς, επιλογή, συνθήκη κέρδους, συνθήκη επιστροφής, οικογένεια, εξήγηση)."""
    W = lambda i, j: i > j
    c = [
        ("Τελικό αποτέλεσμα (1X2)", f"1 ({H})", W, None, "res", f"νίκη {H}"),
        ("Τελικό αποτέλεσμα (1X2)", f"2 ({A})", lambda i, j: j > i, None, "res", f"νίκη {A}"),
        ("Τελικό αποτέλεσμα (1X2)", "X", lambda i, j: i == j, None, "res", "ισοπαλία"),
        ("Διπλή ευκαιρία", "1X", lambda i, j: i >= j, None, "res", f"η {H} να μη χάσει"),
        ("Διπλή ευκαιρία", "X2", lambda i, j: j >= i, None, "res", f"η {A} να μη χάσει"),
        ("Ισοπαλία όχι στοίχημα (DNB)", f"1 ({H})", W, lambda i, j: i == j, "res", f"νίκη {H} – αν έρθει Χ παίρνεις τα λεφτά πίσω"),
        ("Ισοπαλία όχι στοίχημα (DNB)", f"2 ({A})", lambda i, j: j > i, lambda i, j: i == j, "res", f"νίκη {A} – αν έρθει Χ παίρνεις τα λεφτά πίσω"),
        ("Ευρωπαϊκό χάντικαπ", f"{H} -1", lambda i, j: i - j >= 2, None, "hcp", f"η {H} να κερδίσει με 2+ γκολ διαφορά"),
        ("Ευρωπαϊκό χάντικαπ", f"{H} -2", lambda i, j: i - j >= 3, None, "hcp", f"η {H} να κερδίσει με 3+ γκολ διαφορά"),
        ("Ευρωπαϊκό χάντικαπ", f"{A} +1", lambda i, j: i - j <= 0, None, "hcp", f"η {A} να μη χάσει (ξεκινά με +1)"),
        ("Ευρωπαϊκό χάντικαπ", f"{A} +2", lambda i, j: i - j <= 1, None, "hcp", f"η {A} να μη χάσει με 2+ γκολ διαφορά"),
        ("Ευρωπαϊκό χάντικαπ", f"{A} -1", lambda i, j: j - i >= 2, None, "hcp", f"η {A} να κερδίσει με 2+ γκολ διαφορά"),
        ("Ασιατικό χάντικαπ", f"{H} -1", lambda i, j: i - j >= 2, lambda i, j: i - j == 1, "hcp", f"νίκη {H} με 2+ = κέρδος, με 1 γκολ = επιστροφή"),
        ("Ασιατικό χάντικαπ", f"{A} -1", lambda i, j: j - i >= 2, lambda i, j: j - i == 1, "hcp", f"νίκη {A} με 2+ = κέρδος, με 1 γκολ = επιστροφή"),
        ("Ασιατικό χάντικαπ", f"{A} +1", lambda i, j: j >= i, lambda i, j: i - j == 1, "hcp", f"{A} νίκη/ισοπαλία = κέρδος, ήττα με 1 = επιστροφή"),
        ("Ασιατικό χάντικαπ", f"{H} +1", lambda i, j: i >= j, lambda i, j: j - i == 1, "hcp", f"{H} νίκη/ισοπαλία = κέρδος, ήττα με 1 = επιστροφή"),
    ]
    for L in (1.5, 2.5, 3.5):
        c.append(("Over/Under γκολ", f"Over {L}", lambda i, j, L=L: i + j > L, None, "goals", f"{int(L + .5)}+ γκολ στο ματς"))
        c.append(("Over/Under γκολ", f"Under {L}", lambda i, j, L=L: i + j < L, None, "goals", f"έως {int(L - .5)} γκολ στο ματς"))
    c += [
        ("Goal/Goal (G/G)", "G/G Ναι", lambda i, j: (i > 0) & (j > 0), None, "btts", "να σκοράρουν και οι δύο"),
        ("Goal/Goal (G/G)", "G/G Όχι (NG)", lambda i, j: (i == 0) | (j == 0), None, "btts", "τουλάχιστον μία ομάδα να μη σκοράρει"),
        ("Goal/Goal (G/G)", "G/G & Over 2.5", lambda i, j: (i > 0) & (j > 0) & (i + j > 2), None, "btts", "G/G με 3+ γκολ"),
        ("Γκολ ομάδας", f"{H} Over 1.5", lambda i, j: i >= 2, None, "team", f"η {H} να βάλει 2+"),
        ("Γκολ ομάδας", f"{A} Over 1.5", lambda i, j: j >= 2, None, "team", f"η {A} να βάλει 2+"),
        ("Γκολ ομάδας", f"{H} Under 1.5", lambda i, j: i <= 1, None, "team", f"η {H} να βάλει έως 1"),
        ("Γκολ ομάδας", f"{A} Under 1.5", lambda i, j: j <= 1, None, "team", f"η {A} να βάλει έως 1"),
        ("Γκολ ομάδας", f"{H} Over 0.5", lambda i, j: i >= 1, None, "team", f"η {H} να σκοράρει"),
        ("Γκολ ομάδας", f"{A} Over 0.5", lambda i, j: j >= 1, None, "team", f"η {A} να σκοράρει"),
        ("Καθαρή εστία / νίκη χωρίς παθητικό", f"{H} νίκη χωρίς δεχθέν", lambda i, j: (i > j) & (j == 0), None, "res2", f"νίκη {H} χωρίς να δεχτεί γκολ"),
        ("Καθαρή εστία / νίκη χωρίς παθητικό", f"{A} νίκη χωρίς δεχθέν", lambda i, j: (j > i) & (i == 0), None, "res2", f"νίκη {A} χωρίς να δεχτεί γκολ"),
    ]
    explain = {
        "1 & Over 1.5": f"νίκη {H} και 2+ γκολ στο ματς", "1 & Over 2.5": f"νίκη {H} και 3+ γκολ στο ματς",
        "1 & Under 3.5": f"νίκη {H} με έως 3 γκολ στο ματς", "2 & Over 1.5": f"νίκη {A} και 2+ γκολ στο ματς",
        "2 & Over 2.5": f"νίκη {A} και 3+ γκολ στο ματς", "1X & Under 3.5": f"η {H} να μη χάσει, έως 3 γκολ",
        "X2 & Under 3.5": f"η {A} να μη χάσει, έως 3 γκολ", "1X & Over 1.5": f"η {H} να μη χάσει, 2+ γκολ",
        "X2 & Over 1.5": f"η {A} να μη χάσει, 2+ γκολ", "X & Under 2.5": "ισοπαλία 0-0 ή 1-1",
    }
    for sel, cond in combo_conditions(H, A):
        c.append(("Συνδυασμοί", sel, cond, None, "combo", explain[sel]))
    return c


def _peff(M, win, push):
    i, j = np.indices(M.shape)
    w = M[win(i, j)].sum()
    pu = M[push(i, j)].sum() if push else 0.0
    return w / (1 - pu) if pu < 1 else 0.0


TIERS = [  # (κλειδί, τίτλος, ελάχ. πιθ., μέγ. πιθ., στόχος)
    ("safe", "Ασφαλής επιλογή", 0.66, 0.85, 0.74),
    ("main", "Βασική πρόταση", 0.48, 0.66, 0.56),
    ("risk", "Μεγαλύτερη απόδοση", 0.28, 0.48, 0.38),
]


def recommend(M, M_base, mk, H, A, expected, expected_base, phis=None):
    """Διαλέγει τι να παίξεις χωρίς αποδόσεις: σε κάθε «ζώνη» πιθανότητας προτιμά την επιλογή
    όπου αυτός ο αγώνας διαφέρει περισσότερο από έναν μέσο αγώνα του πρωταθλήματος
    (εκεί υπάρχει πληροφορία που μπορεί να μην έχει αποτυπωθεί πλήρως στις αποδόσεις)."""
    n = M.shape[0]
    flat = sorted(((M[a, b], a, b) for a in range(n) for b in range(n)), reverse=True)
    top = flat[:8]
    lookup = {(s["group"], s["sel"]): s for s in mk}
    cands = []
    for group, sel, win, push, fam, why in _candidates(H, A):
        s = lookup.get((group, sel))
        if not s:
            continue
        p_eff = _peff(M, win, push)
        base = _peff(M_base, win, push)
        cands.append({"group": group, "sel": sel, "p": s["p"], "p_eff": round(float(p_eff), 4), "fair": s["fair"],
                      "fam": fam, "why": why, "note": s.get("note"), "base": round(float(base), 4),
                      "covers": [f"{a}-{b}" for _, a, b in top if bool(win(a, b))]})
    picks, used = [], set()
    for key, title, lo, hi, target in TIERS:
        best, bs = None, -9
        for c in cands:
            if not (lo <= c["p_eff"] <= hi) or c["fam"] in used:
                continue
            score = (c["p_eff"] - c["base"]) - 0.5 * abs(c["p_eff"] - target)
            if score > bs:
                best, bs = c, score
        if best:
            used.add(best["fam"])
            pk = {**best, "tier": key, "title": title}
            other = {"Ασιατικό χάντικαπ": "Ευρωπαϊκό χάντικαπ", "Ευρωπαϊκό χάντικαπ": "Ασιατικό χάντικαπ"}.get(best["group"])
            alt = lookup.get((other, best["sel"])) if other else None
            if alt:
                pk["alt"] = {"group": alt["group"], "sel": alt["sel"], "p": alt["p"], "fair": alt["fair"], "note": alt.get("note")}
            picks.append(pk)
    # στατιστικές: η πλευρά (Over/Under) προς την οποία αποκλίνει ο αγώνας από τον μέσο όρο
    for name in ("Κόρνερ", "Κίτρινες κάρτες", "Σουτ στον στόχο"):
        if name not in expected:
            continue
        e, eb = sum(expected[name]), sum(expected_base[name])
        side = "Over" if e >= eb else "Under"
        opts = [s for s in mk if s["group"] == f"{name} – σύνολο" and s["sel"].startswith(side) and 0.55 <= s["p"] <= 0.8]
        if not opts:
            continue
        s = min(opts, key=lambda s: abs(s["p"] - 0.66))
        x = expected[name]
        L = float(s["sel"].split()[1])
        phi = (phis or {}).get(name, 1.0)
        K = np.arange(0, 80)
        bt = np.convolve(_dist(expected_base[name][0], phi, K), _dist(expected_base[name][1], phi, K))
        po = float(bt[np.arange(len(bt)) > L].sum())
        base = po if side == "Over" else 1 - po
        picks.append({"group": s["group"], "sel": s["sel"], "p": s["p"], "p_eff": s["p"], "fair": s["fair"],
                      "tier": "stat", "title": name, "covers": [], "base": round(base, 4),
                      "why": f"αναμένονται {e:.1f} ({H} {x[0]:.1f}, {A} {x[1]:.1f}) – μέσος αγώνας {eb:.1f}"})
    for pk in picks:
        # βαθμός για το «Top της ημέρας»: πόσο ξεχωρίζει ο αγώνας + πόσο σίγουρο είναι
        pk["score"] = round(float((pk["p_eff"] - pk["base"]) + 0.5 * (pk["p_eff"] - 0.6)), 4)
    # όλες οι επιλογές χωρίς «επιστροφή» (για κουπόνια): πιθανότητα αγώνα και μέσου αγώνα
    legs = [{"group": c["group"], "sel": c["sel"], "p": c["p_eff"], "fair": c["fair"], "base": c["base"], "why": c["why"]}
            for c in cands if abs(c["p"] - c["p_eff"]) < 1e-3 and 0.3 <= c["p_eff"] <= 0.9]
    legs += [{k: pk[k] for k in ("group", "sel", "p", "fair", "base", "why")} for pk in picks if pk["tier"] == "stat"]
    return {"top_scores": [{"score": f"{a}-{b}", "p": round(float(p), 4)} for p, a, b in top[:6]], "picks": picks, "legs": legs}
