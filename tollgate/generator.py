"""Turn extracted material into questions: AI (local Ollama or Claude) when available; otherwise Tollgate's own small
neural network (tollgate/neural), and the template generator below if its weights are missing."""

from __future__ import annotations

import difflib
import logging
import random
import re
import unicodedata
from collections import Counter
from typing import Callable, Collection

from . import difficulty, llm
from .config import Settings
from .extract import Chunk, batches

log = logging.getLogger(__name__)


def _split_counts(n: int, choice_ratio: float) -> tuple[int, int]:
    n_choice = round(n * min(max(choice_ratio, 0.0), 1.0))
    return n - n_choice, n_choice


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")


def _stems(text: str) -> set[str]:
    return {w.casefold()[:5] for w in _WORD.findall(text) if len(w) >= 3}


def _prefixes(text: str) -> set[str]:
    """3-5 letter beginnings of every word: lets different word forms match (make / makes, ядро / ядрі)."""
    words = [w.casefold() for w in _WORD.findall(text) if len(w) >= 3]
    return {w[:k] for w in words for k in (3, 4, 5) if k <= len(w)}


def _found(word: str, prefixes: set[str]) -> bool:
    """Ukrainian endings are 1-3 letters (білки / білків, містить / містять): compare word beginnings."""
    word = word.casefold()
    return word[:3 if len(word) <= 4 else 4 if len(word) <= 7 else 5] in prefixes


def _words(text: str, skip_common: bool = False) -> list[str]:
    return [w for w in _WORD.findall(text) if len(w) >= 3 and not (skip_common and w.casefold() in STOPWORDS)]


def grounded(answer: str, material: str) -> bool:
    """Is the answer actually in the material? Catches facts a small model made up."""
    words = _words(answer, skip_common=True) or _words(answer)
    if not words:   # numbers, formulas, symbols: the numbers, or the text without spaces, must be there
        numbers = re.findall(r"\d+(?:[.,]\d+)?", answer)
        numbers = [n for n in numbers if len(n) > 1] or numbers     # "9.8 m/s^2": the 2 is an exponent
        if numbers:
            return all(n in material for n in numbers)
        return _loose(answer).replace(" ", "") in _loose(material).replace(" ", "")
    prefixes = _prefixes(material)
    vocabulary: list[str] | None = None

    def found(word: str) -> bool:
        nonlocal vocabulary
        if _found(word, prefixes):
            return True
        if vocabulary is None:
            vocabulary = list({w.casefold() for w in _words(material)})
        # small models misspell words they copy (целулоза / целюлоза, білоків / білків)
        return bool(difflib.get_close_matches(word.casefold(), vocabulary, n=1, cutoff=0.75))

    hits = sum(1 for w in words if found(w))
    return hits == len(words) if len(words) <= 2 else hits / len(words) >= 0.66


def _windows(material: str, size: int = 3) -> list[str]:
    """Overlapping runs of a few sentences or lines (PDF text breaks sentences across lines)."""
    parts = [p for p in re.split(r"(?<=[.!?;:])\s+|\n+", material) if p.strip()]
    return [" ".join(parts[i:i + size]) for i in range(max(1, len(parts) - size + 1))]


def _parts(quote: str) -> list[str]:
    """The sentences of a card's quote (a hard card quotes two)."""
    return [p for p in re.split(r"(?<=[.!?])\s+|\n+", quote or "") if len(_words(p)) >= 2]


def _in(words: set[str], prefixes: set[str]) -> float:
    return sum(_found(w, prefixes) for w in words) / len(words) if words else 0.0


def supported(c: dict, material: str) -> bool:
    """The card's answer and its question must come from the same place(s) in the material.

    A small model often pairs a question with an answer from somewhere else, or quotes a sentence
    that is not there. grounded() alone only checks that the answer appears anywhere.
    A hard card quotes two sentences that may be far apart: each must be in the material, the answer in one of them.
    """
    parts = _parts(c.get("explanation") or "")
    if len(parts) >= 2:
        return _supported_parts(c, parts[:3], material)
    if c.get("explanation") and not grounded(c["answer"], c["explanation"]):
        # "To reduce the cost of borrowing" for "...because higher rates make borrowing more expensive":
        # an answer retold in the model's own words can turn the fact around
        return False
    quote = set(w.casefold() for w in _words(c.get("explanation") or ""))
    asked = set(w.casefold() for w in _words(c["question"], skip_common=True))
    for window in _windows(material):
        if not grounded(c["answer"], window):
            continue
        prefixes = _prefixes(window)
        if quote and sum(_found(w, prefixes) for w in quote) / len(quote) < 0.7:   # the quoted sentence is not here
            continue
        if asked and not any(_found(w, prefixes) for w in asked):   # the question is about something else
            continue
        return True
    return False


def _supported_parts(c: dict, parts: list[str], material: str) -> bool:
    windows = _windows(material)
    prefixes = [_prefixes(w) for w in windows]
    found: list[list[int]] = []
    for part in parts:
        words = {w.casefold() for w in _words(part)}
        hits = [i for i, p in enumerate(prefixes) if _in(words, p) >= 0.7]
        if not hits:
            return False                            # a quoted sentence that is not in the material
        found.append(hits)
    if not any(grounded(c["answer"], part) and any(grounded(c["answer"], windows[i]) for i in hits)
               for part, hits in zip(parts, found)):
        return False                                # the answer is not in what was quoted
    near = set().union(*(prefixes[i] for hits in found for i in hits))
    asked = {w.casefold() for w in _words(c["question"], skip_common=True)}
    if asked and not any(_found(w, near) for w in asked):
        return False
    # the question must use the fact of the answer's own sentence, not only the other one: "What targets a specific
    # pathogen in the adaptive immune system? -> Lymphocytes" takes all its words from "The adaptive immune system
    # ... targets one specific pathogen" and borrows the answer from "Lymphocytes are the white blood cells of ..."
    home = holder(c)
    others = _prefixes(" ".join(p for p in parts if p != home))
    answer = _prefixes(c["answer"])
    own = {w.casefold() for w in _words(home, skip_common=True)
           if w.casefold() not in QUESTION_FRAME and not _found(w, others) and not _found(w, answer)}
    return not own or any(_found(w, _prefixes(c["question"])) for w in own)


# words that frame a question rather than ask about the material ("Which term ...", "Fill in the blank")
QUESTION_FRAME = set("""term terms called name named word process type kind thing following fill blank matches
description describe describes define defined definition mean means meaning refer refers example термін терміном
називається називають назва назву слово процес тип вид приклад встав пропущене відповідає опису описує означає""".split())


# questions about a cause, purpose, result or function: understanding, not recalling a term ("Why might consumers
# delay purchases during deflation?", "What effect does fever have on bacterial growth?"); "how" for a manner,
# not for an amount ("how often", "how quickly" ask for a fact)
_RELATION = re.compile(
    r"^(?:why|чому|навіщо|для чого|з якою метою)\b"
    r"|^how\b(?!\s+(?:many|much|often|quickly|fast|long|old|far|big|large|soon))"
    r"|^як\b(?!\s+(?:часто|довго|швидко|багато|скільки|давно|далеко|називається|називають))"
    r"|\bwhat (?:happens|would happen|causes|caused|triggers|leads to|makes)\b"
    r"|\bwhat (?:is|are|was) the (?:result|results|effect|effects|consequence|consequences|purpose|reason|role|function|cause)\b"
    r"|\bwhat (?:effect|role|purpose|function)\b|\bfor what purpose\b"
    r"|\bщо (?:станеться|відбувається|трапляється|спричиняє|спричинило|викликає|призводить)\b"
    r"|\b(?:яка|який|яке|які) (?:причина|наслідок|наслідки|результат|роль|функція|функцію|мета|призначення)\b"
    r"|\bяку (?:роль|функцію|мету)\b|\bяке (?:завдання|значення)\b|\bяк (?:впливає|вплине|позначається)\b",
    re.IGNORECASE)


def level_of(question: str, answer: str, quote: str) -> int:
    """How hard a question is, from its own text (deterministic; the model's own label is not trusted).

    hard   — the question uses a fact from a second quoted sentence, not the one that holds the answer
    medium — it asks why, what for, what happens or what effect (a relation, not a term), or asks one fact in
             other words (under 60% of its content words are in the answer's sentence)
    easy   — it asks a term, name, place, time or amount with the words of the answer's sentence
    """
    parts = _parts(quote) or ([quote] if _words(quote or "") else [])
    if not parts:
        return difficulty.MEDIUM
    answer_prefixes = _prefixes(answer)
    asked = {w.casefold() for w in _words(question, skip_common=True)
             if w.casefold() not in QUESTION_FRAME and not _found(w, answer_prefixes)}
    if not asked:
        return difficulty.EASY
    # the sentence with the answer as a whole phrase: "B cells" is in "B cells are lymphocytes", not in "white blood
    # cells" ("B" is too short to count as a word)
    phrase = f" {_loose(answer)} "
    home = max(parts, key=lambda p: (phrase in f" {_loose(p)} ", grounded(answer, p)))
    near = {w for w in asked if _found(w, _prefixes(home))}
    others = " ".join(p for p in parts if p is not home)
    if others and any(_found(w, _prefixes(others)) for w in asked - near):
        return difficulty.HARD
    if _RELATION.search(question.strip()):
        return difficulty.MEDIUM
    return difficulty.EASY if len(near) / len(asked) >= 0.6 else difficulty.MEDIUM


_ASK = r"(?:where|what|how|when|why|who|which|де|що|як|коли|чому|хто|який|яка|яке|які|скільки|куди|звідки)"
_TWO_QUESTIONS = re.compile(
    rf"\b{_ASK}\s+(?:and|or|і|й|та|чи)\s+{_ASK}\b"
    r"|\b(?:and|or)\s+(?:did|does|do|is|was|were|are|can|could|will|would|has|have|had)\s+(?:it|they|he|she|this|that|there|the)\b"
    r"|\b(?:і|й|та|а)\s+чи\b"
    rf"|^\W*{_ASK}\b.*\s(?:and|і|й|та)\s+{_ASK}\b", re.IGNORECASE)     # "Де відбувається X і яка органела ...?"

_QUOTES = "[]\"'«»“”„ "
# small models start answers with "use ...": the word is not in the material and gives nothing away
_FILLER = re.compile(r"^(?:використову\w*|використа\w*|застосову\w*|use|using)\s+", re.IGNORECASE)


def _loose(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def _script(letter: str) -> str:
    return unicodedata.name(letter, "").split(" ", 1)[0]       # LATIN, CYRILLIC, GREEK, ...


def garbled(text: str) -> bool:
    """A word that mixes alphabets, like "Оргάνизм": a small model's slip, never a real word.

    Words are split at hyphens and apostrophes, so "XML-файл" or "Update'і" are fine.
    """
    return any(len({_script(ch) for ch in word}) > 1 for word in re.findall(r"[^\W\d_]+", text))


def place(location: str, labels: Collection[str]) -> str:
    """Map the model's location to one of the material's real [labels].

    Models copy the brackets ("[a.pdf · page 3]"), move them ("[a.pdf] page 3") or name only the page
    when the material comes from several files. Unknown places become "" rather than a made-up source.
    """
    location = _clean(location).strip("[] ")
    if not labels or location in labels:
        return location
    loose = _loose(location)
    for lab in labels:
        if _loose(lab) == loose:
            return lab
    ends = [lab for lab in labels if loose and _loose(lab).endswith(loose)]   # "page 9" -> "b.pdf · page 9"
    return ends[0] if len(ends) == 1 else ""


def card(item: dict, title: str, labels: Collection[str] = ()) -> dict | None:
    """Normalise one AI card; drop it if it is malformed. labels: the material's real [labels]."""
    question, answer = _clean(item.get("question")), _clean(item.get("answer")).strip(_QUOTES)
    answer = _FILLER.sub("", answer).strip(_QUOTES) or answer      # "Використовувати Clamp" -> "Clamp"
    if not question or not answer or garbled(answer) or ";" in answer or _TWO_QUESTIONS.search(question):
        return None     # two questions in one: "Вуглекислий газ; мітохондрії", "Де й як проходить клітинне дихання?"
    wrong = []
    max_words = max(4, len(answer.split()) + 2)   # whole sentences as distractors make the answer obvious
    explanation = _clean(item.get("explanation"))
    quoted = f" {_loose(explanation)} "
    for w in item.get("wrong_answers") or []:
        w = _clean(w).strip(_QUOTES)
        if (w and len(w.split()) <= max_words and not garbled(w) and w.casefold() != answer.casefold()
                and w.casefold() not in {x.casefold() for x in wrong}
                # in the very sentence that holds the answer it is likely right too:
                # "File → Build Profiles / Build Settings → Scenes In Build" with "Build Settings" as a wrong answer
                and not (len(w.split()) >= 2 and f" {_loose(w)} " in quoted)):
            wrong.append(w)
    answer_prefixes = _prefixes(answer)
    wrong = [w for w in wrong if not _overlaps(w, answer, answer_prefixes)]
    content = _words(answer, skip_common=True)
    if content and all(_found(w, _prefixes(question)) for w in content):
        return None                   # the question gives its answer away ("What is called inertia?" -> inertia)
    location = place(item.get("location"), labels)
    return {"question": question, "answer": answer, "wrong": wrong[:3],
            "explanation": explanation or None,
            "source": f"{title} · {location}" if location else title,
            "claimed": difficulty.LABELS.get(str(item.get("level", "")).strip().casefold()),
            "context": "\n".join(filter(None, (re.sub(r"\s+", " ", line).strip()
                                               for line in str(item.get("context") or "").splitlines()))) or None}


def _facts(chunks: list[Chunk]) -> list[tuple[str, str]]:
    """(location, sentence) for the statements of the material: no headings, no questions (exercises)."""
    facts = []
    for chunk in chunks:
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", chunk.text):
            sentence = sentence.strip().lstrip("•*·-–— ").strip()
            if sentence.startswith("#") or sentence.endswith("?") or len(_words(sentence)) < 6 or len(sentence) > 300:
                continue
            facts.append((chunk.location, sentence))
    return facts


def _terms(sentence: str) -> list[str]:
    """5-letter stems of the content words, in order (the first one is usually the sentence's subject)."""
    return list(dict.fromkeys(w.casefold()[:5] for w in _words(sentence, skip_common=True) if len(w) >= 5))


# a sentence starting with these continues the one before it ("This energy is stored in ...")
_REFERS_BACK = set("this these that those it they such its their це цей ця ці той та ті він вона воно вони такий "
                   "така таке такі його її їх".split())
# in a question they point at a sentence the student does not see: "Which molecule stores this energy?"
_POINTS_BACK = set("this these those цей ця ці цього цієї цих цим цією цьому".split())


def sentence_pairs(chunks: list[Chunk], k: int) -> list[tuple[tuple[str, str], tuple[str, str]]]:
    """Up to k pairs of sentences whose facts can be joined into one hard question: ((location, A), (location, B)).

    A pair is linked when B follows A and refers back to it ("This energy is stored in ..."), when both name the same
    rare person or thing ("Maximilien Robespierre led ..." + "Robespierre himself was executed ..."), or when the two share
    at least two terms and one of them is a rare (in at most 3 sentences) subject of one sentence: "Mitochondria
    generate most of the chemical energy ..." + "Muscle cells contain many mitochondria because they use a lot of
    energy". One shared word is no link: "membrane-bound organelles" / "the cell membrane", "molecule" /
    "molecular", the energy of photosynthesis / the energy of respiration. A sentence that refers back has no subject
    of its own. A sentence takes part in at most two pairs.
    """
    facts = _facts(chunks)
    terms = [_terms(sentence) for _, sentence in facts]
    df = Counter(t for ts in terms for t in set(ts))
    first = [(_words(sentence)[:1] or [""])[0].casefold() for _, sentence in facts]
    # names: capitalised inside a sentence ("King Louis XVI called ...", "Maximilien Robespierre led ...")
    names = [{w.casefold()[:5] for w in _words(sentence)[1:] if w[:1].isupper() and len(w) >= 4}
             for _, sentence in facts]
    subject = [ts[:1] if first[n] not in _REFERS_BACK else [] for n, ts in enumerate(terms)]
    scored = []
    for i in range(len(facts)):
        for j in range(i + 1, len(facts)):
            shared = set(terms[i]) & set(terms[j])
            if not shared or len(shared) / len(set(terms[i]) | set(terms[j])) > 0.5:   # none, or the same sentence
                continue
            subjects = set(subject[i] + subject[j])
            refers_back = j == i + 1 and facts[i][0] == facts[j][0] and first[j] in _REFERS_BACK
            named = {t for t in shared if t in names[i] | names[j] and df[t] <= 3}     # "Robespierre", "Louis"
            if not refers_back and not named and not (len(shared) >= 2 and any(t in subjects and df[t] <= 3 for t in shared)):
                continue
            score = sum((2 if t in subjects or t in named else 1) / df[t] for t in shared) + (1 if refers_back else 0)
            scored.append((score, i, j))
    scored.sort(key=lambda x: (-x[0], x[1], x[2]))
    used: Counter = Counter()
    pairs = []
    for _, i, j in scored:
        if used[i] < 2 and used[j] < 2 and len(pairs) < k:
            used.update((i, j))
            pairs.append((facts[i], facts[j]))
    return pairs


def hard_cards(raw: list[dict], pairs: list[tuple[tuple[str, str], tuple[str, str]]], title: str,
               labels: Collection[str]) -> list[dict]:
    """Cards from the model's answers to sentence_pairs(). The quote is the two sentences themselves (taken from
    the material by Python, so it cannot be made up); the source is the sentence that holds the answer."""
    cards = []
    for r in raw:
        index = r.get("pair")
        words = [w.casefold() for w in _words(str(r.get("question") or ""))]
        if not isinstance(index, int) or not 1 <= index <= len(pairs) or not words or _POINTS_BACK & set(words):
            continue                            # no pair, "-" (no sensible connection), or "this energy"
        (loc_a, a), (loc_b, b) = pairs[index - 1]
        a = a if a[-1] in ".!?" else a + "."    # so the quote splits into its two sentences again
        answer = str(r.get("answer") or "")
        c = card({"question": r.get("question"), "answer": answer, "wrong_answers": r.get("wrong_answers"),
                  "explanation": f"{a} {b}", "location": loc_a if grounded(answer, a) else loc_b, "level": "hard"},
                 title, labels)
        if c:
            cards.append(c)
    return cards


def _overlaps(wrong: str, answer: str, answer_prefixes: set[str]) -> bool:
    """"Viruses" for "Pathogens such as bacteria, viruses and fungi": a "wrong" answer inside the right one is right
    too; so is one that contains the whole right answer."""
    words = _words(wrong, skip_common=True)
    if words and all(_found(w, answer_prefixes) for w in words):
        return True
    return f" {_loose(answer)} " in f" {_loose(wrong)} "


def _sentences_of(material: str) -> list[set[str]]:
    return [_prefixes(p) for p in re.split(r"(?<=[.!?;])\s+|\n+", material) if _words(p)]


def stated(question: str, wrong: str, sentences: list[set[str]]) -> bool:
    """Does the material say this "wrong" answer about what the question asks about? Then it is not wrong.

    "What is inflation?" with "Decrease in purchasing power" ("...so inflation reduces the purchasing power of
    money"). Drops some good distractors too ("Viruses" for "What do antibiotics kill?" when the notes add "but
    have no effect on viruses"): a wrong option that is in fact right is much worse than a typed answer."""
    asked = [w for w in _words(question, skip_common=True) if w.casefold() not in QUESTION_FRAME]
    words = _words(wrong, skip_common=True)
    if not asked or not words:
        return False
    for prefixes in sentences:
        if _in({w.casefold() for w in asked}, prefixes) >= 0.6:
            hits = sum(_found(w, prefixes) for w in words)
            if hits == len(words) if len(words) <= 2 else hits / len(words) >= 0.66:
                return True
    return False


def quoted_span(answer: str, quote: str) -> str:
    """The answer as the quote writes it, when its words stand there in the same order, close together: a small
    model compresses the sentence ("modifies sorts packs" for "modifies, sorts and packages", "molecule enter")
    and the toll would show that as the right answer."""
    # every word, short ones too: dropping "B" from "B cells" or "No" from "No effect on viruses" changes the answer
    words = _WORD.findall(answer)
    if not quote or not words or any(ch.isdigit() for ch in answer):
        return answer
    tokens = list(_WORD.finditer(quote))

    def same(word: str, token: str) -> bool:
        if len(word) < 3 or len(token) < 3:
            return word.casefold() == token.casefold()
        return _found(word, _prefixes(token))

    for start in range(len(tokens)):
        if not same(words[0], tokens[start].group(0)):
            continue
        j, last = 0, None
        for k in range(start, min(len(tokens), start + len(words) + 4)):
            if same(words[j], tokens[k].group(0)):
                j, last = j + 1, k
                if j == len(words):
                    break
        if j == len(words):
            end = tokens[last].end()
            if quote.count("(", tokens[start].start(), end) > quote.count(")", tokens[start].start(), end) \
                    and quote[end:end + 1] == ")":
                end += 1                                    # "adenosine triphosphate (ATP)", not "(ATP"
            span = quote[tokens[start].start():end]
            if span.count("(") != span.count(")"):
                return answer
            if len(span.split()) <= max(4, len(answer.split())):       # typed answers are 1 to 4 words
                return span[:1].upper() + span[1:] if answer[:1].isupper() else span
    return answer


def spelled_as_quote(answer: str, quote: str, material: str = "") -> str:
    """The answer with the quote's spelling: a small model misspells words it copies ("В хлоропластих" for
    "в хлоропластах"), and the toll would show the typo as the right answer.

    A word found anywhere in the material is a real word in another form and stays: "Перетворення в глюкозу" must
    not become "в глюкози" because the quote says "енергію глюкози"."""
    if not quote:
        return answer
    words = {w.casefold(): w for w in _WORD.findall(quote) if len(w) >= 4}
    known = {w.casefold() for w in _WORD.findall(material)}

    def fix(m: re.Match) -> str:
        word = m.group(0)
        if len(word) < 4 or word.casefold() in words or word.casefold() in known:
            return word
        close = difflib.get_close_matches(word.casefold(), list(words), n=1, cutoff=0.8)
        if not close or close[0][:3] != word.casefold()[:3]:
            return word
        right = words[close[0]]
        return right[:1].upper() + right[1:] if word[:1].isupper() else right[:1].lower() + right[1:]

    return _WORD.sub(fix, answer)


def holder(c: dict) -> str:
    """The quoted sentence that holds the card's answer."""
    parts = _parts(c.get("explanation") or "") or [c.get("explanation") or ""]
    phrase = f" {_loose(c['answer'])} "
    return max(parts, key=lambda p: (phrase in f" {_loose(p)} ", grounded(c["answer"], p)))


def one_per_fact(cards: list[dict]) -> list[dict]:
    """One question per fact: no second card on the sentence that holds another card's answer, or with the same
    answer. The model asks the same sentence at several levels ("Why do central banks raise interest rates? -> to
    slow inflation" and "What do central banks raise to slow inflation? -> interest rates"), and a hard card often
    reuses the sentence of an easy one. The rarer level stays: hard, then medium, then easy; else the first card.

    Also: a small model squeezes several cards out of one sentence when it runs out of facts, and the later ones
    are usually nonsense ("ObjectPool<T>" -> "Which class? UnityEngine", "Which type? T")."""
    order = sorted(range(len(cards)), key=lambda i: (-level_of(cards[i]["question"], cards[i]["answer"],
                                                               cards[i].get("explanation") or ""), i))
    taken: list[tuple[set[str], str]] = []
    keep: set[int] = set()
    for i in order:
        c = cards[i]
        sentence = {w.casefold()[:5] for w in _words(holder(c), skip_common=True)}
        answer = _loose(c["answer"])
        if any(answer == a or (sentence and len(sentence & s) / len(sentence | s) >= 0.6) for s, a in taken):
            continue
        taken.append((sentence, answer))
        keep.add(i)
    return [c for i, c in enumerate(cards) if i in keep]


def cards_to_questions(cards: list[dict], material: str, lang: str, settings: Settings,
                       rng: random.Random) -> list[dict]:
    """Keep cards that match the material, then turn them into tests and typed-answer questions.
    Each question's difficulty is measured from its text (level_of)."""
    kept = [c for c in cards if grounded(c["answer"], material) and language(c["question"]) == lang]
    _, n_choice = _split_counts(len(kept), settings.choice_ratio)
    items = []
    for c in kept:
        base = {"question": c["question"], "answer": c["answer"], "explanation": c["explanation"], "source": c["source"],
                "level": level_of(c["question"], c["answer"], c["explanation"] or "")}
        if c.get("context"):
            base["context"] = c["context"]
        can_choice = len(c["wrong"]) == 3
        short = len(c["answer"].split()) <= 4
        made_choice = sum(1 for i in items if i["kind"] == "choice")
        if can_choice and (made_choice < n_choice or not short):
            # same capitalisation for every option, so the case never gives the answer away
            options = [o[:1].upper() + o[1:] for o in c["wrong"] + [c["answer"]]]
            base["answer"] = options[-1]
            rng.shuffle(options)
            items.append({**base, "kind": "choice", "options": options, "correct_index": options.index(base["answer"])})
        elif short:
            items.append({**base, "kind": "text"})
    return items


def _no_dash(check: str) -> str:
    """The self-check answer without quotes and a leading list dash ("- Fixed length" -> "Fixed length")."""
    return re.sub(r"^[-–—•*]+\s*", "", _clean(check).strip(_QUOTES)).strip(_QUOTES)


def agrees(card_answer: str, check: str | None) -> bool:
    """Does the model's second answer (from the quoted sentence alone) match the card's answer?"""
    if check is None:                 # no answer for this card: keep it
        return True
    check = _no_dash(check)
    if not check:                     # "-": the sentence does not answer the question
        return False
    a, b = _words(card_answer, skip_common=True), _words(check, skip_common=True)
    if not a or not b:                # numbers and symbols: compare as text
        return _loose(card_answer) in _loose(check) or _loose(check) in _loose(card_answer)
    return any(_found(w, _prefixes(check)) for w in a) or any(_found(w, _prefixes(card_answer)) for w in b)


def _one_by_one(settings: Settings, ask: Callable, items: list, results: list, which: list[int], what: str) -> None:
    """Ask again about each of `which` alone. In a list, a small model sometimes answers "-" to items it answers
    fine alone, leaves items out, or shifts every answer by one item (real run: the answer of card 2 given to card
    1, of card 3 to card 2, ...), which would throw out right cards and keep wrong ones."""
    if len(items) < 2 or not which:
        return
    log.info("%s: asking about %d of %d items one by one", what, len(which), len(items))
    for i in which:
        try:
            results[i] = ask(settings, [items[i]])[0]
        except llm.LLMError as e:
            log.warning("%s failed for one item (%s)", what, e)


def _self_checked(settings: Settings, cards: list[dict]) -> list[dict]:
    """Small local models sometimes pair a question with the wrong fact: the model answers each question
    again from the card's quoted sentence alone, and cards whose two answers differ are dropped.
    Every card that does not pass in the list is asked about alone before it is dropped (_one_by_one)."""
    try:
        checks = llm.verify_cards(settings, cards)
    except llm.LLMError as e:
        log.warning("Self-check failed (%s); keeping the cards", e)
        return cards
    _one_by_one(settings, llm.verify_cards, cards, checks,
                [i for i, (c, check) in enumerate(zip(cards, checks)) if check is None or not agrees(c["answer"], check)],
                "Self-check")
    kept = [c for c, check in zip(cards, checks) if agrees(c["answer"], check)]
    if len(kept) < len(cards):
        log.info("Self-check removed %d of %d cards", len(cards) - len(kept), len(cards))
    return kept


def links_checked(settings: Settings, cards: list[dict]) -> list[dict]:
    """A hard card may invent the link between its two sentences: "What targets a specific pathogen in the adaptive
    immune system? -> Lymphocytes" (it is the adaptive immune system that targets one pathogen; lymphocytes are
    only its cells). The model answers each hard question from the other sentence alone, the one without the
    answer: a good card gets "-" (one fact is not enough), an invented link gets a different answer and is
    dropped. Real run: that card dropped, 6 good hard cards kept (2 of 3 made-up bad ones still pass)."""
    hard = []
    for c in cards:
        parts = _parts(c.get("explanation") or "")
        if len(parts) >= 2:
            home = holder(c)
            other = " ".join(p for p in parts if p != home)
            if other:
                hard.append((c, {"question": c["question"], "answer": c["answer"], "explanation": other}))
    if not hard:
        return cards
    asked = [h for _, h in hard]
    try:
        checks = llm.verify_cards(settings, asked)
    except llm.LLMError as e:
        log.warning("Link check failed (%s); keeping the cards", e)
        return cards

    def invented(c: dict, check: str | None) -> bool:
        return check is not None and bool(_no_dash(check)) and not agrees(c["answer"], check)
    _one_by_one(settings, llm.verify_cards, asked, checks,
                [i for i, ((c, _), check) in enumerate(zip(hard, checks)) if invented(c, check)], "Link check")
    dropped = {id(c) for (c, _), check in zip(hard, checks) if invented(c, check)}
    if dropped:
        log.info("Link check removed %d of %d hard cards", len(dropped), len(hard))
    return [c for c in cards if id(c) not in dropped]


def tests_taken(settings: Settings, cards: list[dict], rng: random.Random) -> list[dict]:
    """The model takes every would-be test as a student would, with the quoted sentences in front of it, and names
    every option it finds correct. A "wrong" option it picks is removed (a synonym of the answer, "Buy fewer goods"
    next to "They spend less money"); a card whose right answer it does not pick is dropped (the question does not
    fit its answer). Real run, 18 labelled tests: 8 of 9 such options caught, 0 of 45 good ones removed, the right
    answer picked every time. Cards with fewer than 3 wrong options become typed answers anyway: not asked."""
    tests = [c for c in cards if len(c["wrong"]) == 3]
    if not tests:
        return cards
    items, order = [], []
    for c in tests:
        options = [c["answer"]] + c["wrong"]
        rng.shuffle(options)
        items.append((c["explanation"] or "", c["question"], options))
        order.append(options)
    try:
        picked = llm.correct_options(settings, items)
    except llm.LLMError as e:
        log.warning("Test check failed (%s); keeping the cards", e)
        return cards
    # anything that would change a card is asked again alone first
    _one_by_one(settings, llm.correct_options, items, picked,
                [i for i, (options, got) in enumerate(zip(order, picked))
                 if got is None or got != {options.index(tests[i]["answer"])}], "Test check")
    dropped = set()
    for c, options, got in zip(tests, order, picked):
        if got is None:
            continue
        if options.index(c["answer"]) not in got:
            dropped.add(id(c))
            continue
        right = {options[i] for i in got}
        removed = [w for w in c["wrong"] if w in right]
        if removed:
            log.info("Test check: %r is also right for %r", removed, c["question"])
            c["wrong"] = [w for w in c["wrong"] if w not in right]
    if dropped:
        log.info("Test check removed %d of %d cards", len(dropped), len(tests))
    return [c for c in cards if id(c) not in dropped]


def exercise(question: str, material: str) -> bool:
    """Is this card just one of the material's own self-test questions ("Q4.6. Humanoid or Generic?")?

    Their answers are usually far away (an answer key at the end, in another part), so a small model
    guesses them, often wrongly. Facts stated in the material make better cards anyway.
    """
    asked = _stems(question)
    if len(asked) < 3:
        return False
    for sentence in re.split(r"(?<=[.!?])\s+|\n+", material):
        if sentence.rstrip().endswith("?"):
            if len(asked & _stems(sentence)) / len(asked) >= 0.6:
                return True
    return False


def _key(question: str) -> str:
    return " ".join(_WORD.findall(question.casefold()))


def _content(question: str) -> set[str]:
    return {w.casefold()[:5] for w in _WORD.findall(question) if len(w) >= 3 and w.casefold() not in STOPWORDS}


def same_fact(a: dict, b: dict) -> bool:
    """Two cards about one fact, e.g. from two files of a combined folder:
    "What is an empty container in a scene?" / "Which object is an empty container in a scene?"."""
    x, y = _content(a["question"]), _content(b["question"])
    if not x or not y:
        return _key(a["question"]) == _key(b["question"])
    overlap = len(x & y) / len(x | y)
    if overlap >= 0.8:
        return True
    same_answer = a.get("answer") and b.get("answer") and _clean(a["answer"]).casefold() == _clean(b["answer"]).casefold()
    return overlap >= 0.5 and bool(same_answer)


def fresh(items: list[dict], avoid: Collection[str], similar_old: bool = True) -> list[dict]:
    """Drop repeated questions and those the user already had; keep the old ones if nothing new is left
    (better than no questions). Repeats are common when several files of a folder state the same fact.
    similar_old=False drops only the very same old questions: the own network's new gap in the same sentence
    looks like the old question word for word, yet asks another fact."""
    unique: list[dict] = []
    for item in items:
        if not any(_key(item["question"]) == _key(u["question"]) or same_fact(item, u) for u in unique):
            unique.append(item)
    old = [{"question": q} for q in avoid]
    new = [i for i in unique if not any(_key(i["question"]) == _key(o["question"])
                                        or (similar_old and same_fact(i, o)) for o in old)]
    return new or unique


def generate(chunks: list[Chunk], subject: str, title: str, settings: Settings,
             progress: Callable[[int, int], None] | None = None,
             avoid: Collection[str] = (), combined: bool = False) -> tuple[list[dict], str, str | None]:
    """Return (questions, generator name, note). The note says why AI was not used, if it failed.

    progress(done, total) is called before each part of the file goes to the AI.
    avoid: the file's previous questions, when the user asked for (or earned) new ones.
    combined: the chunks come from several files of one folder (their labels name the file).
    """
    if not chunks:
        return [], "none", None
    note = None
    if llm.available(settings):
        try:
            items: list[dict] = []
            rng = random.Random(f"{title}:{len(avoid)}")
            groups = batches(chunks)
            current = llm.mode(settings)              # once per file, not per part
            local = current == "local"
            two_facts = current in ("local", "direct")    # the Tollgate server has no request for hard cards
            for done, group in enumerate(groups):
                if progress:
                    progress(done, len(groups))
                material = "\n\n".join(f"[{c.location}]\n{c.text}" for c in group)
                lang = language(material)
                # ask a small local model for a few extra cards: the checks remove some
                n = settings.questions_per_chunk + (2 if local else 0)
                raw = llm.generate_questions(settings, subject, title, material, n, lang, avoid=avoid,
                                             combined=combined)
                if local and len(raw) < n // 2:
                    # small models sometimes stop after a card or two: one more try, a little less deterministic
                    raw += llm.generate_questions(settings, subject, title, material, n, lang, avoid=avoid,
                                                  combined=combined, temperature=0.5)
                labels = [c.location for c in group]
                cards = [c for c in (card(r, title, labels) for r in raw) if c]
                pairs = sentence_pairs(group, max(1, settings.questions_per_chunk // 2)) if two_facts else []
                if pairs:
                    try:
                        hard = llm.generate_hard_cards(settings, [(a, b) for (_, a), (_, b) in pairs], lang)
                        cards += hard_cards(hard, pairs, title, labels)
                    except llm.LLMError as e:       # the easy and medium cards are still good
                        log.warning("Hard cards failed for %s (%s)", title, e)
                cards = [c for c in cards if supported(c, material) and not exercise(c["question"], material)
                         and "?" not in (c["explanation"] or "")]      # an exercise quoted as the "fact"
                sentences = _sentences_of(material)
                for c in cards:
                    c["answer"] = spelled_as_quote(quoted_span(c["answer"], holder(c)), c["explanation"] or "", material)
                    c["wrong"] = [w for w in c["wrong"] if not stated(c["question"], w, sentences)]
                cards = one_per_fact(fresh(cards, ())) if cards else cards
                if cards and local:
                    cards = links_checked(settings, _self_checked(settings, cards))
                if cards and current in ("local", "direct"):     # the Tollgate server has no such request
                    cards = tests_taken(settings, cards, rng)
                made = cards_to_questions(cards, material, lang, settings, rng)
                log.info("Levels asked by the model %s, measured %s",
                         Counter(c.get("claimed") for c in cards), Counter(i["level"] for i in made))
                items.extend(made)
            if items:
                return fresh(items, avoid), "local AI" if local else "claude", None
            note = "the AI made no usable questions — used the built-in generator"
        except llm.LLMError as e:
            log.warning("AI generation failed for %s (%s); using the built-in generator", title, e)
            note = f"{e} — used the built-in generator"
    from .neural import qgen       # Tollgate's own small network: no Ollama needed
    items = qgen.questions(chunks, title, settings, avoid)
    if items:
        return fresh(items, avoid, similar_old=False), "neural", note
    return fresh(offline_questions(chunks, title, settings, avoid), avoid), "offline", note


# ---------------------------------------------------------------- offline generator

STOPWORDS = set("""
a an the and or but if then than that this these those there their they them its it's is are was were be been being
have has had do does did of in on at to for from by with about into over after before between through during without
which who whom whose what when where why how all any each few more most other some such no nor not only own same so
very can will just should could would may might must also often usually because while however therefore thus
і й та а але або що це цей ця ці той та те ті як коли де чому який яка яке які для від до на в у з із зі по при про
над під між через без після перед також тому тобто бути є був була було були має мають може можуть дуже лише
""".split())

_WORD = re.compile(r"[^\W\d_][\w'’-]*", re.UNICODE)


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", text)
    return [s.strip() for s in parts if 50 <= len(s.strip()) <= 240 and len(s.split()) >= 7]


def _keywords(text: str) -> Counter:
    words = [w.strip("'’-") for w in _WORD.findall(text)]
    return Counter(w for w in words if len(w) >= 5 and w.casefold() not in STOPWORDS)


def _match_case(word: str, like: str) -> str:
    """Give a distractor the same capitalisation as the answer, so the case does not give it away."""
    if like.islower():
        return word.lower()
    if like[:1].isupper() and like[1:].islower():
        return word[:1].upper() + word[1:].lower()
    return word


def _blank(sentence: str, word: str) -> str:
    return re.sub(rf"\b{re.escape(word)}\b", "_____", sentence, count=1)


TEMPLATES = {
    "en": {"term": "Which term matches this description: “{d}”?", "what": "What is {t}?",
           "blank": "Fill in the blank: “{s}”"},
    "uk": {"term": "Який термін відповідає опису: «{d}»?", "what": "Що таке {t}?",
           "blank": "Встав пропущене слово: «{s}»"},
}

# "Term — definition", "Term: definition", "• Term - definition" (typical for slides and notes)
_DEF_LINE = re.compile(r"^[\s•*·\-–\d.)]*(?P<term>[^\n:—–.!?]{2,50}?)\s*(?:—|–|:|\s-\s)\s*(?P<def>[^\n]{15,260})$", re.M)
# "Mitochondria are the organelles that ...", "Фотосинтез — це процес ...", "Атом є найменшою ..."
_DEF_SENTENCE = re.compile(
    r"^(?P<term>[^\W\d_][\w'’-]*(?:\s+[\w'’-]+){0,3}?)\s*(?:[—–-]\s*)?"
    r"(?:is|are|means|refers to|це|є|означає)\s+(?P<def>.{12,240}?)[.;!]?$",
    re.UNICODE,
)


def language(text: str) -> str:
    letters = [ch for ch in text if ch.isalpha()]
    cyrillic = sum(1 for ch in letters if "Ѐ" <= ch <= "ӿ")
    return "uk" if letters and cyrillic / len(letters) > 0.3 else "en"


def _soft_case(term: str) -> str:
    """'Клітина' -> 'клітина' inside a sentence; acronyms like 'GDP' or 'АТФ' stay as they are."""
    return term[:1].lower() + term[1:] if term[1:].islower() else term


def _clean_definition(definition: str, term: str) -> str:
    definition = definition.strip().rstrip(".;,")
    definition = re.sub(r"^(?:це|є|is|are|means)\s+", "", definition, flags=re.IGNORECASE)
    # do not give the answer away inside the description
    definition = re.sub(rf"\b{re.escape(term)}\b", "…", definition, flags=re.IGNORECASE)
    return definition[:1].upper() + definition[1:]


def definitions(chunks: list[Chunk]) -> list[tuple[str, str, str]]:
    """(term, definition, location) pairs found in the material."""
    found: dict[str, tuple[str, str, str]] = {}
    for chunk in chunks:
        candidates = [(m.group("term"), m.group("def")) for m in _DEF_LINE.finditer(chunk.text)]
        for sentence in re.split(r"(?<=[.!?])\s+|\n+", chunk.text):
            match = _DEF_SENTENCE.match(sentence.strip())
            if match:
                candidates.append((match.group("term"), match.group("def")))
        for term, definition in candidates:
            term = term.strip(" \t-–—•*·")
            words = term.split()
            if not 1 <= len(words) <= 5 or len(term) < 3 or term.casefold() in STOPWORDS:
                continue
            if words[0].casefold() in {"the", "a", "an", "this", "it", "they", "він", "вона", "воно", "вони", "це"}:
                continue
            key = term.casefold()
            if key not in found:
                found[key] = (term, _clean_definition(definition, term), chunk.location)
    return list(found.values())


def _definition_questions(pairs: list[tuple[str, str, str]], title: str, lang: str,
                          n_text: int, n_choice: int, rng: random.Random,
                          skip: Collection[str] = ()) -> list[dict]:
    """skip: question keys (see _key) the user already had."""
    t = TEMPLATES[lang]
    items: list[dict] = []
    order = pairs[:]
    rng.shuffle(order)
    for i, (term, definition, location) in enumerate(order):
        if len(items) >= n_choice + n_text:
            break
        source = f"{title} · {location}"
        others = [p for p in pairs if p[0] != term]
        n_choice_now = sum(1 for q in items if q["kind"] == "choice")
        n_text_now = sum(1 for q in items if q["kind"] == "text")
        if n_choice_now < n_choice and len(others) >= 3:
            picks = rng.sample(others, 3)
            if i % 2 == 0:   # definition -> pick the term
                options = [p[0] for p in picks] + [term]
                question, answer = t["term"].format(d=definition), term
            else:            # term -> pick the definition
                options = [p[1][:140] for p in picks] + [definition[:140]]
                question, answer = t["what"].format(t=_soft_case(term)), definition[:140]
            if len({o.casefold() for o in options}) == 4 and _key(question) not in skip:
                rng.shuffle(options)
                items.append({"kind": "choice", "question": question, "answer": answer, "options": options,
                              "correct_index": options.index(answer), "explanation": f"{term} — {definition}",
                              "source": source})
                continue
        if n_text_now < n_text and _key(t["term"].format(d=definition)) not in skip:
            items.append({"kind": "text", "question": t["term"].format(d=definition), "answer": term,
                          "explanation": f"{term} — {definition}", "source": source})
    return items


def offline_questions(chunks: list[Chunk], title: str, settings: Settings,
                      avoid: Collection[str] = ()) -> list[dict]:
    """Questions from definitions found in the material, topped up with fill-in-the-blank ones.

    Questions in avoid are skipped, so other facts and sentences get their turn.
    """
    rng = random.Random(f"{title}:{len(avoid)}" if avoid else title)
    old = {_key(q) for q in avoid}
    all_text = "\n".join(c.text for c in chunks)
    lang = language(all_text)
    freq = _keywords(all_text)
    vocabulary = [w for w, _ in freq.most_common(200)]
    total = max(1, settings.questions_per_chunk * max(1, len(batches(chunks))))
    n_text, n_choice = _split_counts(total, settings.choice_ratio)

    items = _definition_questions(definitions(chunks), title, lang, n_text, n_choice, rng, skip=old)
    n_text -= sum(1 for q in items if q["kind"] == "text")
    n_choice -= sum(1 for q in items if q["kind"] == "choice")

    candidates = []
    for chunk in chunks:
        for sentence in _sentences(chunk.text):
            words = [w for w in _WORD.findall(sentence) if w.casefold() not in STOPWORDS and len(w) >= 5]
            if not words:
                continue
            # prefer longer words that recur in the material (likely key terms)
            word = max(words, key=lambda w: (min(freq[w], 4), len(w)))
            candidates.append((sentence, word, chunk.location))
    rng.shuffle(candidates)

    used: set[str] = {q["answer"].casefold() for q in items}
    made = {"text": 0, "choice": 0}
    for sentence, word, location in candidates:
        if word.casefold() in used:
            continue
        want_choice = made["choice"] < n_choice
        want_text = made["text"] < n_text
        if not (want_choice or want_text):
            break
        question = TEMPLATES[lang]["blank"].format(s=_blank(sentence, word))
        if _key(question) in old:
            continue
        source = f"{title} · {location}"
        in_sentence = {w.casefold() for w in _WORD.findall(sentence)}
        distractors = [_match_case(w, word) for w in vocabulary
                       if w.casefold() not in in_sentence and abs(len(w) - len(word)) <= 4]
        distractors = list(dict.fromkeys(distractors))   # drop duplicates, keep order
        if want_choice and len(distractors) >= 3:
            options = rng.sample(distractors[:30], 3) + [word]
            rng.shuffle(options)
            items.append({"kind": "choice", "question": question, "answer": word, "options": options,
                          "correct_index": options.index(word), "explanation": sentence, "source": source})
            made["choice"] += 1
        elif want_text:
            items.append({"kind": "text", "question": question, "answer": word,
                          "explanation": sentence, "source": source})
            made["text"] += 1
        else:
            continue
        used.add(word.casefold())
    for item in items:          # built-in questions repeat the material's own words
        item["level"] = difficulty.EASY
    return items


# ---------------------------------------------------------------- demo set

DEMO_QUESTIONS = [
    {"kind": "text", "question": "Which organelle produces most of a cell’s ATP?", "answer": "mitochondria",
     "explanation": "Cellular respiration in the mitochondria makes most of the cell’s ATP.",
     "source": "Demo · Cell Biology"},
    {"kind": "choice", "question": "What does GDP measure?",
     "answer": "The total value of final goods and services produced in a country in a year",
     "options": ["The total value of final goods and services produced in a country in a year",
                 "The amount of money the central bank keeps in reserve",
                 "The average change in prices of consumer goods",
                 "The difference between a country’s exports and imports"],
     "correct_index": 0, "explanation": "GDP adds up the market value of all final goods and services.",
     "source": "Demo · Macroeconomics"},
    {"kind": "text", "question": "Translate into Spanish: “to remember”", "answer": "recordar",
     "explanation": "“Recordar” means to remember.", "source": "Demo · Spanish"},
    {"kind": "choice", "question": "Which two study techniques were rated “high utility” in Dunlosky et al. (2013)?",
     "answer": "Practice testing and distributed practice",
     "options": ["Highlighting and rereading", "Practice testing and distributed practice",
                 "Summarization and imagery", "Keyword mnemonic and rereading"],
     "correct_index": 1, "explanation": "Only practice testing and distributed practice got the top rating.",
     "source": "Demo · Learning science"},
    {"kind": "text", "question": "What is the chemical symbol for sodium?", "answer": "Na",
     "explanation": "Sodium’s symbol Na comes from its Latin name, natrium.", "source": "Demo · Chemistry"},
    {"kind": "choice", "question": "In which year did World War II end?", "answer": "1945",
     "options": ["1918", "1939", "1945", "1953"], "correct_index": 2,
     "explanation": "The war ended in 1945, in Europe in May and in Asia in September.",
     "source": "Demo · History"},
]

DEMO_QUESTIONS_UK = [
    {"kind": "text", "question": "Яка органела виробляє більшість АТФ у клітині?", "answer": "мітохондрії",
     "explanation": "Клітинне дихання в мітохондріях дає клітині більшість АТФ.", "source": "Демо · Біологія"},
    {"kind": "choice", "question": "Що вимірює ВВП?",
     "answer": "Ринкову вартість усіх кінцевих товарів і послуг країни за рік",
     "options": ["Ринкову вартість усіх кінцевих товарів і послуг країни за рік",
                 "Обсяг грошей у резервах центрального банку",
                 "Середню зміну цін на споживчі товари",
                 "Різницю між експортом та імпортом країни"],
     "correct_index": 0, "explanation": "ВВП додає ринкову вартість усіх кінцевих товарів і послуг.",
     "source": "Демо · Економіка"},
    {"kind": "text", "question": "Перекладіть англійською: «пам'ятати»", "answer": "remember",
     "explanation": "«To remember» означає «пам'ятати».", "source": "Демо · Англійська"},
    {"kind": "choice", "question": "Які дві техніки навчання Dunlosky et al. (2013) визнали найкориснішими?",
     "answer": "Самоперевірка і розподілене повторення",
     "options": ["Виділення маркером і перечитування", "Самоперевірка і розподілене повторення",
                 "Конспектування і уявні образи", "Мнемоніка і перечитування"],
     "correct_index": 1, "explanation": "Лише самоперевірка і розподілене повторення отримали найвищу оцінку.",
     "source": "Демо · Як учитися"},
    {"kind": "text", "question": "Який хімічний символ натрію?", "answer": "Na",
     "explanation": "Символ Na походить від латинської назви natrium.", "source": "Демо · Хімія"},
    {"kind": "choice", "question": "У якому році Україна проголосила незалежність?", "answer": "1991",
     "options": ["1989", "1990", "1991", "1996"], "correct_index": 2,
     "explanation": "Акт проголошення незалежності України ухвалено 24 серпня 1991 року.", "source": "Демо · Історія"},
]


# so the demo shows every level: same order in both languages
DEMO_LEVELS = [difficulty.EASY, difficulty.MEDIUM, difficulty.EASY, difficulty.HARD, difficulty.MEDIUM, difficulty.EASY]
for _set in (DEMO_QUESTIONS, DEMO_QUESTIONS_UK):
    for _item, _level in zip(_set, DEMO_LEVELS):
        _item["level"] = _level


def demo_questions(lang: str) -> list[dict]:
    return DEMO_QUESTIONS_UK if lang == "uk" else DEMO_QUESTIONS


def demo_level(question: str) -> int:
    return next((q["level"] for q in DEMO_QUESTIONS + DEMO_QUESTIONS_UK if q["question"] == question), difficulty.MEDIUM)
