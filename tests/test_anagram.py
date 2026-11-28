import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from anagram import find_anagrams, find_dictionary, load_spellchecker, normalize, sense_score

DICT = find_dictionary("de")
SPELL = load_spellchecker(DICT) if DICT else None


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
        kw.setdefault("spellchecker", SPELL)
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

    @unittest.skipUnless(SPELL, "kein Hunspell-Wörterbuch installiert")
    def test_dictionary_filters_abbreviations_and_capitalizes_nouns(self):
        res = [a.text for a in self.find("Lampe")]
        self.assertIn("Ampel", res)
        for junk in ("mal ep", "map le", "maple"):
            self.assertNotIn(junk, [r.lower() for r in res])


if __name__ == "__main__":
    unittest.main()
