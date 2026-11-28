"""Die Browser-Version (docs/anagram.js) muss dieselben Ergebnisse liefern wie anagram.py."""
import json
import os
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from anagram import find_anagrams, find_dictionary, load_spellchecker  # noqa: E402

DATA = os.path.join(ROOT, "docs", "data")
NODE = shutil.which("node")

JS = r"""
const fs = require("fs");
const A = require(process.argv[1]);
const [dataDir, phrase, optJson] = process.argv.slice(2);
const opt = JSON.parse(optJson);
const lex = {};
for (const lg of opt.langs) lex[lg] = A.parseLexicon(fs.readFileSync(`${dataDir}/${lg}.tsv`, "utf8"));
const r = A.findAnagrams(phrase, lex, opt);
console.log(JSON.stringify(r.results.map(a => [a.text, a.score, a.lang])));
"""

CASES = [
    ("Lampe", ["de"], 2, False),
    ("Morgenstern", ["de"], 2, False),
    ("Regen", ["de", "en"], 2, False),
    ("Erdbeere", ["de"], 3, False),
    ("listen", ["en"], 2, False),
    ("dormitory", ["en"], 3, False),
    ("Clint Eastwood", ["en"], 2, True),
]


@unittest.skipUnless(NODE, "node nicht installiert")
@unittest.skipUnless(os.path.exists(os.path.join(DATA, "de.tsv")), "Wortlisten fehlen (tools/export_wordlists.py)")
class WebParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spell = {lg: load_spellchecker(find_dictionary(lg)) for lg in ("de", "en")}

    def js(self, phrase, langs, max_words, names):
        opt = {"langs": langs, "maxWords": max_words, "allowNames": names, "timeout": 60000}
        out = subprocess.run(
            [NODE, "-e", JS, "--", os.path.join(ROOT, "docs", "anagram.js"), DATA, phrase, json.dumps(opt)],
            capture_output=True, text=True, check=True).stdout
        return [tuple(x) for x in json.loads(out)]

    def test_same_results(self):
        for phrase, langs, w, names in CASES:
            with self.subTest(phrase=phrase, langs=langs):
                py, _ = find_anagrams(phrase, lang=langs, max_words=w, spellcheckers=self.spell,
                                      allow_names=names, timeout=60)
                py = [(a.text, a.score, a.lang) for a in py]
                self.assertEqual(self.js(phrase, langs, w, names), py)


if __name__ == "__main__":
    unittest.main()
