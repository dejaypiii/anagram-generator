# Anagramm-Generator mit Sinn-Bewertung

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

## So funktioniert's

1. **Wortschatz:** Alle Wörter der Sprache aus [`wordfreq`](https://github.com/rspeer/wordfreq)
   mit ihrer Häufigkeit (Zipf-Skala: ≈7 = „und“, ≈4 = „Ampel“, <2,5 = sehr selten).
2. **Echtheitsprüfung:** Jedes Wort wird zusätzlich gegen ein Hunspell-Rechtschreibwörterbuch
   (`de_DE`, wie in LibreOffice/Firefox) geprüft. So fallen Abkürzungen („pm“, „gr“),
   Tippfehler und englische Wörter („green“, „maple“) heraus, und Nomen werden
   korrekt großgeschrieben.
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

## Installation

```bash
pip install -r requirements.txt
# deutsches Rechtschreibwörterbuch (empfohlen):
sudo apt-get install hunspell-de-de        # Debian/Ubuntu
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
python3 anagram.py listen -l en             # Englisch (Wörterbuch en_US)
python3 anagram.py Regen -f json            # Ausgabe als JSON (oder -f csv)
```

| Option | Bedeutung |
|--------|-----------|
| `-w, --max-words N` | Höchstzahl Wörter pro Anagramm (Standard 2) |
| `-n, --top N` | Anzahl angezeigter Ergebnisse (Standard 30, `0` = alle) |
| `--min-score S` | Nur Ergebnisse ab Sinn-Score S |
| `--min-zipf Z` | Mindesthäufigkeit eines Wortes (Standard 2,5; höher = nur geläufige Wörter) |
| `--min-len N` | Mindestlänge eines Wortes (Standard 2) |
| `-u, --umlaute` | Umlaute ausschreiben |
| `--include-input` | Das Eingabewort selbst mit anzeigen |
| `--exclude-file F` | Wörter aus Datei F (eins pro Zeile) nie verwenden, z. B. unerwünschte Begriffe |
| `--dict PFAD` / `--no-dict` | Eigenes Hunspell-Wörterbuch / ohne Wörterbuch |
| `--timeout S` | Maximale Suchzeit (lange Eingaben mit vielen Wörtern) |
| `-f table\|json\|csv` | Ausgabeformat |

## Tests

```bash
python3 -m unittest discover -s tests -v
```
