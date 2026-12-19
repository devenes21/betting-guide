"""Ρυθμίσεις: διοργανώσεις, σεζόν, παράμετροι μοντέλου."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"          # ακατέργαστα δεδομένα (δεν ανεβαίνουν στο web)
OUT = ROOT / "docs" / "data"    # ό,τι διαβάζει η εφαρμογή

# Σεζόν: (κωδικός football-data, έτος ESPN). Η τελευταία είναι η τρέχουσα.
SEASONS = [("2425", 2024), ("2526", 2025), ("2627", 2026)]

# Κάθε «μοντέλο» εκπαιδεύεται σε μια ομάδα διοργανώσεων. Οι ευρωπαϊκές εκπαιδεύονται μαζί,
# ώστε οι ομάδες να συγκρίνονται μεταξύ τους μέσω των αγώνων που έπαιξαν στην Ευρώπη.
MODELS = {
    "epl": {"fd": "E0", "espn": ["eng.1"]},
    "gre": {"fd": "G1", "espn": ["gre.1"], "ridge": 0.7, "xg_weight": 0.3},  # ρυθμισμένα με backtest
    "ger": {"fd": "D1", "espn": ["ger.1"]},
    "fra": {"fd": "F1", "espn": ["fra.1"]},
    "ita": {"fd": "I1", "espn": ["ita.1"]},
    "esp": {"fd": "SP1", "espn": ["esp.1"]},
    "uefa": {"fd": None, "espn": ["uefa.champions", "uefa.europa", "uefa.europa.conf"]},
}
LEAGUES = {  # διοργάνωση -> (μοντέλο, ESPN κωδικός, όνομα, σήμα, ημέρες μπροστά)
    "epl": ("epl", "eng.1", "Premier League", "🏴󠁧󠁢󠁥󠁮󠁧󠁿", 14),
    "gre": ("gre", "gre.1", "Super League", "🇬🇷", 14),
    "ger": ("ger", "ger.1", "Bundesliga", "🇩🇪", 14),
    "fra": ("fra", "fra.1", "Ligue 1", "🇫🇷", 14),
    "ita": ("ita", "ita.1", "Serie A", "🇮🇹", 14),
    "esp": ("esp", "esp.1", "La Liga", "🇪🇸", 14),
    "ucl": ("uefa", "uefa.champions", "Champions League", "⭐", 45),
    "uel": ("uefa", "uefa.europa", "Europa League", "🟠", 45),
    "uecl": ("uefa", "uefa.europa.conf", "Conference League", "🟢", 45),
}
# Αρχική εκτίμηση δύναμης ανά ευρωπαϊκή διοργάνωση (επίθεση, άμυνα σε λογαριθμική κλίμακα)
UEFA_PRIOR = {"uefa.champions": (0.2, -0.2), "uefa.europa": (0.0, 0.0), "uefa.europa.conf": (-0.2, 0.2)}

# football-data -> ESPN ονόματα (τα υπόλοιπα ταιριάζουν αυτόματα)
FD_NAMES = {
    "Man City": "Manchester City", "Man United": "Manchester United",
    "Nott'm Forest": "Nottingham Forest", "Newcastle": "Newcastle United",
    "Tottenham": "Tottenham Hotspur", "Brighton": "Brighton & Hove Albion",
    "Bournemouth": "AFC Bournemouth", "Leeds": "Leeds United",
    "West Ham": "West Ham United", "Wolves": "Wolverhampton Wanderers",
    "Hull": "Hull City", "Ipswich": "Ipswich Town", "Coventry": "Coventry City",
    "Leicester": "Leicester City", "Luton": "Luton Town",
    "Sheffield Weds": "Sheffield Wednesday", "West Brom": "West Bromwich Albion",
    "Norwich": "Norwich City", "Stoke": "Stoke City", "Swansea": "Swansea City",
    "Cardiff": "Cardiff City",
    "AEK": "AEK Athens", "Asteras Tripolis": "Asteras Tripoli", "Levadeiakos": "Levadiakos",
    "Olympiakos": "Olympiacos",
}
FPL_NAMES = {
    "Man City": "Manchester City", "Man Utd": "Manchester United",
    "Nott'm Forest": "Nottingham Forest", "Newcastle": "Newcastle United",
    "Spurs": "Tottenham Hotspur", "Brighton": "Brighton & Hove Albion",
    "Bournemouth": "AFC Bournemouth", "Leeds": "Leeds United",
    "West Ham": "West Ham United", "Wolves": "Wolverhampton Wanderers",
    "Leicester": "Leicester City", "Ipswich": "Ipswich Town",
}


def canon(name: str) -> str:
    return FD_NAMES.get(name) or FPL_NAMES.get(name) or name


# Μοντέλο
HALF_LIFE_DAYS = 150      # βάρος παλαιότερων αγώνων (χρονική απόσβεση)
XG_WEIGHT = 0.6           # πόσο μετράει το xG έναντι των πραγματικών γκολ
RIDGE = 2.0               # συρρίκνωση ratings προς τον μέσο όρο (αποφυγή υπερπροσαρμογής)
DC_RHO = -0.06            # διόρθωση Dixon-Coles για χαμηλά σκορ
MAX_GOALS = 10
