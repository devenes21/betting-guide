"""Ρυθμίσεις: πρωτάθλημα, σεζόν, αντιστοίχιση ονομάτων ομάδων, παράμετροι μοντέλου."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "cache"          # ακατέργαστα δεδομένα (δεν ανεβαίνουν στο web)
OUT = ROOT / "docs" / "data"    # ό,τι διαβάζει η εφαρμογή

LEAGUE_FD = "E0"                # football-data.co.uk κωδικός (Premier League)
LEAGUE_ESPN = "eng.1"
# Σεζόν: (κωδικός football-data, έτος ESPN). Η τελευταία είναι η τρέχουσα.
SEASONS = [("2425", 2024), ("2526", 2025), ("2627", 2026)]

# Κανονικό όνομα = displayName του ESPN
FD_NAMES = {
    "Man City": "Manchester City", "Man United": "Manchester United",
    "Nott'm Forest": "Nottingham Forest", "Newcastle": "Newcastle United",
    "Tottenham": "Tottenham Hotspur", "Brighton": "Brighton & Hove Albion",
    "Bournemouth": "AFC Bournemouth", "Leeds": "Leeds United",
    "West Ham": "West Ham United", "Wolves": "Wolverhampton Wanderers",
    "Hull": "Hull City", "Ipswich": "Ipswich Town", "Coventry": "Coventry City",
    "Leicester": "Leicester City", "Luton": "Luton Town",
    "Sheffield United": "Sheffield United", "Sheffield Weds": "Sheffield Wednesday",
    "West Brom": "West Bromwich Albion", "Norwich": "Norwich City",
    "Stoke": "Stoke City", "Swansea": "Swansea City", "Cardiff": "Cardiff City",
    "Middlesbrough": "Middlesbrough", "Watford": "Watford", "Burnley": "Burnley",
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
