#!/usr/bin/env python3
"""Anagramm-Generator mit Sinn-Bewertung.

Erzeugt aus einem Wort oder einer Wortgruppe alle Anagramme, die aus echten
Wörtern bestehen, und sortiert sie danach, wie viel "Sinn" sie ergeben.

Zwei Quellen entscheiden, ob ein Wort "echt" ist:

* ``wordfreq`` liefert die Worthäufigkeit (Zipf-Skala). Ein Buchstabensalat
  kommt in keinem Text vor und fällt heraus; ein gebräuchliches Wort bekommt
  einen hohen Sinn-Wert, ein seltenes einen niedrigen.
* Ein Hunspell-Rechtschreibwörterbuch (z. B. ``de_DE``, wie in LibreOffice)
  filtert Abkürzungen, Tippfehler und fremdsprachige Wörter heraus und liefert
  die richtige Groß-/Kleinschreibung (Nomen werden großgeschrieben).
"""
from __future__ import annotations

import argparse
import csv
import glob
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from functools import lru_cache
from itertools import permutations

from wordfreq import iter_wordlist, zipf_frequency

UMLAUTS = {"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"}

# Zipf-Wert, ab dem ein Wort als "sehr gebräuchlich" gilt (≈ 1x pro 10.000 Wörter).
ZIPF_FULL_SCORE = 6.0


def normalize(text: str, expand_umlauts: bool = False) -> str:
    """Kleinbuchstaben, nur Buchstaben; optional ä→ae, ö→oe, ü→ue, ß→ss."""
    text = text.lower()
    if expand_umlauts:
        text = "".join(UMLAUTS.get(c, c) for c in text)
    return "".join(c for c in text if c.isalpha())


DICT_DIRS = [
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "dicts"),
    os.path.expanduser("~/Library/Spelling"),
    "/Library/Spelling",
    "/usr/share/hunspell",
    "/usr/share/myspell/dicts",
    "/usr/share/myspell",
    "/usr/local/share/hunspell",
    "/opt/homebrew/share/hunspell",
]


def find_dictionary(lang: str) -> str | None:
    """Sucht ein Hunspell-Wörterbuch (Pfad ohne .dic/.aff) für die Sprache."""
    preferred = [f"{lang}_{lang.upper()}", "en_US" if lang == "en" else None, lang]
    for d in DICT_DIRS:
        for name in filter(None, preferred):
            base = os.path.join(d, name)
            if os.path.exists(base + ".dic") and os.path.exists(base + ".aff"):
                return base
        for dic in sorted(glob.glob(os.path.join(d, f"{lang}_*.dic"))):
            base = dic[:-4]
            if os.path.exists(base + ".aff"):
                return base
    return None


class SpellChecker:
    """Hunspell-Prüfung; liefert die korrekte Schreibweise oder None."""

    def __init__(self, path: str):
        from spylls.hunspell import Dictionary  # erst bei Bedarf laden
        self.path = path
        self._dict = Dictionary.from_files(path)
        self._cache: dict[str, str | None] = {}
        self._stems: set[str] | None = None

    @property
    def stems(self) -> set[str]:
        """Grundformen, die wörtlich im Wörterbuch stehen (ohne Ableitungen)."""
        if self._stems is None:
            self._stems = {w.stem for w in self._dict.dic.words}
        return self._stems

    def correct_form(self, word: str) -> str | None:
        if word not in self._cache:
            form = None
            for candidate in (word, word[:1].upper() + word[1:]):
                if self._dict.lookup(candidate):
                    form = candidate
                    break
            self._cache[word] = form
        return self._cache[word]


@lru_cache(maxsize=8)
def load_spellchecker(path: str) -> SpellChecker:
    return SpellChecker(path)


# Echte Zwei-Buchstaben-Wörter. Rechtschreibwörterbücher akzeptieren auch
# Abkürzungen wie "st", "mr", "tv", "co"; die sind kein Anagramm-Material.
SHORT_WORDS = {
    "de": set("ab am an da du eh ei er es im in ja je ob oh so um wo zu öl po ur".split()),
    "en": set("am an as at be by do go he hi if in is it me my no of oh ok on or ox so to up us we "
              "ax ex ah eh ha ho id lo ma pa ye yo ow um uh".split()),
}

# Abkürzungen, die Rechtschreibwörterbücher trotzdem als Wort akzeptieren.
ABBREVIATIONS = {
    "en": set("etc inc ltd isl int sec tel lin cpl sgt mph kph lbs hrs yds pct viz".split()),
}

# Englisches Hunspell erzeugt aus kurzen Stämmen per Endung leicht Pseudowörter
# ("el" -> "els", "li" -> "lis"). Dreibuchstabige Wörter müssen dort daher
# wörtlich im Wörterbuch stehen.
STRICT_THREE_LETTER = {"en"}

# Sprachen, in denen Nomen großgeschrieben werden. Anderswo heißt "nur groß gültig":
# Eigenname (Len, Atwood, Edison) – wird standardmäßig ausgefiltert.
NOUN_CAPITALIZING = {"de", "lb"}

TEXTS = {
    "de": {
        "ratings": ("sehr sinnvoll", "sinnvoll", "möglich", "schwach"),
        "header": 'Anagramme für "{phrase}" ({letters} Buchstaben, Sprache: {lang}, '
                  'max. {max_words} Wörter, Wörterbuch: {source})',
        "freq_only": "nur Häufigkeit",
        "none": "Keine Anagramme aus echten Wörtern gefunden.",
        "cols": ("Rang", "Anagramm", "Sinn", "Bewertung"),
        "lang_col": "Sprache",
        "shown": "{shown} von {total} sinnvollen Anagrammen angezeigt.",
        "timeout": "Hinweis: Suche nach {t:g} s abgebrochen, Liste ist unvollständig "
                   "(--timeout erhöhen oder --max-words senken).",
        "no_dict": "Hinweis: kein Hunspell-Wörterbuch für '{lang}' gefunden, prüfe nur "
                   "über Worthäufigkeit (siehe README).",
    },
    "en": {
        "ratings": ("very meaningful", "meaningful", "possible", "weak"),
        "header": 'Anagrams of "{phrase}" ({letters} letters, language: {lang}, '
                  'max. {max_words} words, dictionary: {source})',
        "freq_only": "frequency only",
        "none": "No anagrams made of real words found.",
        "cols": ("Rank", "Anagram", "Sense", "Rating"),
        "lang_col": "Lang",
        "shown": "Showing {shown} of {total} meaningful anagrams.",
        "timeout": "Note: search stopped after {t:g} s, list is incomplete "
                   "(raise --timeout or lower --max-words).",
        "no_dict": "Note: no Hunspell dictionary found for '{lang}', checking by word "
                   "frequency only (see README).",
    },
}


def parse_langs(lang: str | list[str]) -> list[str]:
    """"de", "de,en" oder ["de", "en"] -> ["de", "en"]."""
    if isinstance(lang, str):
        lang = lang.replace("+", ",").split(",")
    return [l.strip().lower() for l in lang if l.strip()]


def validate(word: str, z: float, lang: str, checker: "SpellChecker | None",
             allow_names: bool) -> str | None:
    """Echtes Wort? Gibt die korrekte Schreibweise zurück, sonst None."""
    if len(word) == 2 and lang in SHORT_WORDS and word not in SHORT_WORDS[lang]:
        return None
    if word in ABBREVIATIONS.get(lang, ()):
        return None
    if checker is None:
        return word if short_word_ok(word, z) else None
    form = checker.correct_form(word)
    if form is None:
        return None
    if len(word) == 3 and lang in STRICT_THREE_LETTER and form not in checker.stems:
        return None
    if form != word and not allow_names and lang not in NOUN_CAPITALIZING:
        return None
    return form


def short_word_ok(word: str, z: float) -> bool:
    """Ohne Wörterbuch: kurze Wörter nur, wenn sie sehr häufig sind
    (filtert Abkürzungen wie "pm", "gr", "ep")."""
    if len(word) <= 2:
        return z >= 5.0
    if len(word) == 3:
        return z >= 4.0
    return True


@lru_cache(maxsize=8)
def load_lexicon(lang: str, min_zipf: float, min_len: int) -> dict[str, float]:
    """Alle echten Wörter einer Sprache ab einer Mindesthäufigkeit.

    ``iter_wordlist`` liefert die Wörter nach Häufigkeit absteigend, daher kann
    abgebrochen werden, sobald die Mindesthäufigkeit unterschritten wird.
    """
    lexicon: dict[str, float] = {}
    for word in iter_wordlist(lang, "large"):
        z = zipf_frequency(word, lang)
        if z < min_zipf:
            break
        if word.isalpha() and len(word) >= min_len:
            lexicon[word] = z
    return lexicon


@dataclass
class Anagram:
    text: str
    words: list[str]
    score: float          # Sinn-Score 0–100
    rating: str           # Klartext-Bewertung
    zipf: list[float] = field(default_factory=list)
    lang: str = ""


def rate(score: float, ui: str = "de") -> str:
    labels = TEXTS.get(ui, TEXTS["de"])["ratings"]
    for limit, label in zip((70, 50, 30), labels):
        if score >= limit:
            return label
    return labels[-1]


def sense_score(words: list[str], zipfs: list[float]) -> float:
    """Wie viel Sinn ergibt die Wortfolge? (0–100)

    * Basis: Mittelwert der Worthäufigkeiten, das seltenste Wort zieht stark nach
      unten (ein einziges obskures Wort macht das Anagramm unverständlich).
    * Jedes zusätzliche Wort kostet Punkte: ein einzelnes Wort ist ein klarer
      Begriff, drei lose Wörter ergeben selten einen.
    * Sehr kurze Wörter (≤ 2 Buchstaben) sind oft nur Füllsel und kosten Punkte.
    """
    n = len(words)
    base = 0.6 * (sum(zipfs) / n) + 0.4 * min(zipfs)
    base -= 0.8 * (n - 1)
    base -= 0.5 * sum(1 for w in words if len(w) <= 2)
    s = max(0.0, min(100.0, base / ZIPF_FULL_SCORE * 100))
    return math.floor(s * 10 + 0.5) / 10  # kaufmännisch runden, wie docs/anagram.js


def find_anagrams(
    phrase: str,
    lang: str | list[str] = "de",
    max_words: int = 2,
    min_zipf: float = 2.5,
    min_len: int = 2,
    expand_umlauts: bool = False,
    include_input: bool = False,
    exclude: set[str] | None = None,
    min_score: float = 0.0,
    timeout: float = 20.0,
    spellcheckers: dict[str, SpellChecker] | None = None,
    allow_names: bool = False,
    ui: str = "de",
) -> tuple[list[Anagram], bool]:
    """Sucht Anagramme. Gibt (Ergebnisse sortiert nach Sinn, vollständig?) zurück.

    ``lang`` kann mehrere Sprachen enthalten ("de,en"): dann zählt ein Wort,
    wenn es in mindestens einer davon echt ist. ``spellcheckers`` ordnet jeder
    Sprache ihr Hunspell-Wörterbuch zu; fehlt es, wird nur über Häufigkeit geprüft.
    """
    langs = parse_langs(lang)
    if len(langs) > 1:
        # Jede Sprache für sich suchen: keine deutsch-englischen Mischsätze.
        merged: dict[tuple[str, ...], Anagram] = {}
        complete = True
        for lg in langs:
            found, ok = find_anagrams(
                phrase, lg, max_words, min_zipf, min_len, expand_umlauts, include_input,
                exclude, min_score, timeout / len(langs), spellcheckers, allow_names, ui)
            complete &= ok
            for a in found:
                k = tuple(sorted(w.lower() for w in a.words))
                if k not in merged:
                    merged[k] = a
                else:
                    other = merged[k]
                    a.lang = other.lang = f"{other.lang}+{lg}"
                    if a.score > other.score:
                        merged[k] = a
        results = sorted(merged.values(), key=lambda a: (-a.score, len(a.words), a.text))
        return results, complete

    target = normalize(phrase, expand_umlauts)
    if not target:
        return [], True
    exclude = {normalize(w, expand_umlauts) for w in (exclude or set())}
    target_count = Counter(target)
    letters = sorted(target_count)
    target_vec = tuple(target_count[c] for c in letters)

    # 1) Kandidaten: echte Wörter, deren Buchstaben in der Eingabe enthalten sind.
    best: dict[str, tuple[str, float]] = {}  # normalisiert -> (Anzeigeform, zipf)
    for lg in langs:
        checker = (spellcheckers or {}).get(lg)
        for word, z in load_lexicon(lg, min_zipf, min_len).items():
            key = normalize(word, expand_umlauts)
            if len(key) < min_len or len(key) > len(target) or key in exclude:
                continue
            if key in best and best[key][1] >= z:
                continue
            c = Counter(key)
            if any(c[ch] > target_count.get(ch, 0) for ch in c):
                continue
            form = validate(word, z, lg, checker, allow_names)
            if form is not None:
                best[key] = (form, z)

    # Länger zuerst, dann häufiger: gute Treffer werden früh gefunden.
    cands = sorted(best.items(), key=lambda kv: (-len(kv[0]), -kv[1][1], kv[0]))
    vecs = [tuple(Counter(k)[c] for c in letters) for k, _ in cands]
    lengths = [len(k) for k, _ in cands]
    by_signature: dict[str, list[int]] = defaultdict(list)
    for i, (k, _) in enumerate(cands):
        by_signature["".join(sorted(k))].append(i)

    input_words = sorted(w for w in (normalize(x, expand_umlauts) for x in phrase.split()) if w)
    results: list[Anagram] = []
    deadline = time.monotonic() + timeout
    complete = True

    def emit(indices: list[int]) -> None:
        keys = [cands[i][0] for i in indices]
        if not include_input and is_trivial(keys):
            return
        words = [cands[i][1][0] for i in indices]
        zipfs = [cands[i][1][1] for i in indices]
        s = sense_score(words, zipfs)
        if s >= min_score:
            results.append(Anagram(" ".join(words), words, s, rate(s, ui), zipfs, langs[0]))

    def is_trivial(keys: list[str]) -> bool:
        """Eingabe selbst oder nur zerlegt (Kinderzimmer -> Kinder Zimmer)."""
        if sorted(keys) == input_words:
            return True
        joined = "".join(input_words)
        return any("".join(p) in (target, joined) for p in permutations(keys))

    def remaining_signature(vec: tuple[int, ...]) -> str:
        return "".join(c * n for c, n in zip(letters, vec))

    # 2) Rekursive Suche; Indizes nicht-fallend => keine Permutations-Duplikate.
    def search(start: int, remaining: tuple[int, ...], left: int, chosen: list[int]) -> None:
        nonlocal complete
        if not complete:
            return
        if time.monotonic() > deadline:
            complete = False
            return
        # Letztes erlaubtes Wort: direkt über die Buchstabensignatur nachschlagen.
        for i in by_signature.get(remaining_signature(remaining), ()):
            if i >= start:
                emit(chosen + [i])
        if len(chosen) + 1 >= max_words:
            return
        for i in range(start, len(cands)):
            if lengths[i] >= left:      # muss Platz für mindestens ein weiteres Wort lassen
                continue
            if left - lengths[i] < min_len:
                continue
            vec = vecs[i]
            if any(v > r for v, r in zip(vec, remaining)):
                continue
            search(i, tuple(r - v for r, v in zip(remaining, vec)), left - lengths[i], chosen + [i])

    search(0, target_vec, len(target), [])
    results.sort(key=lambda a: (-a.score, len(a.words), a.text))
    return results, complete


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="Anagramme erzeugen, nach Sinn bewerten und Nicht-Wörter herausfiltern.")
    p.add_argument("phrase", nargs="+", help="Wort oder Wortgruppe")
    p.add_argument("-l", "--lang", default="de",
                   help="Sprache(n): de, en, de,en (gemischt), fr, …; Standard: de")
    p.add_argument("--ui", choices=sorted(TEXTS),
                   help="Sprache der Ausgabe (Standard: erste Sprache von --lang)")
    p.add_argument("--namen", "--names", dest="names", action="store_true",
                   help="Eigennamen zulassen (Englisch u. a.; im Deutschen nicht unterscheidbar)")
    p.add_argument("-w", "--max-words", type=int, default=2,
                   help="Höchstzahl Wörter pro Anagramm (Standard: 2)")
    p.add_argument("-n", "--top", type=int, default=30, help="Anzahl angezeigter Ergebnisse (0 = alle)")
    p.add_argument("--min-zipf", type=float, default=2.5,
                   help="Mindesthäufigkeit eines Wortes (Zipf, Standard 2.5; höher = strenger)")
    p.add_argument("--min-len", type=int, default=2, help="Mindestlänge eines Wortes (Standard: 2)")
    p.add_argument("--min-score", type=float, default=0.0, help="Nur Ergebnisse ab diesem Sinn-Score")
    p.add_argument("-u", "--umlaute", action="store_true",
                   help="ä/ö/ü/ß wie ae/oe/ue/ss behandeln")
    p.add_argument("--include-input", action="store_true", help="Eingabewort selbst mit anzeigen")
    p.add_argument("--exclude-file", help="Datei mit Wörtern (eins pro Zeile), die nie erscheinen sollen")
    p.add_argument("--dict", action="append", metavar="PFAD",
                   help="Pfad zu einem Hunspell-Wörterbuch (ohne .dic/.aff), je Sprache einmal "
                        "in der Reihenfolge von --lang")
    p.add_argument("--no-dict", action="store_true",
                   help="Kein Rechtschreibwörterbuch verwenden (nur Worthäufigkeit)")
    p.add_argument("--timeout", type=float, default=20.0, help="Maximale Suchzeit in Sekunden")
    p.add_argument("-f", "--format", choices=["table", "json", "csv"], default="table")
    args = p.parse_args(argv)

    phrase = " ".join(args.phrase)
    exclude: set[str] = set()
    if args.exclude_file:
        with open(args.exclude_file, encoding="utf-8") as fh:
            exclude = {line.strip() for line in fh if line.strip() and not line.startswith("#")}

    langs = parse_langs(args.lang)
    ui = args.ui or (langs[0] if langs and langs[0] in TEXTS else "de")
    t = TEXTS[ui]
    spellcheckers: dict[str, SpellChecker] = {}
    if not args.no_dict:
        given = args.dict or []
        for i, lg in enumerate(langs):
            path = given[i] if i < len(given) else find_dictionary(lg)
            if path:
                spellcheckers[lg] = load_spellchecker(path)
            else:
                print(t["no_dict"].format(lang=lg), file=sys.stderr)

    results, complete = find_anagrams(
        phrase, lang=langs, max_words=args.max_words, min_zipf=args.min_zipf,
        min_len=args.min_len, expand_umlauts=args.umlaute, include_input=args.include_input,
        exclude=exclude, min_score=args.min_score, timeout=args.timeout,
        spellcheckers=spellcheckers, allow_names=args.names, ui=ui)
    shown = results if args.top == 0 else results[: args.top]

    if args.format == "json":
        json.dump({"input": phrase, "total": len(results), "complete": complete,
                   "results": [asdict(a) for a in shown]}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    elif args.format == "csv":
        w = csv.writer(sys.stdout)
        w.writerow(["rang", "anagramm", "sinn_score", "bewertung", "sprache", "zipf"])
        for i, a in enumerate(shown, 1):
            w.writerow([i, a.text, a.score, a.rating, a.lang, " ".join(f"{z:.2f}" for z in a.zipf)])
    else:
        letters = len(normalize(phrase, args.umlaute))
        source = "+".join(os.path.basename(c.path) for c in spellcheckers.values()) or t["freq_only"]
        print(t["header"].format(phrase=phrase, letters=letters, lang="+".join(langs),
                                 max_words=args.max_words, source=source))
        if not shown:
            print(t["none"])
        else:
            rank, name, sense, rating = t["cols"]
            width = max(len(name), *(len(a.text) for a in shown))
            multi = len(langs) > 1
            lw = max(len(t["lang_col"]), *(len(a.lang) for a in shown)) if multi else 0
            lcol = (lambda x: f"  {x:<{lw}}") if multi else (lambda x: "")
            print(f"{rank:>4}  {name:<{width}}{lcol(t['lang_col'])}  {sense:>5}  {rating}")
            print(f"{'-' * 4}  {'-' * width}{lcol('-' * lw)}  {'-' * 5}  {'-' * 15}")
            for i, a in enumerate(shown, 1):
                print(f"{i:>4}  {a.text:<{width}}{lcol(a.lang)}  {a.score:>5.1f}  {a.rating}")
            print("\n" + t["shown"].format(shown=len(shown), total=len(results)))
        if not complete:
            print(t["timeout"].format(t=args.timeout))
    return 0


if __name__ == "__main__":
    sys.exit(main())
