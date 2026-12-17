"""Συλλογή δωρεάν δεδομένων.

Πηγές (όλες δωρεάν, χωρίς κλειδί):
  * football-data.co.uk : αποτελέσματα, ημίχρονο, xG (από 2026/27), σουτ, σουτ στόχο,
                          φάουλ, κόρνερ, κάρτες, διαιτητής
  * ESPN (δημόσιο API)  : οφσάιντ, κατοχή, πάσες, σέντρες, τάκλιν, αποκρούσεις,
                          λεπτά γκολ, επόμενοι αγώνες
  * Fantasy Premier League API : τραυματισμοί/τιμωρίες, xG/xA παικτών, λεπτά συμμετοχής
"""
import csv
import difflib
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import requests

from .config import CACHE, SEASONS, canon

ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports/soccer"
UA = {"User-Agent": "Mozilla/5.0 (betting-guide; personal use)"}
S = requests.Session()
S.headers.update(UA)


def _get(url, params=None, tries=3):
    for i in range(tries):
        try:
            r = S.get(url, params=params, timeout=30)
            if r.status_code == 200:
                return r
        except requests.RequestException:
            pass
        time.sleep(1.5 * (i + 1))
    return None


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- football-data
def football_data(code_fd):
    rows = []
    for code, _ in SEASONS:
        path = CACHE / f"fd_{code_fd}_{code}.csv"
        current = code == SEASONS[-1][0]
        if current or not path.exists():
            r = _get(f"https://www.football-data.co.uk/mmz4281/{code}/{code_fd}.csv")
            if r is not None:
                path.write_bytes(r.content)
        if not path.exists():
            continue
        text = path.read_bytes().decode("utf-8-sig", errors="replace")
        for x in csv.DictReader(io.StringIO(text)):
            if not x.get("HomeTeam") or x.get("FTHG") in (None, ""):
                continue
            d = x["Date"]
            fmt = "%d/%m/%Y" if len(d.split("/")[-1]) == 4 else "%d/%m/%y"
            rows.append({
                "season": code, "comp": None,
                "date": datetime.strptime(d, fmt).strftime("%Y-%m-%d"),
                "home": canon(x["HomeTeam"]), "away": canon(x["AwayTeam"]),
                "hg": int(x["FTHG"]), "ag": int(x["FTAG"]),
                "hthg": _f(x.get("HTHG")), "htag": _f(x.get("HTAG")),
                "hxg": _f(x.get("HxG")), "axg": _f(x.get("AxG")),
                "hs": _f(x.get("HS")), "as": _f(x.get("AS")),
                "hst": _f(x.get("HST")), "ast": _f(x.get("AST")),
                "hf": _f(x.get("HF")), "af": _f(x.get("AF")),
                "hc": _f(x.get("HC")), "ac": _f(x.get("AC")),
                "hy": _f(x.get("HY")), "ay": _f(x.get("AY")),
                "hr": _f(x.get("HR")), "ar": _f(x.get("AR")),
                "referee": (x.get("Referee") or "").strip(),
                # αποδόσεις κλεισίματος – μόνο για έλεγχο ακρίβειας (backtest)
                "odds_close": [_f(x.get("PSCH") or x.get("AvgCH")),
                               _f(x.get("PSCD") or x.get("AvgCD")),
                               _f(x.get("PSCA") or x.get("AvgCA"))],
            })
    return rows


# ---------------------------------------------------------------- ESPN
STAT_KEYS = {
    "offsides": "off", "possessionPct": "poss", "totalPasses": "pass",
    "accuratePasses": "apass", "totalCrosses": "cross", "totalTackles": "tack",
    "saves": "sav", "interceptions": "int", "totalLongBalls": "long",
    "blockedShots": "blk", "totalClearance": "clr",
    # τα παρακάτω χρειάζονται όπου δεν υπάρχει football-data (Ευρώπη)
    "totalShots": "s", "shotsOnTarget": "st", "wonCorners": "c", "foulsCommitted": "f",
    "yellowCards": "y", "redCards": "r",
}


def _trim_summary(d):
    out = {"teams": {}, "goals": [], "referee": None, "v": 2}
    for t in d.get("boxscore", {}).get("teams", []):
        side = t.get("homeAway")
        st = {}
        for s in t.get("statistics", []):
            if s["name"] in STAT_KEYS:
                st[STAT_KEYS[s["name"]]] = _f(s.get("displayValue"))
        out["teams"][side] = {"name": t["team"]["displayName"], "stats": st}
    names = {v["name"]: k for k, v in out["teams"].items()}
    for k in d.get("keyEvents", []):
        txt = (k.get("type", {}).get("text") or "")
        if not (txt.startswith("Goal") or txt in ("Penalty - Scored", "Own Goal")):
            continue
        clock = (k.get("clock", {}) or {}).get("displayValue", "") or ""
        try:
            minute = int(clock.split("'")[0])
        except ValueError:
            continue
        team = (k.get("team") or {}).get("displayName")
        out["goals"].append({"min": minute, "period": (k.get("period") or {}).get("number", 1),
                             "side": names.get(team)})
    for o in (d.get("gameInfo", {}) or {}).get("officials", []) or []:
        if (o.get("position", {}) or {}).get("name", "").lower().startswith("referee"):
            out["referee"] = o.get("displayName")
    return out


def summary(lg, eid, need_v2=False, store=True):
    path = CACHE / "espn" / f"{eid}.json"
    if path.exists() and store:
        t = json.loads(path.read_text("utf-8"))
        has_stats = any(v.get("stats") for v in t.get("teams", {}).values())
        if has_stats and (not need_v2 or t.get("v") == 2):
            return t
    r = _get(f"{ESPN_BASE}/{lg}/summary", {"event": eid})
    if r is None:
        return None
    t = _trim_summary(r.json())
    if store and any(v.get("stats") for v in t["teams"].values()):
        path.write_text(json.dumps(t), "utf-8")
    return t


def _event_brief(e, lg):
    c = e["competitions"][0]
    side = {x["homeAway"]: x for x in c["competitors"]}
    sea = e.get("season") or {}

    def sc(x):
        try:
            return int(float(x.get("score")))
        except (TypeError, ValueError):
            return None
    return {
        "id": e["id"], "date": e["date"], "lg": lg,
        "status": c["status"]["type"]["name"],
        "home": side["home"]["team"]["displayName"],
        "away": side["away"]["team"]["displayName"],
        "hg": sc(side["home"]), "ag": sc(side["away"]),
        "venue": (c.get("venue") or {}).get("fullName"),
        "season": sea.get("year"), "stage": sea.get("slug"),
        "neutral": bool(c.get("neutralSite")),
    }


def _index(lg):
    p = CACHE / f"espn_index_{lg}.json"
    return p, (json.loads(p.read_text("utf-8")) if p.exists() else {})


def espn_by_dates(lg, dates):
    """Αγώνες ESPN για συγκεκριμένες ημέρες (YYYY-MM-DD) – για ένωση με football-data."""
    (CACHE / "espn").mkdir(parents=True, exist_ok=True)
    p, index = _index(lg)
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def day(d):
        if d in index and d < today:
            return d, index[d]
        r = _get(f"{ESPN_BASE}/{lg}/scoreboard", {"dates": d.replace("-", "")})
        if r is None:
            return d, index.get(d, [])
        return d, [_event_brief(e, lg) for e in r.json().get("events", [])]

    with ThreadPoolExecutor(8) as ex:
        for d, evs in ex.map(day, sorted(set(dates))):
            index[d] = evs
    p.write_text(json.dumps(index), "utf-8")
    return index


def espn_by_months(lg, start="2024-07", months_ahead=2):
    """Όλοι οι αγώνες μιας διοργάνωσης ανά μήνα (για διοργανώσεις χωρίς football-data)."""
    (CACHE / "espn").mkdir(parents=True, exist_ok=True)
    p, index = _index(lg)
    now = datetime.now(timezone.utc)
    cur = now.strftime("%Y-%m")
    y, m = map(int, start.split("-"))
    months = []
    while True:
        k = f"{y:04d}-{m:02d}"
        months.append(k)
        ny, nm = (y + (m == 12), 1 if m == 12 else m + 1)
        y, m = ny, nm
        if (y - now.year) * 12 + (m - now.month) > months_ahead:
            break

    def month(k):
        if k in index and k < cur:
            return k, index[k]
        r = _get(f"{ESPN_BASE}/{lg}/scoreboard", {"dates": k.replace("-", ""), "limit": 500})
        if r is None:
            return k, index.get(k, [])
        return k, [_event_brief(e, lg) for e in r.json().get("events", [])]

    with ThreadPoolExecutor(6) as ex:
        for k, evs in ex.map(month, months):
            index[k] = evs
    p.write_text(json.dumps(index), "utf-8")
    return [e for evs in index.values() for e in evs]


def _sim(a, b):
    return difflib.SequenceMatcher(None, a.lower(), b.lower()).ratio()


def join_fd_espn(rows, lg):
    """Ενώνει γραμμές football-data με αγώνες ESPN (ίδια μέρα, ίδιες/παρόμοιες ομάδες) και
    μετονομάζει τις ομάδες στα ονόματα του ESPN."""
    index = espn_by_dates(lg, [r["date"] for r in rows])
    mapping = {}
    pairs = []
    for r in rows:
        best, bs = None, 0
        for e in index.get(r["date"], []):
            if e["status"] != "STATUS_FULL_TIME":
                continue
            sc = _sim(r["home"], e["home"]) + _sim(r["away"], e["away"])
            if r["home"] == e["home"]:
                sc += 1
            if sc > bs:
                best, bs = e, sc
        if best and bs >= 1.1:
            pairs.append((r, best))
            mapping[r["home"]] = best["home"]
            mapping[r["away"]] = best["away"]
    for r in rows:
        r["home"] = mapping.get(r["home"], r["home"])
        r["away"] = mapping.get(r["away"], r["away"])
    with ThreadPoolExecutor(8) as ex:
        sums = list(ex.map(lambda pe: summary(lg, pe[1]["id"]), pairs))
    for (r, e), s in zip(pairs, sums):
        if s:
            for side, pre in (("home", "h_"), ("away", "a_")):
                for k, v in s["teams"].get(side, {}).get("stats", {}).items():
                    if len(k) > 1 and k != "st":   # μόνο ό,τι δεν δίνει το football-data
                        r[pre + k] = v
            r["goals"] = s["goals"]
            if not r["referee"] and s.get("referee"):
                r["referee"] = s["referee"]
    return len(pairs)


def espn_matches(lg, prior=None):
    """Αγώνες μόνο από ESPN (Ευρώπη): αποτέλεσμα, ημίχρονο από λεπτά γκολ, στατιστικά."""
    evs = espn_by_months(lg)
    done = [e for e in evs if e["status"] == "STATUS_FULL_TIME" and e["hg"] is not None]
    with ThreadPoolExecutor(8) as ex:
        sums = list(ex.map(lambda e: summary(lg, e["id"], need_v2=True), done))
    rows = []
    for e, s in zip(done, sums):
        r = {"season": str(e["season"]), "comp": lg, "stage": e["stage"], "date": e["date"][:10],
             "home": e["home"], "away": e["away"], "hg": e["hg"], "ag": e["ag"], "neutral": e["neutral"],
             "hxg": None, "axg": None, "referee": (s or {}).get("referee") or "", "odds_close": [None] * 3,
             "goals": (s or {}).get("goals")}
        st = (s or {}).get("teams", {})
        for side, p1, p2 in (("home", "h", "h_"), ("away", "a", "a_")):
            x = st.get(side, {}).get("stats", {})
            r[p1 + "s"] = x.get("s")
            r[p1 + "st"] = x.get("st")
            r[p1 + "c"] = x.get("c")
            r[p1 + "f"] = x.get("f")
            r[p1 + "y"] = x.get("y")
            r[p1 + "r"] = x.get("r")
            for k, v in x.items():
                if len(k) > 1 and k != "st":
                    r[p2 + k] = v
        g = r["goals"] or []
        if s and len(g) == e["hg"] + e["ag"]:
            r["hthg"] = float(sum(1 for x in g if x["period"] == 1 and x["side"] == "home"))
            r["htag"] = float(sum(1 for x in g if x["period"] == 1 and x["side"] == "away"))
        else:
            r["hthg"] = r["htag"] = None
        rows.append(r)
    return rows, evs


def upcoming(evs, days_ahead):
    now = datetime.now(timezone.utc)
    out = []
    for b in evs:
        if b["status"] != "STATUS_SCHEDULED":
            continue
        dt = datetime.fromisoformat(b["date"].replace("Z", "+00:00"))
        if timedelta(0) <= dt - now <= timedelta(days=days_ahead):
            out.append(b)
    return sorted(out, key=lambda x: x["date"])


def fixtures(lg, days_ahead):
    """Επόμενοι αγώνες μιας διοργάνωσης (scoreboard ανά μήνα, τρέχων + επόμενοι)."""
    now = datetime.now(timezone.utc)
    evs = []
    seen = set()
    for i in range(0, days_ahead // 28 + 2):
        y, m = now.year + (now.month - 1 + i) // 12, (now.month - 1 + i) % 12 + 1
        r = _get(f"{ESPN_BASE}/{lg}/scoreboard", {"dates": f"{y:04d}{m:02d}", "limit": 500})
        if r is None:
            continue
        for e in r.json().get("events", []):
            try:
                b = _event_brief(e, lg)
            except (KeyError, IndexError):
                continue
            if b["id"] not in seen:
                seen.add(b["id"])
                evs.append(b)
    return upcoming(evs, days_ahead)


# ---------------------------------------------------------------- FPL
POS = {1: "ΤΦ", 2: "ΑΜ", 3: "ΜΕ", 4: "ΕΠ"}


def fpl_players():
    r = _get("https://fantasy.premierleague.com/api/bootstrap-static/")
    if r is None:
        p = CACHE / "fpl.json"
        return json.loads(p.read_text("utf-8")) if p.exists() else []
    d = r.json()
    teams = {t["id"]: canon(t["name"]) for t in d["teams"]}
    players = []
    for e in d["elements"]:
        players.append({
            "name": e["web_name"], "team": teams[e["team"]], "pos": POS.get(e["element_type"], "?"),
            "pos_id": e["element_type"], "status": e["status"],
            "chance": e["chance_of_playing_next_round"], "news": e["news"],
            "news_added": e.get("news_added"), "minutes": e["minutes"], "starts": e.get("starts", 0),
            "xg": _f(e.get("expected_goals")) or 0.0, "xa": _f(e.get("expected_assists")) or 0.0,
            "goals": e["goals_scored"], "assists": e["assists"],
            "yc": e.get("yellow_cards", 0), "rc": e.get("red_cards", 0),
        })
    (CACHE / "fpl.json").write_text(json.dumps(players), "utf-8")
    return players
