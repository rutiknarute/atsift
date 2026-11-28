"""What a posting says about work authorization, in its own words.

Five verdicts, most disqualifying first:

    clearance_required     a US security clearance is required
    citizens_only          US citizenship (or a green card) is required
    no_sponsorship         the employer will not sponsor a visa
    sponsorship_available  the employer says it sponsors, or welcomes OPT/CPT
    not_mentioned          the posting says nothing either way

Every verdict except the last carries the sentence it was read from, so the
dashboard can show the evidence next to the badge. The text is judged one
clause at a time: "Not eligible for visa sponsorship" and "Eligible for
sponsorship" differ by a single word, and splitting first stops one sentence's
negation from colouring its neighbour.

Nothing is inferred. A posting that does not mention the subject is
"not_mentioned", never assumed friendly.
"""

from __future__ import annotations

import re

from scanner.text import strip_html

# Postings gloss the country mid-phrase: "a United States (U.S.) citizen".
_US = r"(?:u\.?\s?s\.?a?|united states)(?:\s*\([^)]{1,20}\))?"
_I = re.IGNORECASE

_CLEARANCE = tuple(re.compile(p, _I) for p in (
    r"\b(?:ts\s*/\s*sci|top[\s-]?secret|security|dod|d\.o\.d\.|public trust|secret|polygraph)\s+clearance\b",
    r"\bclearance\b[^.]{0,40}\b(?:required|active|obtain|maintain)\b",
    r"\b(?:active|obtain|maintain)\b[^.]{0,40}\bclearance\b",
    r"\bts\s*/\s*sci\b",
))
# "No clearance required" and "clearance is a plus" are not requirements.
_CLEARANCE_NOT_REQUIRED = re.compile(
    r"\bno\b[^.]{0,20}\bclearance\b|\bclearance\b[^.]{0,30}\b(?:not\s+required|a\s+plus|preferred|nice\s+to\s+have|bonus)\b"
    r"|\b(?:preferred|desired|plus|bonus)\b[^.]{0,40}\bclearance\b"
    # Company-wide boilerplate, not a requirement of this role.
    r"|\bclearance\b[^.]{0,40}\bmay\s+be\s+required\b|\bmay\s+(?:be\s+)?require\w*\b[^.]{0,40}\bclearance\b",
    _I,
)

_CITIZENSHIP = tuple(re.compile(p, _I) for p in (
    rf"\b{_US}\s+citizenship\b",
    rf"\bmust\s+be\s+(?:an?\s+)?{_US}\s+citizen\b",
    rf"\b{_US}\s+citizens?\s+only\b",
    rf"\brestricted\s+to\s+{_US}\s+citizens?\b",
    rf"\bbe\s+a\s+{_US}\s+citizen\b",
    r"\bcitizenship\s+(?:is\s+)?required\b",
    # ITAR as a condition of the job, not as a subject the candidate knows:
    # "ITAR requirements" yes, "experience applying ITAR/EAR" no.
    r"\bitar\b[^.]{0,60}\b(?:requirements?|restrict\w+|compliance\s+requires?|u\.?s\.?\s+persons?)\b"
    r"|\b(?:subject\s+to|required\s+(?:by|under)|due\s+to)\b[^.]{0,40}\bitar\b"
    r"|\bexport\s+control\w*\b[^.]{0,80}\b(?:u\.?s\.?\s+persons?|citizen)\b"
    r"|\bu\.?s\.?\s+persons?\s+(?:status\s+)?(?:is\s+)?required\b|\bmust\s+be\s+a\s+u\.?s\.?\s+person\b",
))
# A bare "US citizen" counts only as a requirement: with a requirement word
# in the same clause, or as a short bullet on its own ("US Citizen").
_BARE_CITIZEN = re.compile(rf"\b{_US}\s+citizens?\b", _I)
_REQUIREMENT_WORD = re.compile(
    r"\b(?:must|required?|requires|requirement|only|limited\s+to|restricted|need(?:s|ed)?\s+to\s+be|eligib\w+|mandatory)\b", _I
)
_WELCOMING = re.compile(r"\b(?:welcome|encourag\w+|open\s+to\s+all|including)\b", _I)


def _requires_citizenship(clause: str) -> bool:
    if _any(_CITIZENSHIP, clause):
        return True
    if not _BARE_CITIZEN.search(clause) or _WELCOMING.search(clause):
        return False
    return bool(_REQUIREMENT_WORD.search(clause)) or len(clause) <= 40


_RESIDENCY = tuple(re.compile(p, _I) for p in (
    r"\bgreen\s?card\b",
    r"\b(?:lawful\s+)?permanent\s+resident\b",
))
# "Must be a U.S. citizen or have valid work authorization" is not a
# citizenship requirement: the second branch is what an OPT candidate has.
_WORK_AUTH_ALTERNATIVE = re.compile(
    r"\bcitizen[^.]{0,80}\bor\b[^.]{0,80}"
    r"(?:valid\s+work\s+authorization|work\s+authorization|authorized\s+to\s+work|work\s+visa)",
    _I,
)
# Equal-opportunity boilerplate names citizenship without requiring it.
_EEO = re.compile(
    r"\b(?:without\s+regard\s+to|regardless\s+of|discriminat\w+|protected\s+(?:status|characteristic|class))\b", _I
)

_NO_SPONSORSHIP = tuple(re.compile(p, _I) for p in (
    r"\b(?:not|non-?|in)\s*eligible\s+for\b[^.]{0,60}\bsponsorship\b",
    r"\bineligible\s+for\b[^.]{0,60}\bsponsorship\b",
    r"\bunable\s+to\b[^.]{0,40}\bsponsor",
    r"\b(?:do(?:es)?\s+not|will\s+not|won'?t|cannot|can'?t|are\s+not\s+able\s+to|is\s+not\s+able\s+to)\b[^.]{0,40}\bsponsor",
    r"\bwithout\b[^.]{0,40}\bsponsorship\b",
    r"\bno\s+(?:current\s+or\s+future\s+)?(?:visa\s+|employment\s+|immigration\s+|work\s+)?sponsorship\b",
    r"\bnot\s+open\s+to\b[^.]{0,40}\bsponsorship\b",
    r"\bsponsorship\s+(?:is\s+|will\s+)?not\s+(?:be\s+)?(?:available|offered|provided|considered)\b",
    r"\bnot\s+(?:offer|provide|consider)\w*\b[^.]{0,40}\bsponsorship\b",
    r"(?-i:\b(?:OPT|CPT|H-?1B|F-?1)\b)[^.]{0,40}\bnot\s+(?:accepted|eligible|considered|supported)\b",
))
_SPONSORSHIP_AVAILABLE = tuple(re.compile(p, _I) for p in (
    r"\bsponsorship\s+(?:is\s+|may\s+be\s+)?(?:available|offered|provided|possible|considered)\b",
    r"\b(?:we|company|employer|\w+)\s+(?:will|can|do(?:es)?|may)\s+sponsor\b",
    r"\bwe\s+(?:also\s+|gladly\s+|regularly\s+)?sponsor\b",
    r"\b(?:will|able\s+to|happy\s+to|open\s+to)\s+(?:provide\s+|offer\s+)?(?:visa\s+)?sponsor\w*",
    r"\b(?:offers?|provides?|supports?)\b[^.]{0,30}\b(?:visa|h-?1b|immigration|work\s+authori[sz]ation)\s+sponsorship\b",
    r"\beligible\s+for\b[^.]{0,40}\bsponsorship\b",
    r"\b(?:h-?1b|visa)\s+sponsorship\s+(?:available|offered|provided|supported)\b",
    r"(?-i:\b(?:OPT|CPT|F-?1)\b)[^.]{0,40}\b(?:welcome|accepted|eligible|considered|encouraged|supported)\b",
    r"\b(?:accept|welcome|consider|support)s?\b[^.]{0,40}(?-i:\b(?:OPT|CPT|F-?1)\b)",
))

_NEGATION = re.compile(
    r"\b(?:not|no|never|unable|cannot|can'?t|won'?t|don'?t|doesn'?t|isn'?t|aren'?t|without|neither|nor|ineligible)\b", _I
)
# Sponsorship of events, brands and projects, not of people.
_OTHER_SPONSORSHIP = re.compile(
    r"\b(?:marketing|brand\w*|events?|sports?|activations?|executive\s+sponsor\w*|corporate\s+sponsor\w*|"
    r"sponsorship\s+(?:deals?|packages?|programs?|sales|revenue|partnerships?))\b",
    _I,
)
_HEDGE = re.compile(
    r"\b(?:for\s+)?(?:every|all)\s+(?:roles?|positions?|candidates?|cases?|applicants?)\b|\bin\s+(?:every|all)\s+cases?\b"
    r"|\b(?:cannot|can'?t|unable\s+to|not\s+able\s+to|do(?:es)?\s+not|don'?t)\s+guarantee\b|\bnot\s+(?:always|guaranteed)\b",
    _I,
)
# "Sponsor" in the immigration sense only: "C-suite-sponsored deals" and
# "executive sponsor" are not statements about visas.
_SPONSOR_WORD = re.compile(
    r"\bsponsorship\b"
    r"|\bsponsor\w*\b[^.]{0,40}\b(?:visas?|h-?1b|immigration|work\s+authori[sz]ation|employment\s+authori[sz]ation)\b"
    r"|\b(?:visas?|h-?1b|immigration|work\s+authori[sz]ation)\b[^.]{0,40}\bsponsor\w*"
    r"|(?-i:\b(?:OPT|CPT|H-?1B)\b)",
    _I,
)

LABELS = {
    "clearance_required": "Security clearance required",
    "citizens_only": "US citizens only",
    "no_sponsorship": "No sponsorship",
    "sponsorship_available": "Sponsorship available",
    "not_mentioned": "Sponsorship not mentioned",
}
# Verdicts that close the role to a candidate who needs sponsorship.
BLOCKING = frozenset({"clearance_required", "citizens_only", "no_sponsorship"})


def _clauses(text: str) -> list[str]:
    plain = strip_html(str(text or ""))
    # "U.S." must not end a sentence: "must be a U.S. citizen" is one clause.
    plain = re.sub(r"\bU\.\s?S\.(?:\s?A\.)?", "US", plain, flags=re.IGNORECASE)
    return [part.strip() for part in re.split(r"[\n\r]+|(?<=[.!?;:])\s+|[•●▪]", plain) if part.strip()]


def _any(patterns, clause: str) -> bool:
    return any(pattern.search(clause) for pattern in patterns)


def classify(*sources: str | None) -> dict:
    """
    Read one posting. Returns {"status", "label", "evidence", "detail"}.

    ``evidence`` is the clause the verdict came from ("" when not mentioned);
    ``detail`` narrows a citizenship verdict to citizenship, green card or both.
    """

    found: dict[str, str] = {}
    citizenship = residency = ""

    for source in sources:
        for clause in _clauses(source or ""):
            if "clearance_required" not in found and _any(_CLEARANCE, clause) \
                    and not _CLEARANCE_NOT_REQUIRED.search(clause):
                found["clearance_required"] = clause
            spared = _WORK_AUTH_ALTERNATIVE.search(clause) or _EEO.search(clause)
            if not citizenship and _requires_citizenship(clause) and not spared:
                citizenship = clause
            if not residency and _any(_RESIDENCY, clause) and not spared:
                residency = clause
            # A "yes" must be unmistakable. Any negation in a sentence about
            # sponsorship makes it a "no", however far apart the two words sit:
            # "We do not offer any type of employment-based immigration
            # sponsorship" must never read as an offer.
            negated = bool(_NEGATION.search(clause)) and bool(_SPONSOR_WORD.search(clause))
            about_visas = bool(_SPONSOR_WORD.search(clause)) and not _OTHER_SPONSORSHIP.search(clause)
            negated = negated and about_visas
            refused = _any(_NO_SPONSORSHIP, clause) and about_visas
            offered = _any(_SPONSORSHIP_AVAILABLE, clause) and about_visas
            # "We aren't able to sponsor visas for every role and every
            # candidate" limits an offer; it does not withdraw it. A hedged
            # sentence is never a refusal, and counts as an offer only if it
            # also makes one ("We sponsor visas but cannot guarantee it").
            hedged = bool(_HEDGE.search(clause))
            if (refused or negated) and not hedged:
                found.setdefault("no_sponsorship", clause)
            elif offered and (hedged or not negated):
                found.setdefault("sponsorship_available", clause)

    if citizenship or residency:
        found["citizens_only"] = citizenship or residency

    for status in ("clearance_required", "citizens_only", "no_sponsorship", "sponsorship_available"):
        if status in found:
            detail = ""
            if status == "citizens_only":
                detail = (
                    "US citizenship or a green card" if citizenship and residency
                    else "US citizenship" if citizenship
                    else "Permanent residency (green card)"
                )
            evidence = found[status]
            return {
                "status": status,
                "label": LABELS[status],
                "detail": detail,
                "evidence": evidence if len(evidence) <= 320 else evidence[:319].rstrip() + "…",
            }

    return {"status": "not_mentioned", "label": LABELS["not_mentioned"], "detail": "", "evidence": ""}
