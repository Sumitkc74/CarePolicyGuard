"""Shared numerical extraction for clinical measurements.

One component used by the AHI sites in ``clinical_core``,
``criteria_evaluator`` and ``critic_agent`` (and available to any other
numeric-threshold site) so operator/range/unit/negation handling cannot
drift between evaluators.

Core rule: a bounded statement is never an exact value.  "AHI <15" is the
interval (-inf, 15), not 15; "AHI 5-14" is [5, 14]; "AHI >=15" is
[15, +inf).  Callers ask interval questions via
:meth:`NumericMention.satisfies` / :meth:`NumericMention.is_subset_of`,
which answer True / False / None (None = the documented interval
straddles the threshold, so the note does not decide it).
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from enum import Enum

__all__ = [
    "AHI_TERMS",
    "AhiClassification",
    "NumericMention",
    "classify_ahi_mentions",
    "combine_mentions",
    "extract_numeric_mentions",
    "interval_gap",
    "unanimous_satisfies",
    "usable_mentions",
]

AHI_TERMS: tuple[str, ...] = (
    "apnea-hypopnea index",
    "apnea hypopnea index",
    "respiratory disturbance index",
    "ahi",
    "rdi",
)

# ---------------------------------------------------------------------------
# Mention model
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NumericMention:
    """One documented numeric statement about an entity.

    ``value`` is set only for an exact (or explicitly approximate) reading.
    For an inequality/range, ``value`` is None and the meaning lives in
    ``low``/``high`` with their inclusivity flags; ``bound`` keeps the
    stated number for display.  ``operator`` is one of
    ``< <= > >= = ~`` or ``range`` or None (bare exact value).
    """

    entity: str
    raw_text: str
    start: int
    end: int
    operator: str | None = None
    value: float | None = None
    bound: float | None = None
    low: float = -math.inf
    low_inclusive: bool = False
    high: float = math.inf
    high_inclusive: bool = False
    unit: str | None = None
    is_approximate: bool = False
    is_negated: bool = False
    is_historical: bool = False
    is_family_history: bool = False
    is_hypothetical: bool = False

    @property
    def is_exact(self) -> bool:
        return self.value is not None

    def describe(self) -> str:
        """Human-readable form that never upgrades a bound to an exact value."""
        unit = f" {self.unit}" if self.unit else ""
        if self.operator == "range":
            return f"{self.low:g}-{self.high:g}{unit}"
        if self.operator in ("<", "<=", ">", ">="):
            return f"{self.operator}{self.bound:g}{unit}"
        if self.is_approximate:
            return f"approximately {self.value:g}{unit}"
        return f"{self.value:g}{unit}"

    # -- interval questions -------------------------------------------------
    def is_subset_of(
        self,
        low: float = -math.inf,
        low_inclusive: bool = False,
        high: float = math.inf,
        high_inclusive: bool = False,
    ) -> bool:
        """True when every value consistent with the mention lies in the band."""
        if self.low < low or (self.low == low and self.low_inclusive and not low_inclusive):
            return False
        return not (
            self.high > high or (self.high == high and self.high_inclusive and not high_inclusive)
        )

    def overlaps(self, other: NumericMention) -> bool:
        return interval_gap(self, other) == 0.0 and not _disjoint(self, other)

    def satisfies(self, operator: str, threshold: float) -> bool | None:
        """Does the documented interval decide ``value <operator> threshold``?

        True/False when the whole interval is on one side, None when it
        straddles the threshold (e.g. "AHI <20" vs ">= 15").
        """
        if operator in (">=", "ge"):
            band = (threshold, True, math.inf, False)
            complement = (-math.inf, False, threshold, False)
        elif operator in (">", "gt"):
            band = (threshold, False, math.inf, False)
            complement = (-math.inf, False, threshold, True)
        elif operator in ("<=", "le"):
            band = (-math.inf, False, threshold, True)
            complement = (threshold, False, math.inf, False)
        elif operator in ("<", "lt"):
            band = (-math.inf, False, threshold, False)
            complement = (threshold, True, math.inf, False)
        elif operator in ("==", "=", "eq"):
            if self.is_exact:
                return abs(self.value - threshold) < 1e-9
            if self.is_subset_of(threshold, True, threshold, True):
                return True
            if threshold < self.low or threshold > self.high:
                return False
            if threshold == self.low and not self.low_inclusive:
                return False
            if threshold == self.high and not self.high_inclusive:
                return False
            return None
        else:
            raise ValueError(f"Unsupported operator: {operator!r}")
        if self.is_subset_of(*band):
            return True
        if self.is_subset_of(*complement):
            return False
        return None


def _disjoint(a: NumericMention, b: NumericMention) -> bool:
    if a.high < b.low or b.high < a.low:
        return True
    if a.high == b.low and not (a.high_inclusive and b.low_inclusive):
        return True
    return bool(b.high == a.low and not (b.high_inclusive and a.low_inclusive))


def interval_gap(a: NumericMention, b: NumericMention) -> float:
    """Distance between two intervals; 0 when they touch or overlap.

    Adjacent-but-disjoint intervals ("<15" vs ">=15") have gap 0: they
    disagree, but with no numeric swing between the stated bounds.
    """
    if a.high <= b.low:
        return max(0.0, b.low - a.high)
    if b.high <= a.low:
        return max(0.0, a.low - b.high)
    return 0.0


def usable_mentions(
    mentions: Iterable[NumericMention], *, include_historical: bool = False
) -> list[NumericMention]:
    """Mentions that can support a current determination.

    Negated, family-history and hypothetical mentions never count.
    Historical mentions count only when the caller opts in.
    """
    return [
        m
        for m in mentions
        if not m.is_negated
        and not m.is_family_history
        and not m.is_hypothetical
        and (include_historical or not m.is_historical)
    ]


def unanimous_satisfies(
    mentions: Sequence[NumericMention], operator: str, threshold: float
) -> bool | None:
    """True/False when every mention decides the threshold the same way.

    Repeated measurements rarely agree exactly ("LVEF 25%" + repeat
    "LVEF 24%"), so their intervals do not intersect and
    :func:`combine_mentions` returns None -- but both decide "<= 35"
    identically, which is not a conflict for the coverage question.
    Returns None when mentions disagree or any is indeterminate.
    """
    if not mentions:
        return None
    outcomes = {m.satisfies(operator, threshold) for m in mentions}
    if outcomes == {True}:
        return True
    if outcomes == {False}:
        return False
    return None


def combine_mentions(
    mentions: Sequence[NumericMention],
) -> NumericMention | None:
    """Intersect consistent mentions; None when they conflict (empty overlap).

    "AHI 20" + "AHI >=15" combine to exactly 20.  "AHI 8" + "AHI 34"
    conflict and return None instead of silently picking one.
    """
    if not mentions:
        return None
    low, low_inc = -math.inf, False
    high, high_inc = math.inf, False
    for m in mentions:
        if m.low > low:
            low, low_inc = m.low, m.low_inclusive
        elif m.low == low:
            low_inc = low_inc and m.low_inclusive
        if m.high < high:
            high, high_inc = m.high, m.high_inclusive
        elif m.high == high:
            high_inc = high_inc and m.high_inclusive
    if low > high or (low == high and not (low_inc and high_inc)):
        return None
    first = mentions[0]
    exact = low if (low == high and math.isfinite(low)) else None
    return NumericMention(
        entity=first.entity,
        raw_text=first.raw_text,
        start=first.start,
        end=first.end,
        operator=first.operator if len(mentions) == 1 else ("=" if exact is not None else "range"),
        value=exact,
        bound=first.bound,
        low=low,
        low_inclusive=low_inc,
        high=high,
        high_inclusive=high_inc,
        unit=next((m.unit for m in mentions if m.unit), None),
        is_approximate=any(m.is_approximate for m in mentions),
    )


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

_NUM = r"\d+(?:\.\d+)?"

_OPERATOR_WORDS: list[tuple[str, str]] = [
    (r"no\s+(?:more|greater|higher)\s+than", "<="),
    (r"not\s+(?:more|greater|higher)\s+than", "<="),
    (r"no\s+(?:less|lower|fewer)\s+than", ">="),
    (r"not\s+(?:less|lower|fewer)\s+than", ">="),
    (r"at\s+most", "<="),
    (r"at\s+least", ">="),
    (r"less\s+than", "<"),
    (r"fewer\s+than", "<"),
    (r"greater\s+than", ">"),
    (r"more\s+than", ">"),
    (r"under", "<"),
    (r"below", "<"),
    (r"over", ">"),
    (r"above", ">"),
    (r"approximately", "~"),
    (r"approx\.?", "~"),
    (r"about", "~"),
    (r"around", "~"),
    (r"nearly", "~"),
]

_UNIT_ALIASES = {
    "events/hour": "events/hr",
    "events per hour": "events/hr",
    "event/hr": "events/hr",
    "/hour": "/hr",
    "percent": "%",
    "mm hg": "mmHg",
    "cm²": "cm2",
    "kg/m²": "kg/m2",
}

_UNIT_PATTERN = (
    r"(?:events?\s*(?:/\s*(?:hr|hour)|per\s+(?:hr|hour))"
    r"|/\s*(?:hr|hour)"
    r"|%|percent"
    r"|mm\s*hg|cm2|cm²|mg/dl|g/dl|mmol/l|kg/m2|kg/m²"
    r"|l/min|ml/min(?:/1\.73\s*m2)?"
    r"|points?|ms|seconds?|minutes?|hours?|days?|weeks?|months?|years?)"
)


def _normalize_unit(raw: str | None) -> str | None:
    if not raw:
        return None
    unit = re.sub(r"\s+", " ", raw.strip().lower())
    unit = re.sub(r"\s*/\s*", "/", unit)
    return _UNIT_ALIASES.get(unit, unit)


def _term_pattern(term: str) -> str:
    # Allow space/hyphen/underscore variation: "apnea-hypopnea index",
    # "ahi_events_per_hour" style structured keys.
    parts = [re.escape(p) for p in re.split(r"[\s_-]+", term.strip()) if p]
    return r"[\s_-]+".join(parts)


def _build_pattern(terms: Sequence[str]) -> re.Pattern:
    term_alt = "|".join(_term_pattern(t) for t in sorted(terms, key=len, reverse=True))
    op_word_alt = "|".join(f"(?:{pat})" for pat, _ in _OPERATOR_WORDS)
    pattern = (
        r"(?<![A-Za-z0-9])(?P<entity>" + term_alt + r")(?![A-Za-z0-9])"
        # optional parenthetical abbreviation: "Apnea-Hypopnea Index (AHI): 28.4"
        r"(?:\s*\([A-Za-z0-9][A-Za-z0-9/ -]{0,14}\))?"
        # optional unit suffix before the value: "AHI events per hour: 22"
        r"(?P<pre_unit>[\s_]+events?[\s_]+(?:per[\s_]+(?:hour|hr)|/\s*(?:hour|hr)))?"
        r"[\"']?\s*"
        # connector verbs/punctuation
        r"(?:(?:is|was|of|at|shows?|demonstrates?|reveals?|equals?|"
        r"(?:is\s+|was\s+)?(?:measured|recorded|calculated)\s+at)\b\s*)?"
        r"[:=]?\s*"
        r"(?:"
        # between X and Y
        r"between\s+(?P<between_low>" + _NUM + r")\s+and\s+(?P<between_high>" + _NUM + r")"
        r"|"
        # operator (symbol or words) + bound
        r"(?P<op><=|>=|<|>|≤|≥|=|~|" + op_word_alt + r")\s*(?P<bound>" + _NUM + r")"
        r"|"
        # range X-Y / X to Y
        r"(?P<range_low>" + _NUM + r")\s*(?:[-–—]|\bto\b)\s*(?P<range_high>" + _NUM + r")"
        r"|"
        # bare exact value
        r"(?P<exact>" + _NUM + r")"
        r")"
        r"(?P<unit>\s*" + _UNIT_PATTERN + r")?"
        r"(?![A-Za-z0-9])"
    )
    return re.compile(pattern, re.IGNORECASE)


_NEGATION_RE = re.compile(
    r"\b(?:no|not|never|denies|denied|denying|without|negative\s+for|"
    r"absence\s+of|free\s+of|ruled\s+out)\b",
    re.IGNORECASE,
)
# Operator phrases that contain a negation word but are bounds, not negation.
_BOUND_PHRASE_RE = re.compile(
    r"\b(?:no|not)\s+(?:more|less|greater|higher|lower|fewer)\s+than\b",
    re.IGNORECASE,
)
_POST_NEGATION_RE = re.compile(
    r"\b(?:ruled\s+out|is\s+absent|was\s+absent|not\s+present|not\s+documented)\b",
    re.IGNORECASE,
)
_HISTORICAL_RE = re.compile(
    r"\b(?:previously|prior|previous|formerly|historical(?:ly)?|history\s+of|"
    r"last\s+(?:year|month)|resolved|in\s+(?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_FAMILY_RE = re.compile(
    r"\b(?:mother|father|sister|brother|maternal|paternal|family\s+history|fhx)\b",
    re.IGNORECASE,
)
_HYPOTHETICAL_RE = re.compile(
    r"\b(?:if|pending|awaiting|hypothetical(?:ly)?|suspected|possible|"
    r"consider(?:ed|ing)?|in\s+the\s+event)\b",
    re.IGNORECASE,
)
_CLAUSE_BOUNDARY_RE = re.compile(r"[.;\n]")


def _clause_windows(text: str, start: int, end: int) -> tuple[str, str]:
    """Text before/after the mention within its clause (sentence/line)."""
    clause_start = 0
    for m in _CLAUSE_BOUNDARY_RE.finditer(text, 0, start):
        clause_start = m.end()
    boundary = _CLAUSE_BOUNDARY_RE.search(text, end)
    clause_end = boundary.start() if boundary else len(text)
    return text[clause_start:start], text[end:clause_end]


_PURE_TRIGGER_SEGMENT_RE = re.compile(
    r"^\s*(?:previously|prior|previous|formerly|historical(?:ly)?|history\s+of|"
    r"no|not|never|without|denies|family\s+history|mother|father)\s*$",
    re.IGNORECASE,
)


def _scope_flags(text: str, start: int, end: int) -> dict[str, bool]:
    before, after = _clause_windows(text, start, end)
    # A comma ends scope for a preceding finding ("No hypertension, AHI 34"
    # does not negate the AHI; "Previously AHI 34, now AHI 8" leaves only
    # the first mention historical) unless the segment before the comma is
    # a bare trigger ("Previously, AHI 34").
    segments = before.split(",")
    active_before = segments[-1]
    if len(segments) > 1 and _PURE_TRIGGER_SEGMENT_RE.match(segments[-2]):
        active_before = segments[-2] + "," + active_before
    # Conjunctions reset negation scope ("no HTN, but AHI 34").
    conj = list(re.finditer(r"\b(?:but|however|nevertheless|although|except|yet)\b", active_before, re.IGNORECASE))
    if conj:
        active_before = active_before[conj[-1].end():]
    negation_probe = _BOUND_PHRASE_RE.sub("", active_before)
    return {
        "is_negated": bool(_NEGATION_RE.search(negation_probe) or _POST_NEGATION_RE.search(after)),
        "is_historical": bool(_HISTORICAL_RE.search(active_before) or _HISTORICAL_RE.search(after)),
        "is_family_history": bool(_FAMILY_RE.search(active_before)),
        "is_hypothetical": bool(_HYPOTHETICAL_RE.search(active_before)),
    }


def _resolve_operator(raw: str) -> str:
    raw = raw.strip().lower()
    symbol = {"≤": "<=", "≥": ">="}.get(raw, raw)
    if symbol in ("<", "<=", ">", ">=", "=", "~"):
        return symbol
    for pat, op in _OPERATOR_WORDS:
        if re.fullmatch(pat, raw, re.IGNORECASE):
            return op
    return symbol


def extract_numeric_mentions(
    text: str, terms: Sequence[str]
) -> list[NumericMention]:
    """Extract every numeric statement about any of ``terms`` in ``text``.

    Handles symbolic/word operators, ranges, units, approximate values,
    and flags negation / historical / family-history / hypothetical scope.
    Overlapping matches (e.g. "apnea-hypopnea index (AHI): 28" matching
    both the long name and the abbreviation) are de-duplicated by span.
    """
    if not text or not terms:
        return []
    pattern = _build_pattern(terms)
    mentions: list[NumericMention] = []
    for m in pattern.finditer(text):
        # A trailing "/24" style denominator is a scale, not a range/date;
        # a following "/digit" right after the value means the number is
        # part of a fraction or date, so skip unless a unit was captured.
        tail = text[m.end():m.end() + 2]
        if tail.startswith("/") and len(tail) > 1 and tail[1].isdigit() and not m.group("unit"):
            continue
        entity = re.sub(r"[\s_-]+", " ", m.group("entity").strip().lower())
        unit = _normalize_unit(m.group("unit"))
        if unit is None and m.group("pre_unit"):
            unit = "events/hr"

        operator: str | None = None
        value: float | None = None
        bound: float | None = None
        low, low_inc, high, high_inc = -math.inf, False, math.inf, False
        approximate = False

        if m.group("between_low") is not None:
            operator = "range"
            low, high = float(m.group("between_low")), float(m.group("between_high"))
            low_inc = high_inc = True
            bound = low
        elif m.group("op") is not None:
            operator = _resolve_operator(m.group("op"))
            bound = float(m.group("bound"))
            if operator == "<":
                high, high_inc = bound, False
            elif operator == "<=":
                high, high_inc = bound, True
            elif operator == ">":
                low, low_inc = bound, False
            elif operator == ">=":
                low, low_inc = bound, True
            elif operator == "~":
                value, approximate = bound, True
                low = high = bound
                low_inc = high_inc = True
            else:  # "="
                value = bound
                low = high = bound
                low_inc = high_inc = True
        elif m.group("range_low") is not None:
            operator = "range"
            low, high = float(m.group("range_low")), float(m.group("range_high"))
            low_inc = high_inc = True
            bound = low
        else:
            value = float(m.group("exact"))
            low = high = value
            low_inc = high_inc = True

        if low > high:
            continue  # e.g. a date fragment, not a measurement range

        mentions.append(
            NumericMention(
                entity=entity,
                raw_text=text[m.start():m.end()],
                start=m.start(),
                end=m.end(),
                operator=operator,
                value=value,
                bound=bound,
                low=low,
                low_inclusive=low_inc,
                high=high,
                high_inclusive=high_inc,
                unit=unit,
                is_approximate=approximate,
                **_scope_flags(text, m.start(), m.end()),
            )
        )

    # Drop mentions fully contained in another mention's span (abbreviation
    # inside the long-name match) and exact duplicates.
    deduped: list[NumericMention] = []
    for mention in sorted(mentions, key=lambda x: (x.start, -(x.end - x.start))):
        if any(
            kept.start <= mention.start and mention.end <= kept.end
            for kept in deduped
        ):
            continue
        deduped.append(mention)
    return sorted(deduped, key=lambda x: x.start)


# ---------------------------------------------------------------------------
# AHI band classification (shared by clinical_core + criteria_evaluator)
# ---------------------------------------------------------------------------


class AhiClassification(str, Enum):
    SEVERE = "SEVERE"  # definitely >= 15
    BAND = "BAND"  # definitely in [5, 15): needs qualifying comorbidity
    BELOW_MINIMUM = "BELOW_MINIMUM"  # definitely < 5
    AT_LEAST_BAND_MINIMUM = "AT_LEAST_BAND_MINIMUM"  # >= 5, severe vs band undecided
    INDETERMINATE = "INDETERMINATE"  # interval straddles a band boundary
    CONFLICTING = "CONFLICTING"  # current mentions disagree
    HISTORICAL_ONLY = "HISTORICAL_ONLY"
    NONE = "NONE"  # no usable mention


@dataclass(frozen=True)
class AhiAssessment:
    classification: AhiClassification
    combined: NumericMention | None = None
    mentions: tuple[NumericMention, ...] = field(default_factory=tuple)


def classify_ahi_mentions(mentions: Sequence[NumericMention]) -> AhiAssessment:
    """Classify AHI/RDI mentions against the LCD L33718 bands.

    Current mentions win over historical ones; historical values are used
    only to report HISTORICAL_ONLY (never silently treated as current).
    Conflicting current mentions classify as CONFLICTING rather than
    picking the most favourable value.
    """
    current = usable_mentions(mentions)
    if not current:
        historical = usable_mentions(mentions, include_historical=True)
        if historical:
            return AhiAssessment(
                AhiClassification.HISTORICAL_ONLY, None, tuple(historical)
            )
        return AhiAssessment(AhiClassification.NONE, None, tuple(mentions))

    combined = combine_mentions(current)
    if combined is None:
        # Repeated studies rarely agree exactly ("AHI 22" + "AHI 24"):
        # not a conflict when every mention falls in the same band.
        bands = [
            AhiClassification.SEVERE
            if m.is_subset_of(15.0, True)
            else AhiClassification.BAND
            if m.is_subset_of(5.0, True, 15.0, False)
            else AhiClassification.BELOW_MINIMUM
            if m.is_subset_of(high=5.0, high_inclusive=False)
            else None
            for m in current
        ]
        if bands[0] is not None and len(set(bands)) == 1:
            return AhiAssessment(bands[0], None, tuple(current))
        return AhiAssessment(AhiClassification.CONFLICTING, None, tuple(current))

    if combined.is_subset_of(15.0, True):
        cls = AhiClassification.SEVERE
    elif combined.is_subset_of(5.0, True, 15.0, False):
        cls = AhiClassification.BAND
    elif combined.is_subset_of(high=5.0, high_inclusive=False):
        cls = AhiClassification.BELOW_MINIMUM
    elif combined.is_subset_of(5.0, True):
        cls = AhiClassification.AT_LEAST_BAND_MINIMUM
    else:
        cls = AhiClassification.INDETERMINATE
    return AhiAssessment(cls, combined, tuple(current))
