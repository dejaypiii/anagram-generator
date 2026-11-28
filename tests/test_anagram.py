import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anagram import find_anagrams, find_dictionary, load_spellchecker, normalize, sense_score

DICT = find_dictionary("de")
SPELL = {"de": load_spellchecker(DICT)} if DICT else {}
EN_DICT = find_dictionary("en")
if EN_DICT:
    SPELL["en"] = load_spellchecker(EN_DICT)


def texts(results):
    return [a.text.lower() for a in results]


class NormalizeTest(unittest.TestCase):
    def test_letters_only_lowercase(self):
        self.assertEqual(normalize("Angela Merkel!"), "angelamerkel")

    def test_umlauts(self):
        self.assertEqual(normalize("Bär Fuß", expand_umlauts=True), "baerfuss")
        self.assertEqual(normalize("Bär"), "bär")


class ScoreTest(unittest.TestCase):
    def test_common_beats_rare(self):
        self.assertGreater(sense_score(["gerne"], [5.8]), sense_score(["genre"], [3.9]))

    def test_one_word_beats_two(self):
        self.assertGreater(sense_score(["anlage"], [4.8]), sense_score(["an", "lage"], [4.8, 4.8]))

    def test_range(self):
        self.assertEqual(sense_score(["x"], [99]), 100.0)
        self.assertEqual(sense_score(["a", "b", "c"], [0, 0, 0]), 0.0)


class FindTest(unittest.TestCase):
    def find(self, phrase, **kw):
        kw.setdefault("spellcheckers", SPELL)
        return find_anagrams(phrase, **kw)[0]

    def test_single_word_anagrams_sorted(self):
        res = texts(self.find("Lampe", max_words=1))
        self.assertIn("ampel", res)
        self.assertIn("palme", res)
        scores = [a.score for a in self.find("Lampe", max_words=1)]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_gibberish_filtered(self):
        self.assertEqual(self.find("xqzvk"), [])

    def test_every_result_uses_exact_letters(self):
        for a in self.find("Morgenstern"):
            self.assertEqual(sorted(normalize(a.text)), sorted("morgenstern"))

    def test_input_and_plain_split_excluded(self):
        res = texts(self.find("Kinderzimmer"))
        self.assertNotIn("kinderzimmer", res)
        self.assertNotIn("kinder zimmer", res)
        self.assertNotIn("zimmer kinder", res)

    def test_include_input(self):
        self.assertIn("regen", texts(self.find("Regen", max_words=1, include_input=True)))

    def test_exclude(self):
        self.assertNotIn("gerne", texts(self.find("Regen", exclude={"gerne"})))

    def test_no_permutation_duplicates(self):
        res = self.find("Erdbeere")
        keys = [tuple(sorted(a.text.lower().split())) for a in res]
        self.assertEqual(len(keys), len(set(keys)))

    @unittest.skipUnless("de" in SPELL, "kein deutsches Hunspell-Wörterbuch installiert")
    def test_dictionary_filters_abbreviations_and_capitalizes_nouns(self):
        res = [a.text for a in self.find("Lampe")]
        self.assertIn("Ampel", res)
        for junk in ("mal ep", "map le", "maple"):
            self.assertNotIn(junk, [r.lower() for r in res])



@unittest.skipUnless("en" in SPELL, "kein englisches Hunspell-Wörterbuch installiert")
class EnglishTest(unittest.TestCase):
    def find(self, phrase, **kw):
        kw.setdefault("spellcheckers", SPELL)
        kw.setdefault("lang", "en")
        return find_anagrams(phrase, **kw)[0]

    def test_classic_pairs(self):
        self.assertEqual(texts(self.find("listen", max_words=1))[0], "silent")
        self.assertIn("dirty room", texts(self.find("dormitory")))

    def test_abbreviations_and_names_filtered(self):
        words = {w.lower() for a in self.find("listen") for w in a.words}
        for junk in ("st", "lin", "len", "lis", "els", "est", "isl", "int", "tel"):
            self.assertNotIn(junk, words)

    def test_names_optional(self):
        res = texts(self.find("Clint Eastwood", allow_names=True))
        self.assertTrue(any("atwood" in r for r in res))

    def test_english_ratings(self):
        self.assertIn(self.find("listen", ui="en")[0].rating, ("very meaningful", "meaningful"))

    def test_mixed_languages(self):
        # "Lampe" -> deutsch: Ampel, Palme; englisch: maple
        res = texts(self.find("Lampe", lang="de,en", max_words=1))
        self.assertIn("ampel", res)
        self.assertIn("maple", res)
        langs = {a.text.lower(): a.lang for a in self.find("Lampe", lang="de,en", max_words=1)}
        self.assertEqual(langs["ampel"], "de")
        self.assertEqual(langs["maple"], "en")

    def test_mixed_languages_never_mix_within_anagram(self):
        for a in self.find("Lampe", lang="de,en"):
            self.assertIn(a.lang, ("de", "en", "de+en"))
        # "lap me" ist englisch, "Ampel" deutsch – aber nie "Ampel me"
        self.assertFalse(any("ampel" in r and " " in r for r in texts(self.find("Lampe", lang="de,en"))))


if __name__ == "__main__":
    unittest.main()
