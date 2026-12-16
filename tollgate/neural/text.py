"""Words, answer candidates and their features for Tollgate's own question network.

Shared by the app (tollgate/neural/qgen.py) and the training script (scripts/train_neural.py), so the
network sees exactly the same numbers in both. The features describe the shape and place of a phrase
(capitals, digits, position, the words around it, how often it recurs), not the words themselves: the
network is trained on English (SQuAD), and these features work the same for Ukrainian notes.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

# a number (1789, 3.14, 24–10 is two), a word with inner hyphens or apostrophes (Levi's, XML-файл), or one symbol
TOKEN = re.compile(r"\d+(?:[.,:]\d+)*%?|[^\W\d_]+(?:[-'’][^\W\d_]+)*|\S", re.UNICODE)

STOP = set("""
a an the and or but if then than that this these those there their they them its it's is are was were be been being
have has had do does did of in on at to for from by with about into over after before between through during without
which who whom whose what when where why how all any each few more most other some such no nor not only own same so
very can will just should could would may might must also often usually because while however therefore thus as it
he she his her him we our you your i me my us up down out off again further once here both either neither one two
same until upon within along across against among around behind beyond under above below near since via per
і й та а але або чи що це цей ця ці цього цієї цих той та те ті як коли де чому який яка яке які якого якої яких для
від до на в у з із зі по при про над під між через без після перед також тому тобто бути є був була було були має
мають може можуть дуже лише його її їх він вона воно вони ми ви я ти свій своя своє свої так ще вже теж навіть
інший інша інше інші кожен кожна кожне всі весь вся все усі цим цією цьому тих тим якщо щоб бо адже проте однак
неї нього ним ній їй йому них їм нею ними себе собі свого своєї своїх своїм якій якому яким якими котрий котра котре
котрі тут там тоді потім зараз завжди ніколи часто іноді уперше вперше саме тільки більш менш ним які
вигляді вигляд допомогою час основі результаті залежності порівнянні межах рахунок метою відміну разі щодо згідно
""".split())

COPULA = set("is are was were means mean refers called known became become remains є це означає називається "
             "називають становить вважається був була було були".split())
DASHES = {"—", "–", "-", ":"}
ARTICLES = {"the", "a", "an"}
PLACE_PREP = set("in at from near into across throughout inside outside у в на біля поблизу всередині із з".split())
TIME_PREP = set("during since until till before after by протягом після до від поки з".split())
AMOUNT_WORDS = set("about approximately around over under nearly almost roughly some least most "
                   "близько приблизно понад майже щонайменше до".split())
PERCENT = set("% percent per cent відсотків відсотки відсотка".split())
MONTHS = set("""january february march april may june july august september october november december
jan feb mar apr jun jul aug sep sept oct nov dec monday tuesday wednesday thursday friday saturday sunday
century centuries decade decades year years bc ad bce ce
січень лютий березень квітень травень червень липень серпень вересень жовтень листопад грудень січня лютого
березня квітня травня червня липня серпня вересня жовтня листопада грудня століття сторіччя року році років рік
""".split())
EN_VERB = ("ed", "ing", "ize", "ise", "ates", "ated", "ify", "ifies")
EN_ADJ = ("ous", "ive", "ful", "less", "able", "ible", "ic", "ical", "ary", "ent", "ant")
EN_ADV = ("ly",)
UK_VERB = ("ти", "тися", "ться", "ються", "уться", "ють", "ять", "уть", "ують", "юють", "ує", "ює", "ає", "яє",
           "ить", "ать", "ував", "увала", "увало", "ували", "увати", "ився", "илася", "илися", "лися", "ючи", "учи",
           "ачи", "ячи", "вши", "ся", "сь")
UK_ADJ = ("ний", "ної", "ного", "ному", "ними", "них", "ська", "ський", "ське", "ські", "ий", "ого", "ому", "ими",
          "іший", "ший", "ова", "овий", "ове", "ові", "ова")

TYPES = ["thing", "person", "time", "place", "number"]
MAX_WORDS = 4

FEATURES = [
    "len1", "len2", "len3", "len4", "chars", "caps_share", "caps_inside", "at_start", "all_caps_words",
    "digit", "year", "acronym", "calendar", "inner_stop", "start_pos", "end_pos",
    "prev_place", "prev_time", "prev_copula", "next_copula", "prev_paren", "next_paren", "prev_comma", "next_comma",
    "at_end", "prev_article", "prev_by", "prev_of", "prev_amount", "next_percent",
    "freq_last", "freq_first", "repeats", "title", "avg_len", "max_len", "sentence_len", "lowercase",
    "verb_last", "adj_last", "adv_last", "verb_first", "adj_first", "definition", "rarity", "names",
    "verb_inside",
]


def tokens(text: str) -> list[tuple[str, int, int]]:
    """(token, start, end) with character offsets into text."""
    return [(m.group(), m.start(), m.end()) for m in TOKEN.finditer(text)]


def is_word(t: str) -> bool:
    return t[:1].isalpha()


def is_number(t: str) -> bool:
    return t[:1].isdigit()


def stop(t: str) -> bool:
    return t.casefold() in STOP


def capital(t: str) -> bool:
    return t[:1].isupper()


def _ends(t: str, suffixes: tuple[str, ...]) -> bool:
    t = t.casefold()
    return len(t) > 4 and t.endswith(suffixes)


def verb_like(t: str) -> bool:
    """By the ending only ("produced", "містяться", "розглядаючи"): no dictionary, so some words are missed."""
    return _ends(t, EN_VERB) or _ends(t, UK_VERB)


def stem(t: str) -> str:
    return t.casefold()[:5]


@dataclass
class Span:
    sentence: int          # index of the sentence in the document
    i: int                 # first token (index into the sentence's tokens)
    j: int                 # last token, inclusive
    text: str              # the words as they stand in the sentence
    x: list[float]         # features, in the order of FEATURES


def candidates(toks: list[str]) -> list[tuple[int, int]]:
    """1-4 word phrases that could be an answer: words or numbers only, no stopword at either end."""
    out = []
    n = len(toks)
    for i in range(n):
        t = toks[i]
        if not (is_word(t) or is_number(t)) or stop(t):
            continue
        for j in range(i, min(n, i + MAX_WORDS)):
            u = toks[j]
            if not (is_word(u) or is_number(u)):
                break
            if not stop(u) and (len(u) > 1 or is_number(u) or u.isupper()):
                out.append((i, j))
    return out


class Document:
    """Word statistics of a whole file: how often each word recurs, which words the title uses."""

    def __init__(self, sentences: list[list[str]], title: str = ""):
        self.sentences = sentences
        self.freq: dict[str, int] = {}
        for toks in sentences:
            for t in toks:
                if is_word(t) or is_number(t):
                    k = t.casefold()
                    self.freq[k] = self.freq.get(k, 0) + 1
        self.top = max(self.freq.values(), default=1)
        self.title = {stem(t) for t, _, _ in tokens(title) if is_word(t) and not stop(t)}
        self.joined = [" " + " ".join(t.casefold() for t in toks) + " " for toks in sentences]

    def features(self, s: int, i: int, j: int) -> list[float]:
        toks = self.sentences[s]
        span = toks[i:j + 1]
        words = [t for t in span if is_word(t)]
        n = len(toks)
        prev = toks[i - 1].casefold() if i > 0 else ""
        nxt = toks[j + 1].casefold() if j + 1 < n else ""
        first, last = span[0], span[-1]
        phrase = " " + " ".join(t.casefold() for t in span) + " "
        repeats = sum(1 for k, joined in enumerate(self.joined) if k != s and phrase in joined)
        content = [t for t in span if not stop(t)]
        freq_last = self.freq.get(last.casefold(), 1)
        length = len(span)
        chars = sum(len(t) for t in span) + length - 1
        caps = [capital(t) for t in words]
        sentence_end = all(not (is_word(t) or is_number(t)) for t in toks[j + 1:])
        x = [
            float(length == 1), float(length == 2), float(length == 3), float(length == 4),
            min(chars / 25.0, 2.0),
            sum(caps) / len(caps) if caps else 0.0,
            float(capital(first) and i > 0),
            float(i == 0 or not any(is_word(t) for t in toks[:i])),
            float(bool(words) and all(caps)),
            float(any(is_number(t) for t in span)),
            float(any(re.fullmatch(r"1\d{3}|20\d{2}", t) is not None for t in span)),
            float(any(len(t) >= 2 and t.isupper() and is_word(t) for t in span)),
            float(any(t.casefold() in MONTHS for t in span) or prev in MONTHS or nxt in MONTHS),
            sum(1 for t in span if stop(t)) / length,
            i / max(1, n),
            (j + 1) / max(1, n),
            float(prev in PLACE_PREP),
            float(prev in TIME_PREP),
            float(prev in COPULA or prev in DASHES),
            float(nxt in COPULA or nxt in DASHES),
            float(prev == "("),
            float(nxt == ")"),
            float(prev == ","),
            float(nxt == ","),
            float(sentence_end),
            float(prev in ARTICLES),
            float(prev in ("by", "від")),
            float(prev in ("of",)),
            float(prev in AMOUNT_WORDS),
            float(nxt in PERCENT or last.endswith("%")),
            math.log1p(freq_last) / 3.0,
            math.log1p(self.freq.get(first.casefold(), 1)) / 3.0,
            min(repeats / 3.0, 1.0),
            (sum(1 for t in content if stem(t) in self.title) / len(content)) if content and self.title else 0.0,
            (sum(len(t) for t in span) / length) / 10.0,
            max(len(t) for t in span) / 15.0,
            min(n / 40.0, 2.0),
            float(bool(words) and all(t.islower() for t in words)),
            float(verb_like(last)),
            float(_ends(last, EN_ADJ) or _ends(last, UK_ADJ)),
            float(_ends(last, EN_ADV)),
            float(verb_like(first)),
            float(_ends(first, EN_ADJ) or _ends(first, UK_ADJ)),
            float(any(t.casefold() in COPULA or t in DASHES for t in toks[:6])),
            1.0 - math.log1p(freq_last) / math.log1p(self.top) if self.top > 1 else 0.0,
            float(2 <= len(words) <= 3 and all(caps) and not any(is_number(t) for t in span)),
            float(any(verb_like(t) for t in span)),
        ]
        return x

    def spans(self, s: int) -> list[Span]:
        toks = self.sentences[s]
        return [Span(s, i, j, " ".join(toks[i:j + 1]), self.features(s, i, j)) for i, j in candidates(toks)]


def join(toks: list[str]) -> str:
    """Tokens back to text: no space before punctuation or after an opening bracket or quote."""
    out = ""
    for t in toks:
        if not out:
            out = t
        elif t in ",.;:!?)]}»”%" or out[-1] in "([{«“":
            out += t
        else:
            out += " " + t
    return out


def question_type(question: str) -> int:
    """The kind of answer a SQuAD question asks for (index into TYPES), from its wording."""
    q = question.casefold()
    if re.search(r"\b(who|whom|whose)\b|\b(which|what) (person|man|woman|scientist|king|queen|president|author)\b", q):
        return TYPES.index("person")
    if re.search(r"\bwhen\b|\b(what|which) (year|years|century|decade|date|day|month|time|period|era|age)\b", q):
        return TYPES.index("time")
    if re.search(r"\bwhere\b|\b(what|which|in what|in which) (city|country|state|place|location|region|continent|"
                 r"island|town|area|county|province|nation|river|street|building)\b", q):
        return TYPES.index("place")
    if re.search(r"\bhow (many|much|long|far|old|large|big|tall|high|often|fast|deep|wide)\b|"
                 r"\bwhat (percentage|percent|proportion|number|amount|fraction|share)\b", q):
        return TYPES.index("number")
    return TYPES.index("thing")
