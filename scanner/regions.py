"""City-level location filters for region catalogs.

A region catalog keeps only postings located in a fixed list of cities. The
Silicon Valley catalog is five: San Francisco, San Jose, Menlo Park, Redwood
City and Sunnyvale, all in California.

Matching is strict in both directions, because a wrong inclusion puts a job
in front of someone under a false location:

- the city has to be named. "San Francisco Bay Area", "Bay Area", "Remote"
  and "California" do not say which city, so they do not match;
- a different city that merely contains the name does not match: "South San
  Francisco" is its own city, not San Francisco;
- the same name in another state or country does not match: "San Jose, Costa
  Rica", "Menlo Park, NJ", "Sunnyvale, TX";
- a posting that lists several places matches if any one place does.
"""

from __future__ import annotations

import re

_I = re.IGNORECASE

SILICON_VALLEY_CITIES = ("San Francisco", "San Jose", "Menlo Park", "Redwood City", "Sunnyvale")

# City -> pattern. Redwood Shores is a neighbourhood of Redwood City (it has
# no government of its own), so postings that name it are in Redwood City.
_CITY_PATTERNS = {
    "San Francisco": r"san\s+francisco|(?-i:\bSF\b)",
    "San Jose": r"san\s+jos[eé]",
    "Menlo Park": r"menlo\s+park",
    "Redwood City": r"redwood\s+(?:city|shores)",
    "Sunnyvale": r"sunnyvale",
}
# Names that contain a target city but are somewhere else.
_NOT_THE_CITY = re.compile(
    r"\b(?:south|north|east|west)\s+san\s+francisco\b"      # South San Francisco is a separate city
    r"|\bsan\s+francisco\s+(?:bay(?:\s+area)?|peninsula|de\s+\w+)\b"   # a region, or cities abroad
    r"|\bsan\s+jos[eé]\s+(?:del?|dos)\s+\w+"                 # San José del Cabo, dos Campos...
    r"|\bgreater\s+san\s+(?:francisco|jos[eé])\b",
    _I,
)
_STATE_CODES = (
    "AL AK AZ AR CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR "
    "PA RI SC SD TN TX UT VT VA WA WV WI WY DC"
).split()
_STATE_NAMES = (
    "alabama alaska arizona arkansas colorado connecticut delaware florida georgia hawaii idaho illinois indiana "
    "iowa kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana "
    "nebraska nevada|new\\s+hampshire|new\\s+jersey|new\\s+mexico|new\\s+york|north\\s+carolina|north\\s+dakota "
    "ohio oklahoma oregon pennsylvania|rhode\\s+island|south\\s+carolina|south\\s+dakota|tennessee texas utah "
    "vermont virginia washington|west\\s+virginia|wisconsin wyoming"
).replace(" ", "|")
# Another state named next to the city means it is that state's city.
_OTHER_STATE = re.compile(
    rf"(?-i:(?<![A-Za-z])(?:{'|'.join(_STATE_CODES)})(?![A-Za-z]))|\b(?:{_STATE_NAMES})\b", _I
)
_FOREIGN = re.compile(
    r"\b(?:costa\s+rica|mexico|m[eé]xico|philippines|argentina|uruguay|colombia|brazil|brasil|spain|espa[nñ]a|"
    r"guatemala|peru|chile|bolivia|ecuador|venezuela|dominican\s+republic|puerto\s+rico|canada|india)\b",
    _I,
)
# Separators between the places of a multi-location posting.
_PLACE_SPLIT = re.compile(r"\s*(?:;|·|\||\n|\s+(?:or|and|&)\s+)\s*", _I)


def _place_cities(place: str, patterns: dict[str, str]) -> set[str]:
    if _FOREIGN.search(place):
        return set()
    # Judge the place with the false friends removed, so "San Francisco, CA
    # (South San Francisco office)" still counts for its first half.
    cleaned = _NOT_THE_CITY.sub(" ", place)
    found = {city for city, pattern in patterns.items() if re.search(rf"(?<![\w]){'(?:' + pattern + ')'}(?![\w])", cleaned, _I)}
    if not found:
        return set()
    # "Menlo Park, NJ": another state beside the name. California itself, the
    # city words and "US" are taken out first so they cannot count as one.
    rest = cleaned
    for pattern in patterns.values():
        rest = re.sub(pattern, " ", rest, flags=_I)
    rest = re.sub(r"\bcalifornia\b|(?-i:\bCA\b)|\bunited\s+states(?:\s+of\s+america)?\b|(?-i:\bUSA?\b)", " ", rest, flags=_I)
    return set() if _OTHER_STATE.search(rest) else found


def matched_cities(location: str | None, cities=SILICON_VALLEY_CITIES) -> list[str]:
    """Which of the region's cities this location names, in catalog order."""
    patterns = {city: _CITY_PATTERNS[city] for city in cities}
    found: set[str] = set()
    for place in _PLACE_SPLIT.split(str(location or "")):
        if place.strip():
            found |= _place_cities(place, patterns)
    return [city for city in cities if city in found]


def in_region(location: str | None, cities=SILICON_VALLEY_CITIES) -> bool:
    return bool(matched_cities(location, cities))
