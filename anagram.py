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


def rate(score: float) -> str:
    if score >= 70:
        return "sehr sinnvoll"
    if score >= 50:
        return "sinnvoll"
    if score >= 30:
        return "möglich"
    return "schwach"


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
    return round(max(0.0, min(100.0, base / ZIPF_FULL_SCORE * 100)), 1)


def find_anagrams(
    phrase: str,
    lang: str = "de",
    max_words: int = 2,
    min_zipf: float = 2.5,
    min_len: int = 2,
    expand_umlauts: bool = False,
    include_input: bool = False,
    exclude: set[str] | None = None,
    min_score: float = 0.0,
    timeout: float = 20.0,
    spellchecker: SpellChecker | None = None,
) -> tuple[list[Anagram], bool]:
    """Sucht Anagramme. Gibt (Ergebnisse sortiert nach Sinn, vollständig?) zurück."""
    target = normalize(phrase, expand_umlauts)
    if not target:
        return [], True
    exclude = {normalize(w, expand_umlauts) for w in (exclude or set())}
    target_count = Counter(target)
    letters = sorted(target_count)
    target_vec = tuple(target_count[c] for c in letters)

    # 1) Kandidaten: echte Wörter, deren Buchstaben in der Eingabe enthalten sind.
    best: dict[str, tuple[str, float]] = {}  # normalisiert -> (Anzeigeform, zipf)
    for word, z in load_lexicon(lang, min_zipf, min_len).items():
        key = normalize(word, expand_umlauts)
        if len(key) < min_len or len(key) > len(target) or key in exclude:
            continue
        c = Counter(key)
        if any(c[ch] > target_count.get(ch, 0) for ch in c):
            continue
        if spellchecker is not None:
            form = spellchecker.correct_form(word)
            if form is None:
                continue
            word = form
        elif not short_word_ok(word, z):
            continue
        if key not in best or z > best[key][1]:
            best[key] = (word, z)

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
            results.append(Anagram(" ".join(words), words, s, rate(s), zipfs))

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
    p.add_argument("-l", "--lang", default="de", help="Sprache (de, en, fr, …), Standard: de")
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
    p.add_argument("--dict", help="Pfad zu einem Hunspell-Wörterbuch (ohne .dic/.aff)")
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

    spellchecker = None
    if not args.no_dict:
        path = args.dict or find_dictionary(args.lang)
        if path:
            spellchecker = load_spellchecker(path)
        else:
            print(f"Hinweis: kein Hunspell-Wörterbuch für '{args.lang}' gefunden, prüfe nur "
                  "über Worthäufigkeit (siehe README).", file=sys.stderr)

    results, complete = find_anagrams(
        phrase, lang=args.lang, max_words=args.max_words, min_zipf=args.min_zipf,
        min_len=args.min_len, expand_umlauts=args.umlaute, include_input=args.include_input,
        exclude=exclude, min_score=args.min_score, timeout=args.timeout,
        spellchecker=spellchecker)
    shown = results if args.top == 0 else results[: args.top]

    if args.format == "json":
        json.dump({"input": phrase, "total": len(results), "complete": complete,
                   "results": [asdict(a) for a in shown]}, sys.stdout, ensure_ascii=False, indent=2)
        print()
    elif args.format == "csv":
        w = csv.writer(sys.stdout)
        w.writerow(["rang", "anagramm", "sinn_score", "bewertung", "zipf"])
        for i, a in enumerate(shown, 1):
            w.writerow([i, a.text, a.score, a.rating, " ".join(f"{z:.2f}" for z in a.zipf)])
    else:
        letters = len(normalize(phrase, args.umlaute))
        source = os.path.basename(spellchecker.path) if spellchecker else "nur Häufigkeit"
        print(f'Anagramme für "{phrase}" ({letters} Buchstaben, Sprache: {args.lang}, '
              f'max. {args.max_words} Wörter, Wörterbuch: {source})')
        if not shown:
            print("Keine Anagramme aus echten Wörtern gefunden.")
        else:
            width = max(len("Anagramm"), *(len(a.text) for a in shown))
            print(f"{'Rang':>4}  {'Anagramm':<{width}}  {'Sinn':>5}  Bewertung")
            print(f"{'-' * 4}  {'-' * width}  {'-' * 5}  {'-' * 13}")
            for i, a in enumerate(shown, 1):
                print(f"{i:>4}  {a.text:<{width}}  {a.score:>5.1f}  {a.rating}")
            print(f"\n{len(shown)} von {len(results)} sinnvollen Anagrammen angezeigt.")
        if not complete:
            print(f"Hinweis: Suche nach {args.timeout:g} s abgebrochen, Liste ist unvollständig "
                  "(--timeout erhöhen oder --max-words senken).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
