# Anagramm-Generator mit Sinn-Bewertung (Deutsch & Englisch)

Erzeugt aus einem Wort oder einer Wortgruppe alle Anagramme, **filtert alles heraus,
was keine echten Wörter ergibt**, und listet den Rest **sortiert danach, wie viel Sinn
er ergibt**.

```
$ python3 anagram.py Morgenstern
Anagramme für "Morgenstern" (11 Buchstaben, Sprache: de, max. 2 Wörter, Wörterbuch: de_DE)
Rang  Anagramm       Sinn  Bewertung
----  ------------  -----  -------------
   1  morgen ernst   74.6  sehr sinnvoll
   2  Monster gern   61.7  sinnvoll
   3  gestern Norm   60.6  sinnvoll
   4  streng enorm   57.2  sinnvoll
   ...
```

```
$ python3 anagram.py "the eyes" -l en
Anagrams of "the eyes" (7 letters, language: en, max. 2 words, dictionary: en_US)
Rank  Anagram   Sense  Rating
----  --------  -----  ---------------
   1  they see   90.3  very meaningful
   ...

$ python3 anagram.py Lampe -l de,en
Rang  Anagramm  Sprache   Sinn  Bewertung
----  --------  -------  -----  ---------------
   1  Ampel     de        66.2  sinnvoll
   2  maple     en        64.3  sinnvoll
   3  ample     en        61.8  sinnvoll
   ...
```

## So funktioniert's

1. **Wortschatz:** Alle Wörter der Sprache aus [`wordfreq`](https://github.com/rspeer/wordfreq)
   mit ihrer Häufigkeit (Zipf-Skala: ≈7 = „und“, ≈4 = „Ampel“, <2,5 = sehr selten).
2. **Echtheitsprüfung:** Jedes Wort wird zusätzlich gegen ein Hunspell-Rechtschreibwörterbuch
   (`de_DE`, wie in LibreOffice/Firefox) geprüft. So fallen Abkürzungen („pm“, „gr“),
   Tippfehler und englische Wörter („green“, „maple“) heraus, und Nomen werden
   korrekt großgeschrieben. Zusätzlich gibt es pro Sprache eine Liste echter
   Zwei-Buchstaben-Wörter und gängiger Abkürzungen, die Wörterbücher fälschlich akzeptieren.
3. **Suche:** Alle Kombinationen aus bis zu `--max-words` Wörtern, die genau die Buchstaben
   der Eingabe verbrauchen. Die Eingabe selbst und reine Zerlegungen
   („Kinderzimmer“ → „Kinder Zimmer“) werden ausgelassen.
4. **Sinn-Score (0–100):** Mittel der Worthäufigkeiten, wobei das seltenste Wort stark
   zählt; Abzug für jedes zusätzliche Wort und für sehr kurze Füllwörter.
   | Score | Bewertung |
   |------:|-----------|
   | ≥ 70  | sehr sinnvoll |
   | ≥ 50  | sinnvoll |
   | ≥ 30  | möglich |
   | < 30  | schwach |

## Sprachen

| `-l` | Wirkung |
|------|---------|
| `de` (Standard) | Deutsch, Wörterbuch `de_DE` |
| `en` | Englisch, Wörterbuch `en_US`, Ausgabe auf Englisch. Eigennamen (nur großgeschrieben gültig, z. B. „Len“, „Atwood“) werden ausgefiltert; `--namen` lässt sie zu |
| `de,en` | Beide Sprachen: jedes Anagramm stammt vollständig aus **einer** Sprache (keine Mischsätze wie „Ampel me“), die Spalte *Sprache* zeigt `de`, `en` oder `de+en` |

Andere Sprachen (`fr`, `es`, `it`, …) funktionieren ebenfalls, sofern ein Hunspell-Wörterbuch
installiert ist. Mit `--ui de|en` lässt sich die Ausgabesprache unabhängig wählen.

## Installation

```bash
pip install -r requirements.txt
# deutsches Rechtschreibwörterbuch (empfohlen):
sudo apt-get install hunspell-de-de hunspell-en-us   # Debian/Ubuntu
# macOS: de_DE.dic/.aff z. B. aus LibreOffice nach ~/Library/Spelling kopieren
```

Alternativ können `de_DE.dic` und `de_DE.aff` in einen Ordner `dicts/` neben `anagram.py`
gelegt werden. Ohne Wörterbuch läuft das Tool auch, prüft dann aber nur über die
Häufigkeit (mit strengeren Regeln für kurze Wörter).

## Benutzung

```bash
python3 anagram.py Lampe                    # Ampel, Palme
python3 anagram.py "Angela Merkel" -w 3     # bis zu 3 Wörter pro Anagramm
python3 anagram.py Regen -w 1               # nur Ein-Wort-Anagramme
python3 anagram.py Erdbeere --min-score 50  # nur „sinnvoll“ und besser
python3 anagram.py Bär -u                   # ä/ö/ü/ß = ae/oe/ue/ss
python3 anagram.py dormitory -l en          # Englisch: dirty room
python3 anagram.py "Clint Eastwood" -l en -w 3 --namen
python3 anagram.py Regen -l de,en           # gerne (de), green (en), Genre (de+en)
python3 anagram.py Regen -f json            # Ausgabe als JSON (oder -f csv)
```

| Option | Bedeutung |
|--------|-----------|
| `-w, --max-words N` | Höchstzahl Wörter pro Anagramm (Standard 2) |
| `-n, --top N` | Anzahl angezeigter Ergebnisse (Standard 30, `0` = alle) |
| `--min-score S` | Nur Ergebnisse ab Sinn-Score S |
| `--min-zipf Z` | Mindesthäufigkeit eines Wortes (Standard 2,5; höher = nur geläufige Wörter) |
| `--min-len N` | Mindestlänge eines Wortes (Standard 2) |
| `-l, --lang L` | Sprache(n): `de`, `en`, `de,en`, … |
| `--namen` | Eigennamen zulassen (nicht für Deutsch, dort sind Nomen ohnehin groß) |
| `--ui de\|en` | Sprache der Ausgabe |
| `-u, --umlaute` | Umlaute ausschreiben |
| `--include-input` | Das Eingabewort selbst mit anzeigen |
| `--exclude-file F` | Wörter aus Datei F (eins pro Zeile) nie verwenden, z. B. unerwünschte Begriffe |
| `--dict PFAD` / `--no-dict` | Eigenes Hunspell-Wörterbuch (je Sprache einmal angeben) / ohne Wörterbuch |
| `--timeout S` | Maximale Suchzeit (lange Eingaben mit vielen Wörtern) |
| `-f table\|json\|csv` | Ausgabeformat |

## Web-Version (GitHub Pages)

Der Ordner [`docs/`](docs/) enthält eine Browser-Version, die ohne Server läuft:
Suche und Bewertung sind in JavaScript nachgebaut (`docs/anagram.js`), die mit Hunspell
geprüften Wortlisten liegen fertig in `docs/data/*.tsv`.

**Einschalten:** Auf GitHub unter *Settings → Pages → Build and deployment* als
*Source* „Deploy from a branch“ wählen, den Branch und den Ordner **`/docs`** auswählen,
*Save*. Nach ein bis zwei Minuten ist die Seite unter
`https://<benutzer>.github.io/anagram-generator/` erreichbar.

Links lassen sich teilen, z. B. `…/anagram-generator/?q=Morgenstern&l=de&w=2`.

**Wortlisten neu erzeugen** (nach Änderungen an den Filtern in `anagram.py`, dauert ca. 2 Min.):

```bash
python3 tools/export_wordlists.py          # docs/data/de.tsv und en.tsv
```

**Lokal testen:** `python3 -m http.server -d docs` und http://localhost:8000 öffnen
(direkt als Datei geöffnet können Browser die Wortlisten nicht laden).

## Tests

```bash
python3 -m unittest discover -s tests -v
```

`tests/test_web_parity.py` vergleicht dabei die Ergebnisse der Web-Version (über Node.js)
mit denen von `anagram.py`.
