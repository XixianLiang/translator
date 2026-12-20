import unittest

from tools.freedict_dictionary import lookup, lookup_terms


class FreeDictLookupTests(unittest.TestCase):
    def test_all_three_directions_return_expected_headword_and_translation(self):
        cases = (
            ("zho-rus", "你好", ("你好", "привет")),
            ("rus-eng", "дом", ("дом", "house")),
            ("eng-rus", "house", ("house", "дом")),
        )
        for direction, word, expected in cases:
            with self.subTest(direction=direction):
                results = lookup(direction, word)
                self.assertTrue(results)
                self.assertEqual(results[0]["term"], expected[0])
                self.assertIn(expected[1], results[0]["definition"].casefold())
                self.assertNotIn("\u0301", results[0]["definition"])

    def test_batch_lookup_preserves_candidate_order_and_deduplicates(self):
        results = lookup_terms("rus-eng", ["дом", "вода", "дом", "nonexistent-word"], max_terms=2)
        self.assertEqual([result["term"] for result in results], ["дом", "вода"])
        self.assertEqual([result["source_term"] for result in results], ["дом", "вода"])

    def test_simplified_chinese_queries_normalize_to_dictionary_headwords(self):
        for simplified in ("火车站", "机场", "厕所"):
            with self.subTest(term=simplified):
                results = lookup("zho-rus", simplified)
                self.assertTrue(results)
                self.assertTrue(results[0]["definition"])
        matches = lookup_terms("zho-rus", ["火车站"])
        self.assertEqual(matches[0]["term"], "火車站")
        self.assertEqual(matches[0]["source_term"], "火车站")

    def test_definition_contains_compact_target_terms_without_pronunciation(self):
        cases = (
            ("zho-rus", "火车站", "вокзал"),
            ("rus-eng", "станция", "station"),
            ("eng-rus", "station", "станция"),
        )
        for direction, term, expected in cases:
            with self.subTest(direction=direction):
                definition = lookup(direction, term)[0]["definition"]
                self.assertIn(expected, definition)
                self.assertNotRegex(definition, r"[ˈˌ͡]")
                self.assertNotIn("\u0301", definition)
        self.assertEqual(len(lookup("eng-rus", "station", limit=2)[0]["definition"].split("; ")), 2)
        self.assertLessEqual(len(lookup("eng-rus", "station")[0]["definition"].split("; ")), 3)

    def test_unknown_direction_and_missing_word_are_empty(self):
        self.assertEqual(lookup("zho-eng", "你好"), [])
        self.assertEqual(lookup("rus-eng", "this-is-not-a-real-headword-7129"), [])


if __name__ == "__main__":
    unittest.main()
