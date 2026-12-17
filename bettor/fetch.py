"""Συλλογή δωρεάν δεδομένων.

Πηγές (όλες δωρεάν, χωρίς κλειδί):
  * football-data.co.uk : αποτελέσματα, ημίχρονο, xG (από 2026/27), σουτ, σουτ στόχο,
                          φάουλ, κόρνερ, κάρτες, διαιτητής
  * ESPN (δημόσιο API)  : οφσάιντ, κατοχή, πάσες, σέντρες, τάκλιν, αποκρούσεις,
                          λεπτά γκολ, επόμενοι αγώνες
  * Fantasy Premier League API : τραυματισμοί/τιμωρίες, xG/xA παικτών, λεπτά συμμετοχής
"""
import csv
import io
import json
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import requests

from .config import CACHE, LEAGUE_ESPN, LEAGUE_FD, SEASONS, canon

ESPN = f"https://site.api.espn.com/apis/site/v2/sports/soccer/{LEAGUE_ESPN}"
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
def football_data():
    rows = []
    for code, _ in SEASONS:
        path = CACHE / f"fd_{code}.csv"
        current = code == SEASONS[-1][0]
        if current or not path.exists():
            r = _get(f"https://www.football-data.co.uk/mmz4281/{code}/{LEAGUE_FD}.csv")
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
                "season": code,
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
}


def _trim_summary(d):
    out = {"teams": {}, "goals": [], "referee": None}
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


def _summary(eid):
    path = CACHE / "espn" / f"{eid}.json"
    if path.exists():
        return json.loads(path.read_text("utf-8"))
    r = _get(f"{ESPN}/summary", {"event": eid})
    if r is None:
        return None
    t = _trim_summary(r.json())
    if t["teams"]:
        path.write_text(json.dumps(t), "utf-8")
    return t


def _event_brief(e):
    c = e["competitions"][0]
    side = {x["homeAway"]: x for x in c["competitors"]}
    return {
        "id": e["id"], "date": e["date"],
        "status": c["status"]["type"]["name"],
        "home": side["home"]["team"]["displayName"],
        "away": side["away"]["team"]["displayName"],
        "venue": (c.get("venue") or {}).get("fullName"),
    }


def espn_events(fd_rows):
    """Βρίσκει τα ESPN ids των αγώνων που έχουμε από football-data (μέσω ημερομηνιών)."""
    (CACHE / "espn").mkdir(parents=True, exist_ok=True)
    idx_path = CACHE / "espn_index.json"
    index = json.loads(idx_path.read_text("utf-8")) if idx_path.exists() else {}
    dates = sorted({r["date"] for r in fd_rows})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    def day(d):
        if d in index and d < today:
            return d, index[d]
        r = _get(f"{ESPN}/scoreboard", {"dates": d.replace("-", "")})
        if r is None:
            return d, index.get(d, [])
        return d, [_event_brief(e) for e in r.json().get("events", [])]

    with ThreadPoolExecutor(8) as ex:
        for d, evs in ex.map(day, dates):
            index[d] = evs
    idx_path.write_text(json.dumps(index), "utf-8")

    finished = [e for evs in index.values() for e in evs if e["status"] == "STATUS_FULL_TIME"]
    with ThreadPoolExecutor(8) as ex:
        sums = list(ex.map(lambda e: _summary(e["id"]), finished))
    detail = {}
    for e, s in zip(finished, sums):
        if s:
            detail[(e["date"][:10], e["home"])] = s
    return detail


def fixtures(days_ahead=14):
    """Επόμενοι αγώνες από τα προγράμματα όλων των ομάδων."""
    r = _get(f"{ESPN}/teams")
    teams = r.json()["sports"][0]["leagues"][0]["teams"] if r else []
    season = SEASONS[-1][1]
    out = {}
    now = datetime.now(timezone.utc)
    for t in teams:
        rr = _get(f"{ESPN}/teams/{t['team']['id']}/schedule", {"season": season, "fixture": "true"})
        if rr is None:
            continue
        for e in rr.json().get("events", []):
            try:
                b = _event_brief(e)
            except (KeyError, IndexError):
                continue
            dt = datetime.fromisoformat(b["date"].replace("Z", "+00:00"))
            if b["status"] == "STATUS_SCHEDULED" and 0 <= (dt - now).days <= days_ahead:
                out[b["id"]] = b
    return sorted(out.values(), key=lambda x: x["date"])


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
