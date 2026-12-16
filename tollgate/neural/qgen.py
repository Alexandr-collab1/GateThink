"""Questions from study material with Tollgate's own network (net.py): no Ollama, no GPU, no internet.

1. Every sentence of the material is split into candidate answers (1-4 word phrases).
2. The network scores each candidate (would a person ask about it?) and names its kind (thing, person, time, place,
   number). The best candidate of each sentence is that sentence's answer; the best sentences become questions.
3. Python writes the question from the sentence: "What … ?" / "Who … ?" when the answer is the sentence's subject,
   otherwise the sentence with a gap ("Fill in the date: …"). The answer is always the material's own words, so it
   cannot be made up.
4. Wrong options for tests are other phrases of the same material that the network gives the same kind (a year for a
   year, a person for a person), from other sentences, with the same shape and, for Ukrainian, the same ending.

The result goes through the same checks as AI cards (generator.card, generator.cards_to_questions).
"""

from __future__ import annotations

import logging
import random
import re
from collections.abc import Collection
from dataclasses import dataclass

from .. import difficulty
from ..config import Settings
from ..extract import Chunk, batches
from . import net as network
from .text import ARTICLES, TYPES, Document, capital, candidates, is_number, stop, tokens, verb_like

log = logging.getLogger(__name__)

GAP = "_____"

# what the question asks for, by the kind of answer
FRONT = {
    "en": {"person": "Who", "thing": "What"},
    "uk": {"person": "Хто", "thing": "Що"},
}
# the gap says "number" or "date" only when Python sees one: the network's kind was often wrong
# ("Fill in the name" for "Blend Tree", "Fill in the date" for "10")
GAP_TEMPLATES = {
    "en": {"blank": "Fill in the blank: “{s}”", "number": "Fill in the number: “{s}”",
           "date": "Fill in the date: “{s}”"},
    "uk": {"blank": "Заповніть пропуск: «{s}»", "number": "Впишіть число: «{s}»", "date": "Впишіть дату: «{s}»"},
}
# "Корутина — послідовність дій у часі" -> "Як називається послідовність дій у часі?"
DEFINITION_TEMPLATES = {
    "en": {"noun": "Which term means “{d}”?", "verb": "What {d}?", "purpose": "What is used {d}?"},
    "uk": {"noun": "Як називається {d}?", "verb": "Що {d}?", "purpose": "Що використовують {d}?"},
}
_DATE = re.compile(r"^(?:\d{1,2}[./]\d{1,2}[./]\d{2,4}|1[5-9]\d\d|20\d\d|\d{1,2}\s+\w+\s+\d{4}|\w+\s+\d{4})$")
_DEFINITION = re.compile(r"\s+[—–]\s+(?:це\s+|is\s+(?:an?\s+|the\s+)?|are\s+)?")
# "Ribosomes have two subunits" -> "What has two subunits?" ("are" stays: "What are the organelles that …?")
_SINGULAR = {"have": "has", "do": "does"}
_EN_VERBS = set("is are was were has have had can could will would may must do does did "
                "makes make produces produce contains contain controls control".split())
MIN_TYPE_CONFIDENCE = 0.5      # below this the answer is asked as a plain "thing"


@dataclass
class Candidate:
    sentence: int
    i: int
    j: int
    text: str
    score: float
    kind: str
    x: list[float]
    sure: float = 0.0       # the network's probability of that kind


@dataclass
class Sentence:
    text: str
    location: str
    toks: list[tuple[str, int, int]]
    topic: str | None = None       # the section's heading(s): "Частина 1. … › Типові помилки"
    task: str | None = None        # the worked example the sentence belongs to: "Приклад 2. Розв’язати рівняння …"
    before: str | None = None      # the sentence before it, when this one leans on it ("Отже, …", "Відповідь: …")


_BULLET = re.compile(r"^\s*(?:[•*·\-–—>]|\d+[.)]\s)")
# "St. Louis", "Dr. Smith", "e.g. cells", "J. Smith", "т. д.", "ім. Шевченка": a dot that does not end the sentence
_ABBREVIATION = re.compile(r"(?:\b(?:st|mr|mrs|ms|dr|prof|jr|sr|vs|etc|e\.g|i\.e|no|fig|approx|ім|ст|р|рр|т|д|п|див|"
                           r"напр|грн|млн|млрд|тис|с)|\b[A-ZА-ЯІЇЄҐ])\.$", re.IGNORECASE)


# "Частина 1. …", "Розділ 2", "Chapter 3", "§ 5", "# Cells": a new section
_MAJOR = re.compile(r"^(?:#+\s*\S|§\s*\d|(?:частина|розділ|тема|глава|лекція|модуль|part|chapter|section|unit|"
                    r"lecture|module|topic)\s+[\dIVXLC]+\b)", re.IGNORECASE)
# a worked example or exercise: the sentences after it are about it
_TASK = re.compile(r"^(?:приклад|задача|вправа|завдання|example|exercise|problem|task)\s*№?\s*\d*\b", re.IGNORECASE)
_FOOTER = re.compile(r"\d+\s*/\s*\d+\s*$|^(?:page|сторінка|стор\.|с\.)\s*\d+$", re.IGNORECASE)
# "Відповідь: …", "Головне: …", "Note: …": a label, not a fact to ask about
_LABEL = re.compile(r"^[^\W\d_][\w’'-]*(?:\s+[^\W\d_][\w’'-]*)?\s*:\s")
# the sentence leans on the one before it
_REFERS = re.compile(r"^(?:це|цей|ця|ці|цього|отже|тож|тому|тоді|звідси|звідки|так|такий|така|таке|такі|він|вона|"
                     r"воно|вони|його|її|їх|this|these|that|those|it|its|they|so|thus|then|therefore|hence|such|"
                     r"here)\b", re.IGNORECASE)
CONTEXT_CHARS = 220       # each part of the context at most
# code and notes about the file itself are not study facts: "public void OnTrackStep() { … }",
# "Як працювати з цим PDF разом із Claude", "Відео: …"
_CODE = re.compile(r"[{}]|//|\w\([^)]*\)\s*;|\b(?:public|private|void|var|def|return)\s+\w|=>|https?://|www\.|"
                   r"[a-z]\.[a-z]\w*\s*;\s*$")
_META = re.compile(r"\bPDF\b|\bClaude\b|\bChatGPT\b|^(?:відео|video|версія|version)\b", re.IGNORECASE)


def _lines(text: str) -> list[str]:
    """Lines of text with the PDF's wrapping undone: a line without a full stop goes on in the next one when that
    one starts with a small letter, a digit or a sign, or when it is a long (wrapped) line. Headings (short lines),
    list items, sections and examples stay separate; page footers go."""
    out: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or _FOOTER.search(line) and len(line) < 40:
            out.append("")
            continue
        prev = out[-1] if out else ""
        goes_on = not line[:1].isupper() and len(prev) >= 25 or len(prev) >= 60
        if (prev and goes_on and not re.search(r"[.!?:;]$", prev) and not _BULLET.match(line)
                and not _MAJOR.match(line) and not _TASK.match(line) and not _MAJOR.match(prev)):
            out[-1] = f"{prev} {line}"
        else:
            out.append(line)
    return [line for line in out if line]


def _split(line: str) -> list[str]:
    parts: list[str] = []
    for piece in re.split(r"(?<=[.!?])\s+", line):
        if parts and _ABBREVIATION.search(parts[-1]):
            parts[-1] = f"{parts[-1]} {piece}"
        else:
            parts.append(piece)
    return parts


def _heading(line: str, following: list[str]) -> bool:
    """A section heading: "Частина 1. …" always; otherwise a short line without a full stop that leads into
    text (the next line, past one short label such as "Пастка!", is a long one). Table cells are not."""
    if _MAJOR.match(line):
        return len(line) <= 120
    words = [w for w in line.split() if w[:1].isalpha()]
    if (not 3 <= len(line) <= 90 or re.search(r"[.!?;,]$", line) or not line[:1].isupper() or len(words) < 2
            or len(line.split()) > 12 or _TASK.match(line) or _LABEL.match(line) or _CODE.search(line)
            or re.search(r"[;\"]|\w\(\)|\.\s|[a-z]\.[a-z]", line) or verb_like(line.split()[0])
            or stop(line.rstrip(":").split()[-1])
            or len(re.findall(r"\b[A-Za-z]+[a-z][A-Z]\w*", line)) >= 2):
        return False
    for nxt in following[:2]:
        if len(nxt) >= 40:
            return True
        if len(nxt.split()) > 2:
            return False
    return False


def _short(text: str) -> str:
    text = text.strip()
    return text if len(text) <= CONTEXT_CHARS else text[:CONTEXT_CHARS].rsplit(" ", 1)[0] + " …"


def _statements(chunks: list[Chunk]) -> list[Sentence]:
    """The material's statements: no headings, no questions (exercises), no very short or very long lines,
    no pieces of a sentence (they start with a small letter). Each knows its section, its worked example and
    the sentence before it, for the context shown above the question."""
    out = []
    major = minor = task = None
    before = None
    lines = [line for chunk in chunks for line in ((chunk.location, ln) for ln in _lines(chunk.text))]
    # a line on three or more pages is a running header or footer ("Unity + C# · конспект …"), not a section
    pages: dict[str, set[str]] = {}
    for location, line in lines:
        pages.setdefault(line, set()).add(location)
    lines = [(location, line) for location, line in lines if len(pages[line]) < 3]
    page = None
    for n, (location, line) in enumerate(lines):
        if location != page:            # a subheading is not carried to the next page ("Для чого" five pages on)
            page, minor = location, None
        if _heading(line, [ln for _, ln in lines[n + 1:n + 3]]):
            if _MAJOR.match(line):
                major, minor = line.lstrip("# ").strip(), None
            else:
                minor = line
            task = before = None
            continue
        own_task = bool(_TASK.match(line))
        if own_task:
            task, before = line, None
        for raw in _split(line):
            text = raw.strip().lstrip("•*·-–—> ").strip()
            if (text.startswith("#") or text.endswith("?") or not 30 <= len(text) <= 300
                    or text[:1].islower() or _CODE.search(text) or _META.search(text)
                    or re.match(r"\d{1,3}\s*[(\s]", text)):    # "1 (Vector3 — struct …)": an answer key
                continue
            toks = tokens(text)
            if sum(1 for t, _, _ in toks if t[:1].isalpha()) < 6:
                continue
            if minor and _META.search(minor) or major and _META.search(major):
                continue                # "Як працювати з цим PDF разом із Claude": about the file, not the subject
            topic = " › ".join(filter(None, (major, minor))) or None
            leans = bool(_LABEL.match(text) or any(_REFERS.match(w) for w in text.split()[:3]))
            out.append(Sentence(text, location, toks, topic=topic,
                                task=None if own_task else task,
                                before=before if before and leans else None))
            before = text
    if any(s.topic or s.task for s in out):       # the title page before the first section: "Алгебра, 10 клас …"
        while out and not (out[0].topic or out[0].task):
            out.pop(0)
    return out


def context(c: Candidate, s: Sentence) -> str | None:
    """What is shown above the question: the section, the worked example, the sentence before. A part that
    holds the answer is left out, so the context never gives it away."""
    from ..generator import _found, _prefixes, _words     # late: generator imports this module

    content = _words(c.text, skip_common=True)

    def gives_away(part: str) -> bool:
        if content:
            prefixes = _prefixes(part)
            return all(_found(w, prefixes) for w in content)
        return re.search(rf"(?<!\w){re.escape(c.text.casefold())}(?!\w)", part.casefold()) is not None

    parts = [s.topic, s.task, f"… {s.before}" if s.before else None]
    kept = [_short(p) for p in parts if p and p != s.text and not gives_away(p)]
    return "\n".join(kept) or None


def _kind(probabilities: list[float]) -> str:
    best = max(range(len(probabilities)), key=probabilities.__getitem__)
    return TYPES[best] if probabilities[best] >= MIN_TYPE_CONFIDENCE else "thing"


def scored(sentences: list[Sentence], title: str) -> list[list[Candidate]]:
    """Every sentence's candidate answers with the network's score and kind, best first."""
    model = network.load()
    if model is None:
        return []
    doc = Document([[t for t, _, _ in s.toks] for s in sentences], title)
    spans, rows = [], []
    for k, s in enumerate(sentences):
        for i, j in candidates(doc.sentences[k]):
            spans.append((k, i, j))
            rows.append(doc.features(k, i, j))
    per_sentence: list[list[Candidate]] = [[] for _ in sentences]
    for (k, i, j), (score, probs), x in zip(spans, model.run(rows), rows):
        toks = sentences[k].toks
        text = sentences[k].text[toks[i][1]:toks[j][2]]
        per_sentence[k].append(Candidate(k, i, j, text, score, _kind(probs), x, max(probs)))
    for group in per_sentence:
        group.sort(key=lambda c: -c.score)
    return per_sentence


# "Маємо", "Отримали", "Підставляємо": the notes' own steps ("we have", "we got"), not facts
_STEP_VERB = re.compile(r"(?:ємо|имо|емо|али|или|ули|іли|яли|\w{3}(?:ув|юв|єш|иш|еш|ла|ло))$", re.IGNORECASE)
# a definition is a noun phrase; these open something else ("на основі …" is fine inside, not first)
_PREPOSITIONS = set("у в на з із зі до від по при про над під між через без за біля in on at to from by with of "
                    "into over under".split())
_RELATIVE = set("який яка яке які яким якого якої що де коли which that who where when".split())


_CYRILLIC = re.compile(r"[а-яіїєґ]", re.IGNORECASE)
_LATIN = re.compile(r"[a-z]", re.IGNORECASE)


def _label(c: Candidate, s: Sentence) -> bool:
    """Not worth asking (nor a wrong option): "Відповідь: …", "… . Перевірка: …" (a label before a colon),
    "D = …" at the start (a symbol), "Маємо", "Отримали 1" (a step of the notes, not a fact), "Замість
    Instantiate", "Додай Rig Builder" (a Ukrainian word stuck to an English term), "прикладі 9", "інтервалами 1"
    (a word stuck to a number), "4.5", "Q2.3" (a section number)."""
    start, end = s.toks[c.i][1], s.toks[c.j][2]
    after = s.text[end:].lstrip()
    if after[:1] == ":" or (c.i <= 1 and after[:1] == "="):
        return True
    words = c.text.split()
    if any(_STEP_VERB.search(w) for w in words if w[:1].isalpha()):
        return True
    if len(words) > 1:
        cyrillic = [bool(_CYRILLIC.search(w)) for w in words]
        if any(cyrillic) and any(_LATIN.search(w) for w in words):
            return True
        if any(cyrillic) and any(is_number(w) for w in words):
            return True
    if start > 0 and s.text[start - 1].isalnum() or s.text[end:end + 1].isalnum():
        return True                     # "Q2.3", "OnCollisionEnter2D": the phrase is part of a longer name
    before = s.text[:start].rstrip()
    if before[-1:] in (",", "/", ":") and after[:1] in (",", "/") or before[-1:] == "," and after[:1] in ("", "."):
        return True                     # "Transform, _____, Collider": any item of a list would fit
    if _LATIN.match(c.text) and (
            re.search(r"\b[A-Z][A-Za-z]*\s$", s.text[:start]) or re.match(r"\s[A-Z][A-Za-z]*\b", s.text[end:])):
        return True                     # "Is _____" for "Is Trigger": half of a name
    if re.fullmatch(r"\d+(?:\.\d+)+", c.text) and (_CYRILLIC.search(s.text) or after[:1].isupper()):
        return True                     # Ukrainian decimals take a comma: "4.5" is a section number
    return False


def _subject(c: Candidate, s: Sentence) -> bool:
    """The answer opens the sentence ("Mitochondria produce …", "The Bastille was …") and a word follows it."""
    words = [t for t, _, _ in s.toks]
    start_ok = c.i == 0 or (c.i == 1 and words[0].casefold() in ARTICLES)
    if not start_ok or c.j + 1 >= len(words):
        return False
    nxt = words[c.j + 1]
    return nxt[:1].isalpha() and nxt[:1].islower()


def definition(c: Candidate, s: Sentence) -> str | None:
    """"Корутина — послідовність дій у часі." asked about "Корутина": the definition ("послідовність дій у
    часі"), else None. The term must be the whole part before the dash, and a term (not "Повернув танк" or
    "Простий спосіб"); the definition a noun phrase, a verb phrase or "для …", not a clause ("башта поїхала …"),
    not a term itself ("Текст — TextMeshPro …") and not a list ("анімації: 3 демо: …")."""
    start = s.toks[0][1] if c.i == 1 and s.toks[0][0].casefold() in ARTICLES else s.toks[c.i][1]
    if start != s.toks[0][1]:
        return None
    match = _DEFINITION.match(s.text, s.toks[c.j][2])
    if not match:
        return None
    term = c.text.split()
    if any(verb_like(w) or _STEP_VERB.search(w) for w in term) or (
            len(term) > 1 and not any(_LATIN.search(w) for w in term)
            and (term[-1].casefold().startswith("спос") or any(w.casefold() in _PREPOSITIONS for w in term))):
        return None                     # "Повернув танк", "Простий спосіб", "Акцент на спеціалізації"
    text = s.text[match.end():].strip().rstrip(".!;:")
    words = text.split()
    if len(words) < 2 or _LATIN.match(words[0]) and _CYRILLIC.search(s.text):
        return None
    first = words[0].strip("«»“”\"'").casefold()
    if first in _PREPOSITIONS:
        return None
    if not verb_like(words[0]) and first not in ("для", "for"):
        for w in words[1:6]:            # a verb before any "який / що": a clause, not a definition
            if w.strip(",").casefold() in _RELATIVE or w.endswith((",", ":")):
                break
            if verb_like(w) or _STEP_VERB.search(w):
                return None
    elif verb_like(words[0]) and re.search(r"(?:ся|сь)$", words[0]):
        return None                     # "змінюються всі його екземпляри": the subject comes after
    return text


def _clause(gapped: str) -> str:
    """A long sentence keeps only the clause with the gap: "Відповідь: якщо a = 0, то x = _____; якщо …"
    -> "Відповідь: якщо a = 0, то x = _____; …"."""
    if len(gapped) <= 140 or "; " not in gapped:
        return gapped
    parts = gapped.split("; ")
    k = next(i for i, part in enumerate(parts) if GAP in part)
    head = parts[0].split(": ", 1)[0] + ": " if k > 0 and ": " in parts[0] else ""
    return ("" if k == 0 else head + "… ") + parts[k] + (" …" if k < len(parts) - 1 else "")


def question_for(c: Candidate, s: Sentence, lang: str) -> str:
    meaning = definition(c, s)
    if meaning:
        first = meaning.split()[0]
        form = "purpose" if first.casefold() in ("для", "for") else "verb" if verb_like(first) else "noun"
        if not (len(first) > 1 and first[1:2].isupper()):    # "API …" keeps its capitals, "Послідовність" not
            meaning = meaning[:1].lower() + meaning[1:]
        return DEFINITION_TEMPLATES[lang][form].format(d=meaning)
    rest = s.text[s.toks[c.j][2]:].strip().rstrip(".!;:")
    first, _, tail = rest.partition(" ")
    # Ukrainian needs a verb next ("Додай Rig Builder на корінь …" made "Хто на корінь …?"); English small words
    # after a capitalised subject are its verb often enough ("became", "led")
    if c.kind in ("thing", "person") and _subject(c, s) and "→" not in s.text and (
            verb_like(first) or lang == "en" and (first in _EN_VERBS or not stop(first))):
        if lang == "en":
            first = _SINGULAR.get(first, first)
        names = all(capital(w) for w in c.text.split()) and not (lang == "uk" and _LATIN.search(c.text))
        who = "person" if c.kind == "person" and (c.sure >= 0.8 or names) else "thing"
        return f"{FRONT[lang][who]} {first} {tail}".rstrip() + "?"
    start, end = s.toks[c.i][1], s.toks[c.j][2]
    if c.i == 0 or (c.i == 1 and s.toks[0][0].casefold() in ARTICLES):
        start = s.toks[0][1]           # "The _____ was …", not "_____ Bastille"
    gapped = _clause((s.text[:start] + GAP + s.text[end:]).strip())
    kind = "date" if _DATE.match(c.text) and not re.fullmatch(r"\d{1,3}", c.text) else \
        "number" if re.fullmatch(r"[−-]?\d+(?:[.,]\d+)?", c.text) else "blank"
    return GAP_TEMPLATES[lang][kind].format(s=gapped)


def _shape(text: str) -> tuple[bool, bool]:
    words = [w for w in text.split() if w[:1].isalpha()]
    return (bool(words) and all(capital(w) for w in words), any(is_number(w) for w in text.split()))


def _ending(text: str) -> str:
    last = text.split()[-1].casefold() if text.split() else ""
    return last[-2:] if len(last) > 4 else ""


def wrong_options(answer: Candidate, pool: list[Candidate], sentences: list[Sentence], lang: str,
                  rng: random.Random, terms: Collection[str] = ()) -> list[str]:
    """Three wrong options of the same kind and shape as the answer, from other sentences of the material.
    terms: the terms other definitions define; for a term they are the best wrong options."""
    from ..generator import _overlaps, _prefixes, _stems   # the app's own checks; late (generator imports us)

    home = sentences[answer.sentence].text.casefold()
    caps, number = _shape(answer.text)
    caps = caps and answer.i > 0           # capitals at the start of a sentence say nothing
    n_words = len(answer.text.split())
    spread = 0 if number else 1            # "August 1789" is no wrong option for "1794"
    verb = any(verb_like(w) for w in answer.text.split())
    prefixes = _prefixes(answer.text)
    ranked = []
    is_term = answer.text in terms
    for c in pool:
        if c.sentence == answer.sentence or c.text.casefold() in home:
            continue
        if is_term and c.text in terms and not _overlaps(c.text, answer.text, prefixes) \
                and not _stems(c.text) & _stems(answer.text):
            ranked.append((10 + rng.random(), c.text))
            continue
        if c.kind != answer.kind:
            continue
        c_caps, c_number = _shape(c.text)
        if c_number != number or (caps and not c_caps) or abs(len(c.text.split()) - n_words) > spread:
            continue
        if any(verb_like(w) for w in c.text.split()) != verb:
            continue                    # "Клітинна мембрана контролює" is no wrong option for "Рибосоми"
        if _overlaps(c.text, answer.text, prefixes):
            continue
        bonus = (1.0 if lang == "uk" and _ending(c.text) == _ending(answer.text) else 0.0) \
            + (0.5 if len(c.text.split()) == n_words else 0.0) \
            + (1.5 if sentences[c.sentence].topic == sentences[answer.sentence].topic else 0.0)
        ranked.append((c.score + bonus + rng.random() * 0.5, c.text))
    ranked.sort(reverse=True)
    picked: list[str] = []
    for _, text in ranked:
        if all(text.casefold() != p.casefold() and not _overlaps(text, p, _prefixes(p)) for p in picked):
            picked.append(text)
        if len(picked) == 3:
            break
    if len(picked) < 3 and number:
        picked += _numbers(answer.text, picked, rng)[:3 - len(picked)]
    return picked


def _numbers(answer: str, taken: list[str], rng: random.Random) -> list[str]:
    """Near but wrong numbers for a number answer: 1789 -> 1787, 1793, …; 46 -> 23, 69, …"""
    m = re.search(r"\d+", answer)
    if m is None or len(m.group()) > 9:
        return []
    value = int(m.group())
    if 1000 <= value <= 2100:
        steps = [d for d in range(-12, 13) if d]
        options = [value + d for d in rng.sample(steps, 6)]
    else:
        options = [max(1, round(value * f)) for f in (0.5, 1.5, 2, 0.75, 3, 1.25)] + [value + 1, value + 2]
    out = []
    for v in options:
        text = answer[:m.start()] + str(v) + answer[m.end():]
        if v != value and text not in out and text not in taken:
            out.append(text)
    return out


ALTERNATIVES = 4      # phrases of a sentence tried on "Regenerate" when the best one was asked already


def questions(chunks: list[Chunk], title: str, settings: Settings, avoid: Collection[str] = ()) -> list[dict] | None:
    """Questions for a file, or None when the network's weights are missing."""
    from ..generator import _key, card, cards_to_questions, language    # late: generator imports this module

    if network.load() is None:
        return None
    sentences = _statements(chunks)
    if not sentences:
        return []
    material = "\n".join(c.text for c in chunks)
    lang = language(material)
    per_sentence = scored(sentences, title)
    rng = random.Random(f"{title}:{len(avoid)}")
    old = {_key(q) for q in avoid}
    total = max(1, settings.questions_per_chunk * max(1, len(batches(chunks))))

    per_sentence = [[c for c in group if not _label(c, sentences[k])] for k, group in enumerate(per_sentence)]
    # a definition's term first in its sentence: "Як називається …?" is the clearest question
    for k, group in enumerate(per_sentence):
        group.sort(key=lambda c: (definition(c, sentences[k]) is None, -c.score))
    terms = {group[0].text for k, group in enumerate(per_sentence) if group and definition(group[0], sentences[k])}
    pool = [c for group in per_sentence for c in group[:6]]     # each sentence's best phrases: wrong options
    # definitions first, then each sentence's best phrase; on "Regenerate" (avoid) a question the user already
    # had gives way to the sentence's next best phrase, so the file really gets new questions
    best = [(group, k) for k, group in enumerate(per_sentence) if group]
    best.sort(key=lambda pair: (pair[0][0].text not in terms, -pair[0][0].score))
    labels = sorted({s.location for s in sentences})
    cards, used = [], set()
    for group, k in best:
        if len(cards) >= total:
            break
        s = sentences[k]
        for c in group[:ALTERNATIVES if old else 1]:
            if c.text.casefold() in used or len(c.text) < 2:
                continue
            question = question_for(c, s, lang)
            if _key(question) in old:
                continue
            made = card({"question": question, "answer": c.text, "explanation": s.text, "location": s.location,
                         "context": context(c, s),
                         "wrong_answers": wrong_options(c, pool, sentences, lang, rng, terms)}, title, labels)
            if made is None:
                continue
            cards.append(made)
            used.add(c.text.casefold())
            break
    items = cards_to_questions(cards, material, lang, settings, rng)
    for item in items:
        item["level"] = difficulty.EASY        # the question uses the sentence's own words
    log.info("Own network: %d questions from %d statements of %s", len(items), len(sentences), title)
    return items
