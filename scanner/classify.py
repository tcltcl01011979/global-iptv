"""Категории, страны, фильтр 18+."""
import re

COUNTRIES = {
    "RU": "Russia", "UZ": "Uzbekistan", "KZ": "Kazakhstan", "BY": "Belarus", "UA": "Ukraine",
    "US": "USA", "GB": "UK", "DE": "Germany", "FR": "France", "IT": "Italy", "ES": "Spain",
    "TR": "Turkey", "CN": "China", "JP": "Japan", "KR": "SouthKorea", "IN": "India",
}
EUROPE = set("AD AL AT BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GR HR HU IE IS IT LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SK SM UA VA XK".split())
ASIA = set("AE AF AM AZ BD BH BN BT CN GE HK ID IL IN IQ IR JO JP KG KH KP KR KW KZ LA LB LK MM MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE".split())

CATEGORY_MAP = {
    "news": "News", "sports": "Sport", "movies": "Movies", "classic": "Movies", "series": "Series",
    "music": "Music", "kids": "Kids", "animation": "Kids", "documentary": "Documentary",
    "education": "Education", "science": "Education", "culture": "Education",
    "entertainment": "Entertainment", "comedy": "Entertainment",
}
NAME_RULES = [
    ("Football", r"football|futbol|футбол"),
    ("News", r"\bnews\b|новост|yangiliklar"),
    ("Sport", r"\bsports?\b|спорт"),
    ("Movies", r"\b(movies?|cinema|kino|film)\b|кино"),
    ("Music", r"\bmusic\b|музык"),
    ("Kids", r"\bkids\b|cartoon|детск|мульт"),
]
ADULT = re.compile(r"xxx|porn|adult|18\+|эротик|playboy|hustler|brazzers|redlight", re.I)


def is_adult(r):
    return r["nsfw"] or "xxx" in r["categories"] or bool(ADULT.search(r["name"] + " " + r["group"]))


def categories(r):
    found = [CATEGORY_MAP[c] for c in r["categories"] if c in CATEGORY_MAP]
    text = f'{r["name"]} {r["group"]}'
    found += [cat for cat, rx in NAME_RULES if re.search(rx, text, re.I)]
    if "Football" in found:
        found.append("Sport")
    if not found:
        found = ["Regional" if r["country"] else "International"]
    return list(dict.fromkeys(found))
