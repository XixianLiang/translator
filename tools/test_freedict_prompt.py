import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from stage4_local_engine import LocalInference, _freedict_terms
from travel_quality import build_translation_prompt, detect_entities


class FreeDictPromptTests(unittest.TestCase):
    def engine_with_prompt_capture(self):
        engine = LocalInference.__new__(LocalInference)
        engine._hymt_generate_prompt = lambda prompt: prompt
        return engine

    def test_dictionary_hint_is_contextual_prompt_reference(self):
        dictionary = types.ModuleType("freedict_dictionary")
        calls = []

        def lookup_terms(direction, candidates, max_terms=8):
            calls.append((direction, candidates, max_terms))
            return ([{"term": "ближайшая станция", "source_term": "ближайшая станция",
                      "definition": "nearest station"}]
                    if "ближайшая станция" in candidates else [])

        dictionary.lookup_terms = lookup_terms
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            prompt = self.engine_with_prompt_capture()._hymt_translate(
                "Где ближайшая станция?", "ru", "en")

        self.assertIn("ближайшая станция translates to nearest station", prompt)
        self.assertIn("context-sensitive term hints", prompt)
        self.assertIn("choose one equivalent and never list alternatives", prompt)
        self.assertIn("Translate the following text into English", prompt)
        self.assertEqual(calls[0][0], "rus-eng")
        self.assertIn("ближайшая станция", calls[0][1])

    def test_missing_dictionary_preserves_existing_prompt(self):
        engine = self.engine_with_prompt_capture()
        with patch.dict(sys.modules, {"freedict_dictionary": None}):
            text = "Где ближайшая станция?"
            prompt = engine._hymt_translate(text, "ru", "en")
        baseline = build_translation_prompt(text, "ru", "en", detect_entities(text, "ru"))
        self.assertEqual(prompt, baseline)

    def test_unreadable_dictionary_preserves_existing_prompt(self):
        dictionary = types.ModuleType("freedict_dictionary")

        def unavailable(*_args, **_kwargs):
            raise FileNotFoundError("archive missing")

        dictionary.lookup_terms = unavailable
        engine = self.engine_with_prompt_capture()
        text = "Where is the house?"
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            prompt = engine._hymt_translate(text, "en", "ru")
        baseline = build_translation_prompt(text, "en", "ru", detect_entities(text, "en"))
        self.assertEqual(prompt, baseline)

    def test_supported_directions_only(self):
        dictionary = types.ModuleType("freedict_dictionary")
        seen = []
        dictionary.lookup_terms = lambda direction, candidates, max_terms=8: seen.append(direction) or []
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            _freedict_terms("火车站", "zh", "ru")
            _freedict_terms("double room", "en", "ru")
            _freedict_terms("ближайшая станция", "ru", "en")
            _freedict_terms("hello", "en", "zh")
        self.assertEqual(list(dict.fromkeys(seen)), ["zho-rus", "eng-rus", "rus-eng"])

    def test_dictionary_senses_are_bounded(self):
        dictionary = types.ModuleType("freedict_dictionary")
        def lookup_terms(direction, candidates, max_terms=8):
            return ([{"term": "double room", "source_term": "double room",
                      "definition": "двухместный номер; номер на двоих; комната двойная; suite"}]
                    if "double room" in candidates else [])
        dictionary.lookup_terms = lookup_terms
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            matches = _freedict_terms("I need a double room", "en", "ru")
        self.assertEqual(matches, [("double room", "двухместный номер; номер на двоих; комната двойная")])

    def test_simplified_source_term_is_kept_in_prompt(self):
        dictionary = types.ModuleType("freedict_dictionary")
        dictionary.lookup_terms = lambda *_args, **_kwargs: [{
            "term": "火車站", "source_term": "火车站", "definition": "вокзал"
        }]
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            prompt = self.engine_with_prompt_capture()._hymt_translate("火车站在哪？", "zh", "ru")
        self.assertIn("火车站 translates to вокзал", prompt)
        self.assertNotIn("火車站 translates to", prompt)

    def test_english_function_words_are_skipped(self):
        dictionary = types.ModuleType("freedict_dictionary")
        seen = []
        dictionary.lookup_terms = lambda direction, candidates, max_terms=8: seen.extend(candidates) or []
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            self.assertEqual(_freedict_terms("city", "en", "ru"), [])
            self.assertEqual(_freedict_terms("Please", "en", "ru"), [])
            self.assertEqual(_freedict_terms("отдельно", "ru", "en"), [])
            self.assertEqual(_freedict_terms("放香", "zh", "ru"), [])
        self.assertEqual(seen, [])

    def test_valid_chinese_phrase_and_non_overlapping_limit(self):
        dictionary = types.ModuleType("freedict_dictionary")
        observed = []
        def lookup_terms(direction, candidates, max_terms=8):
            observed.append((direction, candidates, max_terms))
            return [
                {"term": "火車站附近", "source_term": "火车站附近", "definition": "около вокзала"},
                {"term": "火車站", "source_term": "火车站", "definition": "вокзал"},
                {"term": "机场附近", "source_term": "机场附近", "definition": "около аэропорта"},
            ]
        dictionary.lookup_terms = lookup_terms
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            matches = _freedict_terms("火车站附近，机场附近", "zh", "ru")
        self.assertEqual(matches, [
            ("火车站附近", "около вокзала"),
            ("机场附近", "около аэропорта"),
        ])
        self.assertLessEqual(observed[0][2], 8)

    def test_double_room_requires_complete_two_word_phrase(self):
        dictionary = types.ModuleType("freedict_dictionary")
        seen = []
        dictionary.lookup_terms = lambda direction, candidates, max_terms=8: seen.extend(candidates) or []
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            _freedict_terms("a double roomer", "en", "ru")
        self.assertNotIn("double room", seen)
        self.assertIn("double roomer", seen)

    def test_phrases_do_not_cross_punctuation(self):
        dictionary = types.ModuleType("freedict_dictionary")
        seen = []
        dictionary.lookup_terms = lambda direction, candidates, max_terms=8: seen.extend(candidates) or []
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            _freedict_terms("station, please", "en", "ru")
        self.assertNotIn("station please", seen)

    def test_output_removes_dictionary_stress_marks(self):
        dictionary = types.ModuleType("freedict_dictionary")
        dictionary.lookup_terms = lambda *_args, **_kwargs: [{
            "term": "station", "definition": "ста\u0301нция"
        }]
        engine = self.engine_with_prompt_capture()
        engine._hymt_generate_prompt = lambda _prompt: "ста\u0301нция"
        with patch.dict(sys.modules, {"freedict_dictionary": dictionary}):
            output = engine._hymt_translate("station", "en", "ru")
        self.assertEqual(output, "станция")


if __name__ == "__main__":
    unittest.main()
