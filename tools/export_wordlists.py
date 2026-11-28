#!/usr/bin/env python3
"""Exportiert die geprüften Wortlisten für die Browser-Version (docs/).

GitHub Pages kann weder Python noch Hunspell ausführen. Deshalb wird hier
einmalig jedes Wort aus ``wordfreq`` gegen das Hunspell-Wörterbuch und die
Filter aus ``anagram.py`` geprüft. Das Ergebnis landet als kleine TSV-Datei in
``docs/data/<sprache>.tsv``:

    Anzeigeform <TAB> Zipf-Häufigkeit [<TAB> n]

``n`` markiert Eigennamen (nur in Sprachen ohne großgeschriebene Nomen), damit
die Webseite sie wie ``--namen`` ein- und ausblenden kann.

Aufruf:  python3 tools/export_wordlists.py            # de und en
         python3 tools/export_wordlists.py de fr      # bestimmte Sprachen
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from anagram import (NOUN_CAPITALIZING, find_dictionary, load_lexicon,  # noqa: E402
                     load_spellchecker, validate)

MIN_ZIPF = 2.5
MIN_LEN = 2


def export(lang: str, out_dir: str) -> str:
    path = find_dictionary(lang)
    if not path:
        raise SystemExit(f"Kein Hunspell-Wörterbuch für '{lang}' gefunden (siehe README).")
    checker = load_spellchecker(path)
    lines = []
    seen = set()
    for word, z in load_lexicon(lang, MIN_ZIPF, MIN_LEN).items():
        form = validate(word, z, lang, checker, allow_names=True)
        if form is None or form in seen:
            continue
        seen.add(form)
        is_name = form != word and lang not in NOUN_CAPITALIZING
        lines.append(f"{form}\t{z:.2f}" + ("\tn" if is_name else ""))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"{lang}.tsv")
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return f"{out}: {len(lines)} Wörter ({os.path.getsize(out) // 1024} KB), Wörterbuch {os.path.basename(path)}"


def main() -> None:
    langs = sys.argv[1:] or ["de", "en"]
    out_dir = os.path.join(ROOT, "docs", "data")
    for lang in langs:
        print(export(lang, out_dir), flush=True)


if __name__ == "__main__":
    main()
