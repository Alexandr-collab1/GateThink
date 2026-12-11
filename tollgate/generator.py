"""Turn extracted material into questions: AI (local Ollama or Claude) when available, a built-in generator otherwise."""

from __future__ import annotations

import logging
import random
import re
from collections import Counter
from typing import Callable, Collection

from . import llm
from .config import Settings
from .extract import Chunk, batches

log = logging.getLogger(__name__)


def _split_counts(n: int, choice_ratio: float) -> tuple[int, int]:
    n_choice = round(n * min(max(choice_ratio, 0.0), 1.0))
    return n - n_choice, n_choice


def _clean(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().rstrip(".")


def _stems(text: str) -> set[str]:
    """Word beginnings, so different word forms still match (мітохондрії / мітохондрій)."""
    return {w.casefold()[:5] for w in _WORD.findall(text) if len(w) >= 3}


def grounded(answer: str, material: str) -> bool:
    """Is the answer actually in the material? Catches facts a small model made up."""
    words = [w for w in _WORD.findall(answer) if len(w) >= 3]
    if not words:   # numbers, symbols, very short answers: must appear literally
        return answer.casefold() in material.casefold()
    stems = _stems(material)
    hits = sum(1 for w in words if w.casefold()[:5] in stems)
    return hits == len(words) if len(words) <= 2 else hits / len(words) >= 0.66


def _loose(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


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
    question, answer = _clean(item.get("question")), _clean(item.get("answer"))
    if not question or not answer:
        return None
    wrong = []
    max_words = max(4, len(answer.split()) + 2)   # whole sentences as distractors make the answer obvious
    for w in item.get("wrong_answers") or []:
        w = _clean(w)
        if (w and len(w.split()) <= max_words and w.casefold() != answer.casefold()
                and w.casefold() not in {x.casefold() for x in wrong}):
            wrong.append(w)
    location = place(item.get("location"), labels)
    return {"question": question, "answer": answer, "wrong": wrong[:3],
            "explanation": _clean(item.get("explanation")) or None,
            "source": f"{title} · {location}" if location else title}


def cards_to_questions(cards: list[dict], material: str, lang: str, settings: Settings,
                       rng: random.Random) -> list[dict]:
    """Keep cards that match the material, then turn them into tests and typed-answer questions."""
    kept = [c for c in cards if grounded(c["answer"], material) and language(c["question"]) == lang]
    _, n_choice = _split_counts(len(kept), settings.choice_ratio)
    items = []
    for c in kept:
        base = {"question": c["question"], "answer": c["answer"], "explanation": c["explanation"], "source": c["source"]}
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


def _self_checked(settings: Settings, material: str, cards: list[dict]) -> list[dict]:
    """Small local models sometimes pair a question with the wrong fact: let the model re-check its cards."""
    try:
        verdicts = llm.verify_cards(settings, material, cards)
    except llm.LLMError as e:
        log.warning("Self-check failed (%s); keeping the cards", e)
        return cards
    kept = [c for c, ok in zip(cards, verdicts) if ok]
    if len(kept) < len(cards):
        log.info("Self-check removed %d of %d cards", len(cards) - len(kept), len(cards))
    return kept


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
    return overlap >= 0.8 or (overlap >= 0.5 and _clean(a["answer"]).casefold() == _clean(b["answer"]).casefold())


def fresh(items: list[dict], avoid: Collection[str]) -> list[dict]:
    """Drop repeated questions and those the user already had; keep the old ones if nothing new is left
    (better than no questions). Repeats are common when several files of a folder state the same fact."""
    unique: list[dict] = []
    for item in items:
        if not any(_key(item["question"]) == _key(u["question"]) or same_fact(item, u) for u in unique):
            unique.append(item)
    old = {_key(q) for q in avoid}
    new = [i for i in unique if _key(i["question"]) not in old]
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
            local = llm.mode(settings) == "local"     # once per file, not per part
            for done, group in enumerate(groups):
                if progress:
                    progress(done, len(groups))
                material = "\n\n".join(f"[{c.location}]\n{c.text}" for c in group)
                lang = language(material)
                # ask a small local model for a few extra cards: the self-check removes some
                n = settings.questions_per_chunk + (2 if local else 0)
                raw = llm.generate_questions(settings, subject, title, material, n, lang, avoid=avoid,
                                             combined=combined)
                labels = [c.location for c in group]
                cards = [c for c in (card(r, title, labels) for r in raw) if c]
                cards = [c for c in cards if not exercise(c["question"], material)]
                if cards and local:
                    cards = _self_checked(settings, material, cards)
                items.extend(cards_to_questions(cards, material, lang, settings, rng))
            if items:
                return fresh(items, avoid), "local AI" if local else "claude", None
            note = "the AI made no usable questions — used the built-in generator"
        except llm.LLMError as e:
            log.warning("AI generation failed for %s (%s); using the built-in generator", title, e)
            note = f"{e} — used the built-in generator"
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


def demo_questions(lang: str) -> list[dict]:
    return DEMO_QUESTIONS_UK if lang == "uk" else DEMO_QUESTIONS
