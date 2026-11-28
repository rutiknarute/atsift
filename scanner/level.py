"""Entry, Mid or Senior: a job's level from its title and stated experience.

The boolean search only knows words. This reads what the posting actually
asks for, in this order:

1. A title that names the level outright wins: "Senior", "Staff", "Principal",
   "Lead", "Manager"... are Senior; "Intern", "New Grad", "Entry Level",
   "Early Career", "Junior", "Apprentice"... are Entry.
2. Otherwise the stated minimum experience decides: up to 1 year is Entry,
   2 to 4 years is Mid, 5 or more is Senior.
3. Otherwise a level number in the title: I is Entry, II and III are Mid,
   IV and above are Senior. "Associate" reads as Entry.
4. Otherwise the level is not stated, and says so. Nothing is guessed.

Every verdict carries the reason, so the card can show why.
"""

from __future__ import annotations

import re

LABELS = {"entry": "Entry", "mid": "Mid", "senior": "Senior", "unknown": "Level not stated"}
ENTRY_MAX_YEARS = 1
MID_MAX_YEARS = 4

_I = re.IGNORECASE
_SENIOR_TITLE = re.compile(
    r"(?<!\w)(?:senior|sr\.?|staff|principal|lead|manager|director|head\s+of|vp|vice\s+president|"
    r"architect|distinguished|fellow|chief|expert)(?!\w)",
    _I,
)
_ENTRY_TITLE = re.compile(
    r"(?<!\w)(?:intern(?:ship)?|co-?op|new\s+grad(?:uate)?|recent\s+grad(?:uate)?|graduate|entry[\s-]level|"
    r"early[\s-]career|early\s+talent|university\s+grad(?:uate)?|campus|junior|jr\.?|apprentice(?:ship)?|trainee)(?!\w)",
    _I,
)
# "Engineer II", "Developer 3", "Analyst IV": a number or numeral ending the
# role name, optionally before a comma or dash.
_NUMERAL = re.compile(r"(?<![\w.])(?:level\s+|l)?(i{1,3}|iv|v|vi|[1-6])(?=\s*(?:$|[,(\-–—:/]))", _I)
_NUMERAL_VALUE = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}
_ASSOCIATE = re.compile(r"(?<!\w)associate(?!\w)", _I)


def _verdict(key: str, reason: str) -> dict:
    return {"key": key, "label": LABELS[key], "reason": reason}


def _title_number(title: str) -> int | None:
    for match in _NUMERAL.finditer(title):
        token = match.group(1).lower()
        # A lone "i" or "v" is only a level right after a word: "Engineer I".
        before = title[: match.start()].rstrip()
        if not before or not before[-1].isalpha():
            continue
        return _NUMERAL_VALUE.get(token) or int(token)
    return None


def job_level(title: str | None, minimum_years=None) -> dict:
    """Return {"key", "label", "reason"} for one posting."""

    text = str(title or "").strip()
    senior = _SENIOR_TITLE.search(text)
    entry = _ENTRY_TITLE.search(text)

    # "Senior Associate" and "Lead, Early Career Programs" name both; the
    # senior word describes the job, the entry word usually its subject.
    if senior:
        return _verdict("senior", f"Title says “{senior.group(0).strip()}”")
    if entry:
        return _verdict("entry", f"Title says “{entry.group(0).strip()}”")

    try:
        years = float(minimum_years) if minimum_years is not None else None
    except (TypeError, ValueError):
        years = None

    if years is not None and years >= 0:
        shown = f"{years:g}+ year{'s' if years != 1 else ''}"
        if years <= ENTRY_MAX_YEARS:
            return _verdict("entry", f"Asks for {shown} of experience")
        if years <= MID_MAX_YEARS:
            return _verdict("mid", f"Asks for {shown} of experience")
        return _verdict("senior", f"Asks for {shown} of experience")

    number = _title_number(text)
    if number is not None:
        key = "entry" if number <= 1 else "mid" if number <= 3 else "senior"
        return _verdict(key, f"Title level {number}")

    if _ASSOCIATE.search(text):
        return _verdict("entry", "Title says “Associate”")

    return _verdict("unknown", "No level in the title and no experience requirement stated")
