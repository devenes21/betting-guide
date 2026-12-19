"""Δωρεάν δεδομένα μπάσκετ.

  * EuroLeague: επίσημο δημόσιο API (api-live.euroleague.net, live.euroleague.net)
      πρόγραμμα, σκορ ανά δεκάλεπτο, box score ομάδων και παικτών, διαιτητές
  * Ελληνική Basket League (GBL): επίσημο site ΕΣΑΚΕ (esake.gr)
      πρόγραμμα, σκορ ανά δεκάλεπτο, box score ομάδων και παικτών, διαιτητές
Όλα αποθηκεύονται στο cache/ ώστε κάθε αγώνας να κατεβαίνει μόνο μία φορά.
"""
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from .config import CACHE
from .fetch import _get

BCACHE = CACHE / "basket"

# ---------------------------------------------------------------- κοινά
STAT_MAP = {  # κοινή ονομασία στατιστικών ομάδας/παίκτη
    "pts": "Πόντοι", "reb": "Ριμπάουντ", "oreb": "Επιθ. ριμπάουντ", "ast": "Ασίστ", "fg3m": "Τρίποντα",
    "fg3a": "Προσπ. τριπόντων", "fg2m": "Δίποντα", "fg2a": "Προσπ. διπόντων", "ftm": "Βολές εύστοχες",
    "fta": "Βολές", "stl": "Κλεψίματα", "tov": "Λάθη", "blk": "Κοψίματα", "pf": "Φάουλ",
}


def _mins(s):
    if not s or s in ("DNP", "--:--:--"):
        return 0.0
    p = [int(x) for x in re.findall(r"\d+", s)]
    if len(p) == 3:          # 00:26:49
        return p[0] * 60 + p[1] + p[2] / 60
    if len(p) == 2:          # 26:49
        return p[0] + p[1] / 60
    return 0.0


def _load(path):
    return json.loads(path.read_text("utf-8")) if path.exists() else None


def _save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False), "utf-8")


# ---------------------------------------------------------------- EuroLeague
EL_API = "https://api-live.euroleague.net/v2/competitions/E/seasons/{s}/games"
EL_BOX = "https://live.euroleague.net/api/Boxscore"


EL_STATS = "https://api-live.euroleague.net/v3/competitions/E/seasons/{s}/games/{c}/stats"
BLOCKED = {"bel": False, "gbl": False}   # αν ο server πει «πολλά αιτήματα», σταματάμε για αυτή την εκτέλεση


def _el_box(season, code):
    path = BCACHE / f"bel_{season}_{code}.json"
    b = _load(path)
    if b and b.get("v") == 3:
        return b
    if BLOCKED["bel"]:
        return None
    import requests
    from .fetch import S
    try:
        r = S.get(EL_STATS.format(s=season, c=code), timeout=30)
    except requests.RequestException:
        return None
    if r.status_code == 429:
        BLOCKED["bel"] = True
        return None
    if r.status_code != 200:
        return None
    d = r.json()
    out = {"v": 3, "teams": {}, "players": [], "referees": None}
    for side, key in (("home", "local"), ("away", "road")):
        t = d.get(key, {}).get("total") or {}
        if not t.get("points"):
            return None
        g = lambda x, k: int(x.get(k) or 0)
        out["teams"][side] = {"pts": g(t, "points"), "fg2m": g(t, "fieldGoalsMade2"), "fg2a": g(t, "fieldGoalsAttempted2"),
                              "fg3m": g(t, "fieldGoalsMade3"), "fg3a": g(t, "fieldGoalsAttempted3"), "ftm": g(t, "freeThrowsMade"),
                              "fta": g(t, "freeThrowsAttempted"), "oreb": g(t, "offensiveRebounds"), "reb": g(t, "totalRebounds"),
                              "ast": g(t, "assistances"), "stl": g(t, "steals"), "tov": g(t, "turnovers"), "blk": g(t, "blocksFavour"),
                              "pf": g(t, "foulsCommited")}
        for p in d[key].get("players", []):
            st, per = p.get("stats") or {}, p["player"]["person"]
            if not st.get("timePlayed"):
                continue
            out["players"].append({"id": per["code"], "name": per["name"].title(), "side": side,
                                   "starter": bool(st.get("startFive")), "min": st["timePlayed"] / 60,
                                   "pts": g(st, "points"), "reb": g(st, "totalRebounds"), "oreb": g(st, "offensiveRebounds"),
                                   "ast": g(st, "assistances"), "fg3m": g(st, "fieldGoalsMade3"), "fg3a": g(st, "fieldGoalsAttempted3"),
                                   "stl": g(st, "steals"), "blk": g(st, "blocksFavour"), "tov": g(st, "turnovers"), "pf": g(st, "foulsCommited")})
    _save(path, out)
    return out


def euroleague(seasons=("E2024", "E2025", "E2026")):
    games = []
    for s in seasons:
        path = BCACHE / f"bel_games_{s}.json"
        cur = s == seasons[-1]
        data = None if cur else _load(path)
        if data is None:
            r = _get(EL_API.format(s=s))
            data = r.json()["data"] if r else (_load(path) or [])
            _save(path, data)
        for g in data:
            q = [[g["local"]["partials"].get(f"partials{i}"), g["road"]["partials"].get(f"partials{i}")] for i in range(1, 5)]
            games.append({
                "id": f"bel{s}_{g['gameCode']}", "code": g["gameCode"], "lg": "bel", "season": s,
                "date": g["utcDate"], "phase": g["phaseType"]["code"], "round": g.get("round"),
                "home": g["local"]["club"]["name"], "away": g["road"]["club"]["name"],
                "home_id": g["local"]["club"]["code"], "away_id": g["road"]["club"]["code"],
                "played": bool(g["played"]), "hs": g["local"]["score"] if g["played"] else None,
                "as": g["road"]["score"] if g["played"] else None, "q": q if g["played"] else None,
                "venue": (g.get("venue") or {}).get("name"),
            })
    done = [g for g in games if g["played"]]
    with ThreadPoolExecutor(3) as ex:
        boxes = list(ex.map(lambda g: _el_box(g["season"], g["code"]), done))
    for g, b in zip(done, boxes):
        g["box"] = b
    return games


# ---------------------------------------------------------------- Ελληνική Basket League (ΕΣΑΚΕ)
ESAKE = "https://www.esake.gr"
GBL_SEASONS = [("4820C134", "2024"), ("44B80BEB", "2025"), ("184645B9", "2026")]  # 24-25, 25-26, 26-27
MONTHS = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def _txt(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()


def _athens_to_utc(dt):
    """Ώρα Ελλάδας -> UTC (θερινή ώρα: τελευταία Κυριακή Μαρτίου – τελευταία Κυριακή Οκτωβρίου)."""
    def last_sunday(y, m):
        d = datetime(y, m + 1, 1) - timedelta(days=1) if m < 12 else datetime(y, 12, 31)
        return d - timedelta(days=(d.weekday() + 1) % 7)
    y = dt.year
    summer = last_sunday(y, 3).replace(hour=3) <= dt < last_sunday(y, 10).replace(hour=4)
    return (dt - timedelta(hours=3 if summer else 2)).replace(tzinfo=timezone.utc)


def _esake_page(url, cache_path=None):
    if cache_path and cache_path.exists():
        return cache_path.read_text("utf-8")
    if BLOCKED["gbl"]:
        return None
    import requests
    from .fetch import S
    r = None
    for i in range(3):          # το site είναι συχνά αργό: ξαναδοκιμάζουμε
        try:
            r = S.get(url, timeout=45)
            if r.status_code in (200, 429):
                break
        except requests.RequestException:
            r = None
        time.sleep(2 * (i + 1))
    if r is None:
        return None
    if r.status_code == 429:
        BLOCKED["gbl"] = True
        return None
    if r.status_code != 200:
        return None
    r.encoding = "utf-8"
    if cache_path:
        _save_text(cache_path, r.text)
    time.sleep(0.2)  # ευγένεια προς το site
    return r.text


def _save_text(path, t):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(t, "utf-8")


def _parse_round(t, champ, year, phase, series):
    games = []
    for blk in t.split('<div class="esake-program-game">')[1:]:
        m = re.search(r"idgame=([0-9A-F]+)", blk)
        when = re.search(r"clock\.svg[^>]*>\s*([A-Za-z]{3}) (\d+) ([A-Za-z]{3}) - (\d+):(\d+)", blk)
        i0 = blk.find("esake-program-game-final-score row equal")
        if not (m and when) or i0 < 0:
            continue
        seg = blk[i0:blk.find("esake-program-game-hidden-row", i0) if "esake-program-game-hidden-row" in blk[i0:] else i0 + 3000]
        cols = [re.search(r'class="col[^"]*text-%s">(.*?)</div>' % side, seg, re.S) for side in ("right", "center", "left")]
        if not all(cols):
            continue
        cols = [c.group(1) for c in cols]
        ids = re.findall(r"esaketeam/([0-9A-F]+)/", seg)
        names = [_txt(re.search(r"<span>(.*?)</span>", c, re.S).group(1).replace("<br/>", " ")) for c in (cols[0], cols[2])]
        score = re.findall(r"\d+", _txt(cols[1]))
        mon = MONTHS[when.group(3)]
        yy = int(year) + (1 if mon <= 7 else 0)
        dt = _athens_to_utc(datetime(yy, mon, int(when.group(2)), int(when.group(4)), int(when.group(5))))
        venue = re.search(r"pointer\.svg[^>]*>([^<]*)<", blk)
        q = re.findall(r"<tr><td>(\d+)</td><td>Q(\d)</td><td>(\d+)</td></tr>", blk)
        played = len(score) == 2
        games.append({
            "id": f"gbl{m.group(1)}", "code": m.group(1), "lg": "gbl", "season": year, "phase": phase, "round": series,
            "date": dt.isoformat().replace("+00:00", "Z"), "home": names[0], "away": names[1],
            "home_id": ids[0] if ids else names[0], "away_id": ids[1] if len(ids) > 1 else names[1],
            "played": played, "hs": int(score[0]) if played else None, "as": int(score[1]) if played else None,
            "q": [[int(a), int(b)] for a, n, b in q] if played and q else None,
            "venue": venue.group(1).strip() if venue else None,
        })
    return games


def _gbl_box(code):
    path = BCACHE / f"gbl_{code}.json"
    b = _load(path)
    if b:
        return b
    t = _esake_page(f"{ESAKE}/en/action/EsakegameView?idgame={code}&mode=3")
    if not t:
        return None
    ref = re.search(r"REFEREES</[^>]+>\s*<[^>]+>([^<]+)", t)
    tables = [tb for tb in re.findall(r"<table.*?</table>", t, re.S) if "2PM-A" in tb]
    if len(tables) != 2:
        return None
    out = {"teams": {}, "players": [], "referees": ref.group(1).strip() if ref else None}
    for side, tb in zip(("home", "away"), tables):
        for rw in re.findall(r"<tr.*?</tr>", tb, re.S):
            c = [_txt(x) for x in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", rw, re.S)]
            if len(c) < 17 or c[0] in ("PLAYER", "") or "BENCH" in c[0]:
                continue
            ma = lambda s: [int(x) for x in re.findall(r"\d+", s)] or [0, 0]
            f2, f3, ft = ma(c[2]), ma(c[3]), ma(c[4])
            row = {"pts": int(c[1]) if c[1].isdigit() else 0, "fg2m": f2[0], "fg2a": f2[-1], "fg3m": f3[0], "fg3a": f3[-1],
                   "ftm": ft[0], "fta": ft[-1], "reb": int(c[5] or 0), "oreb": int(c[7] or 0), "ast": int(c[8] or 0),
                   "blk": int(c[9] or 0), "pf": int(c[11] or 0), "stl": int(c[13] or 0), "tov": int(c[14] or 0)}
            if c[0] == "TOTAL":
                out["teams"][side] = row
            else:
                pid = re.search(r"idplayer=([0-9A-F]+)", rw)
                nm = re.sub(r"^#\S+\s*", "", c[0]).title()
                out["players"].append({"id": pid.group(1) if pid else nm, "name": nm, "side": side, "starter": False,
                                       "min": _mins(c[15]), **{k: row[k] for k in ("pts", "reb", "oreb", "ast", "fg3m", "fg3a", "stl", "blk", "tov", "pf")}})
    if len(out["teams"]) != 2:
        return None
    _save(path, out)
    return out


def greek_league():
    games = []
    for champ, year in GBL_SEASONS:
        cur = year == GBL_SEASONS[-1][1]
        for phase in ("00000001", "00000002"):
            def one(series, champ=champ, phase=phase, year=year, cur=cur):
                cp = BCACHE / "esake" / f"{champ}_{phase}_{series}.html"
                url = f"{ESAKE}/en/action/EsakeResults?idchampionship={champ}&idteam=&idseason={phase}&series={series}"
                if cur and cp.exists():   # τρέχουσα σεζόν: ξανακατεβάζουμε μόνο αγωνιστικές που δεν έχουν ολοκληρωθεί
                    t = cp.read_text("utf-8")
                    g = _parse_round(t, champ, year, phase, series) if re.search(rf">0*{series} (series|σειρά)<", t) else []
                    if g and all(x["played"] for x in g):
                        return g
                    old = t
                    t = _esake_page(url)          # νέα έκδοση· αν το site δεν απαντήσει, κρατάμε την παλιά
                    if t and re.search(r"esake-program-game", t):
                        _save_text(cp, t)
                    else:
                        t = old
                else:
                    t = _esake_page(url, cp)
                # μια σελίδα χωρίς έγκυρη αγωνιστική δείχνει την τρέχουσα – κρατάμε μόνο αν ταιριάζει ο αριθμός
                if not t or not re.search(rf">0*{series} (series|σειρά)<", t):
                    return []
                return _parse_round(t, champ, year, phase, series)
            with ThreadPoolExecutor(6) as ex:
                for g in ex.map(one, range(1, 37)):
                    games += g
    uniq = {g["id"]: g for g in games}
    games = sorted(uniq.values(), key=lambda g: g["date"])
    done = [g for g in games if g["played"]]
    with ThreadPoolExecutor(4) as ex:
        boxes = list(ex.map(lambda g: _gbl_box(g["code"]), done))
    for g, b in zip(done, boxes):
        g["box"] = b
    return games
