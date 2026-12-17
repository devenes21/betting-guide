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
            s = f"{line:+g}"
            # δίκαιη απόδοση με επιστροφή: (1-push)/win
            out.append({**_sel(g, f"{H} {s}", w), "fair": round((1 - pu) / w, 2),
                        **({"note": f"επιστροφή {100 * pu:.0f}%"} if pu > 1e-4 else {})})
            out.append({**_sel(g, f"{A} {-line:+g}", lo), "fair": round((1 - pu) / lo, 2),
                        **({"note": f"επιστροφή {100 * pu:.0f}%"} if pu > 1e-4 else {})})
    g = "Ευρωπαϊκό χάντικαπ"
    for k in (1, 2):
        out += [_sel(g, f"{H} -{k}", M[d > k].sum()), _sel(g, f"Ισοπ. (-{k})", M[d == k].sum()),
                _sel(g, f"{A} +{k}", M[d < k].sum())]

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
