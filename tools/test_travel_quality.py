#!/usr/bin/env python3
"""Focused regression checks for conservative travel entity and literal QA."""
import unittest

from travel_quality import build_translation_prompt, detect_entities, translate_with_quality


class TravelQualityTest(unittest.TestCase):
    def test_added_travel_terms_cover_aliases_inflections_and_prompts(self):
        self.assertEqual(detect_entities("我想去武装力量大教堂", "zh"), ["armed_forces_cathedral"])
        self.assertEqual(detect_entities("Как пройти к Главному храму Вооружённых сил России?", "ru"),
                         ["armed_forces_cathedral"])
        self.assertEqual(detect_entities("Я был в Зимнем дворце.", "ru"), ["winter_palace"])
        self.assertEqual(detect_entities("冬宫", "zh"), ["winter_palace"])
        # Static viewing/tour references are not the specific aurora chasing activity.
        self.assertEqual(detect_entities("今晚去看极光", "zh"), [])
        self.assertEqual(detect_entities("观赏北极光", "zh"), [])
        self.assertEqual(detect_entities("Northern Lights tour", "en"), [])
        self.assertEqual(detect_entities("наблюдение северного сияния", "ru"), [])

        cases = (
            ("我想去追光", "zh", "ru", "охота за северным сиянием"),
            ("追光团现在出发吗？", "zh", "en", "Northern Lights hunting"),
            ("Бронирую охоту за северным сиянием.", "ru", "zh", "追极光"),
        )
        for text, source, target, expected in cases:
            with self.subTest(text=text):
                entities = detect_entities(text, source)
                self.assertEqual(entities, ["aurora_hunting"])
                prompt = build_translation_prompt(text, source, target, entities)
                self.assertIn(expected, prompt)

    def test_new_terms_are_hints_not_fixed_sentence_rewrites(self):
        calls = []
        result = translate_with_quality("我想去追光", "zh-ru",
                                        lambda text, source, target: calls.append((text, source, target)) or
                                        ("I want to go aurora hunting" if target == "en" else "Я хочу поехать на охоту за северным сиянием."),
                                        "hymt")
        self.assertEqual(result["translation_method"], "hymt")
        self.assertEqual(result["text"], "Я хочу поехать на охоту за северным сиянием.")
        self.assertEqual([call[1:] for call in calls], [("zh", "ru")])
        synonym = translate_with_quality("我想去追光", "zh-ru",
                                         lambda *_: "Я хочу охотиться за северным сиянием.", "hymt")
        self.assertEqual(synonym["quality_status"], "ok")

    def test_place_and_code_boundaries(self):
        self.assertEqual(detect_entities("我从 CAN 飞到 MMK", "zh"), ["mmk_airport", "can_airport"])
        self.assertEqual(detect_entities("The can is here.", "en"), [])
        self.assertEqual(detect_entities("How do I get to CAN?", "en"), ["can_airport"])
        self.assertEqual(detect_entities("特里别尔卡", "zh"), ["teriberka"])
        self.assertEqual(detect_entities("Мне нужен билет до Териберки.", "ru"), ["teriberka"])
        self.assertEqual(detect_entities("Я хочу в аэропорт MMK.", "ru"), ["mmk_airport"])

    def test_phrasebook_is_conservative(self):
        def should_not_call(*_): raise AssertionError("phrasebook should handle this")
        result = translate_with_quality("红场怎么走？", "zh-ru", should_not_call, "hymt")
        self.assertEqual(result["translation_method"], "phrasebook")
        self.assertIn("Красную площадь", result["text"])
        self.assertEqual(result["intermediate_text"], None)
        russian = translate_with_quality("Как пройти на Красную площадь?", "ru-zh",
                                         should_not_call, "hymt")
        self.assertEqual(russian["translation_method"], "phrasebook")
        self.assertEqual(russian["text"], "怎么去红场？")
        polite = translate_with_quality("你好你可以告诉我红场怎么走吗", "zh-ru",
                                         lambda *_: "Вы не могли бы подсказать, как пройти на Красную площадь?", "hymt")
        self.assertEqual(polite["translation_method"], "hymt")
        self.assertIn("не могли бы", polite["text"])
        result = translate_with_quality("你能带我去特里别尔卡吗？", "zh-ru", lambda *_: "Перевод", "hymt")
        self.assertEqual(result["translation_method"], "hymt")
        for source, route in (("带我去红场", "zh-ru"), ("Take me to Red Square", "en-ru"),
                              ("Отвезите меня на Красную площадь", "ru-zh")):
            result = translate_with_quality(source, route, lambda *_: "MODEL_OUTPUT", "hymt")
            self.assertEqual(result["translation_method"], "hymt")
        self.assertIn("特里别尔卡 translates to Териберка", build_translation_prompt(
            "你能带我去特里别尔卡吗？", "zh", "ru", ["teriberka"]))
        code = translate_with_quality("SVO怎么走？", "zh-ru", lambda *_: "How do I get to SVO.", "hymt")
        self.assertEqual(code["translation_method"], "hymt")
        for phrase, airport in (("我要去SVO机场", "Шереметьево (SVO)"),
                                ("我想去MMK机场", "Мурманска (MMK)"),
                                ("我要去CAN机场", "Гуанчжоу Байюнь (CAN)")):
            result = translate_with_quality(phrase, "zh-ru", lambda *_: "unused", "hymt")
            self.assertEqual(result["translation_method"], "phrasebook")
            self.assertIn(airport, result["text"])
        conditional = translate_with_quality("明天我要去MMK机场", "zh-ru",
                                             lambda *_: "Завтра я хочу поехать в аэропорт MMK.", "hymt")
        self.assertNotEqual(conditional["translation_method"], "phrasebook")
        self.assertIn("SVO translates to аэропорт Шереметьево (SVO)",
                      build_translation_prompt("SVO", "zh", "ru", ["svo_airport"]))
        self.assertIn("Preserve every source airport code", build_translation_prompt(
            "MMK", "zh", "ru", ["mmk_airport"]))
        code_only = translate_with_quality("明天我要去SVO机场", "zh-ru",
                                           lambda *_: "Завтра я хочу поехать в аэропорт SVO.", "hymt")
        self.assertEqual(code_only["quality_status"], "ok")
        named_airport = translate_with_quality("我要去MMK机场", "zh-ru",
                                              lambda *_: "Я хочу попасть в аэропорт Мурманска (MMK).", "hymt")
        # The exact short airport request is handled by the verified phrasebook.
        self.assertEqual(named_airport["translation_method"], "phrasebook")
        inflected = translate_with_quality("我要去摩尔曼斯克机场", "zh-ru",
                                           lambda *_: "Мне нужно добраться до аэропорта Мурманска.", "hymt")
        self.assertNotIn("目标译文未能确认地点", inflected["quality_warning"])
        for text in ("我不想去红场", "我从莫斯科去红场", "去红场要150卢布"):
            result = translate_with_quality(text, "zh-ru", lambda *_: "Я не хочу ехать на Красную площадь.", "hymt")
            self.assertNotEqual(result["translation_method"], "phrasebook")

    def test_numbers_are_compared_as_full_multiset(self):
        for source, target in (("票价150卢布，不是15卢布", "150 рублей, а не 15 рублей"),
                               ("票价1.5卢布，不是15卢布", "1,5 рубля, а не 15 рублей")):
            result = translate_with_quality(source, "zh-ru", lambda *_: target, "hymt")
            self.assertNotIn("数字", result["quality_warning"])
        for source, target in (("票价15卢布", "150 рублей"), ("价格1.5卢布，不是15", "15 рублей"),
                               ("票价15卢布和15卢布", "15 рублей")):
            result = translate_with_quality(source, "zh-ru", lambda *_: target, "hymt")
            self.assertEqual(result["quality_status"], "review")

    def test_direct_text_is_not_entity_rewritten_and_warns(self):
        result = translate_with_quality("你好你可以告诉我红场怎么走吗，入口在哪里", "zh-ru",
                                        lambda *_: "Где находится Красное поле?", "hymt")
        self.assertEqual(result["text"], "Где находится Красное поле?")
        self.assertEqual(result["quality_status"], "review")

    def test_prompt_uses_english_target_language_names(self):
        prompt = build_translation_prompt("普通句子", "zh", "ru", [])
        self.assertIn("Translate the following text into Russian.", prompt)
        self.assertNotIn("into 俄语", prompt)

    def test_chinese_to_russian_date_slots_are_checked_conservatively(self):
        cases = (
            ("今天出发", "Сегодня выезжаю.", "ok"),
            ("今天出发", "Завтра выезжаю.", "review"),
            ("明天出发", "Завтра вылетаю.", "ok"),
            ("后天出发", "Послезавтра вылетаю.", "ok"),
            ("后天出发", "Через два дня вылетаю.", "ok"),
            ("后天出发", "Завтра вылетаю.", "review"),
            ("明天出发", "Послезавтра вылетаю.", "review"),
            ("明天出发", "Вылетаю вечером.", "review"),
        )
        for source, target, expected_status in cases:
            with self.subTest(source=source, target=target):
                result = translate_with_quality(source, "zh-ru", lambda *_: target, "hymt")
                self.assertEqual(result["quality_status"], expected_status)
                self.assertEqual(result["text"], target)  # QA never rewrites the model output.
        wrong_day = translate_with_quality("明天出发", "zh-ru", lambda *_: "Послезавтра вылетаю.", "hymt")
        self.assertIn("日期", wrong_day["quality_warning"])
        self.assertIn("послезавтра", wrong_day["quality_warning"])
        ambiguous = translate_with_quality("从今天到明天出发", "zh-ru",
                                           lambda *_: "Вылетаю сегодня или завтра.", "hymt")
        self.assertEqual(ambiguous["quality_status"], "ok")
        other_direction = translate_with_quality("we leave tomorrow", "en-ru",
                                                 lambda *_: "Послезавтра вылетаем.", "hymt")
        self.assertEqual(other_direction["quality_status"], "ok")

    def test_chinese_flight_cancelled_and_delayed_slots(self):
        cases = (
            ("航班取消了", "Рейс отменён.", "ok"),
            ("航班取消了", "Я слышал, что рейс сегодня отменён.", "ok"),
            ("航班延误了", "Рейс задерживается.", "ok"),
            # Known high-value mismatch: a cancellation must not pass as a delay.
            ("航班取消了", "Рейс задерживается.", "review"),
            ("航班取消了", "Рейс не отменён.", "review"),
            ("航班延误了", "Рейс отменён.", "review"),
            ("航班取消了", "Изменилось расписание.", "review"),
        )
        for source, target, expected_status in cases:
            with self.subTest(source=source, target=target):
                result = translate_with_quality(source, "zh-ru", lambda *_: target, "hymt")
                self.assertEqual(result["quality_status"], expected_status)
                self.assertEqual(result["text"], target)
        known_mismatch = translate_with_quality("航班取消了", "zh-ru",
                                               lambda *_: "Рейс задерживается.", "hymt")
        self.assertIn("航班状态", known_mismatch["quality_warning"])
        booking_only = translate_with_quality("航班取消了", "zh-ru",
                                              lambda *_: "Я отменил бронирование рейса.", "hymt")
        self.assertEqual(booking_only["quality_status"], "review")  # Missing flight state.
        self.assertIn("译文未能确认该状态", booking_only["quality_warning"])
        self.assertNotIn("译文航班状态“取消”", booking_only["quality_warning"])
        booking_delay = translate_with_quality("航班延误了", "zh-ru",
                                               lambda *_: "Из-за задержки бронирования я пропущу рейс.", "hymt")
        self.assertIn("译文未能确认该状态", booking_delay["quality_warning"])
        # Ambiguous source asks which of two states applies, so the narrow checker abstains.
        ambiguous = translate_with_quality("航班取消还是延误？", "zh-ru",
                                           lambda *_: "Рейс отменён или задерживается?", "hymt")
        self.assertEqual(ambiguous["quality_status"], "ok")

    def test_airport_code_requires_its_own_token(self):
        result = translate_with_quality("我从 CAN 出发。", "zh-ru", lambda *_: "Я еду в CANDY.", "hymt")
        self.assertEqual(result["quality_status"], "review")
        self.assertIn("机场代码 CAN", result["quality_warning"])

    def test_exact_tonight_booking_and_added_train(self):
        def should_not_call(*_): raise AssertionError("phrasebook should handle this")
        booking = translate_with_quality("我预订了今晚的房间。", "zh-ru", should_not_call, "hymt")
        self.assertEqual(booking["text"], "У меня забронирован номер на эту ночь.")
        self.assertEqual(booking["translation_method"], "phrasebook")
        road = translate_with_quality("去特里别尔卡的路今天通车吗？", "zh-ru", should_not_call, "hymt")
        self.assertEqual(road["text"], "Дорога в Териберку сегодня открыта для проезда?")
        other = translate_with_quality("我预订了明晚的房间。", "zh-ru",
                                       lambda *_: "Я забронировал номер на завтра.", "hymt")
        self.assertEqual(other["translation_method"], "hymt")
        ticket = translate_with_quality("去红场的车票是150卢布，不是15卢布。", "zh-ru",
                                        lambda *_: "Билет на поезд до Красной площади стоит 150 рублей, а не 15.", "hymt")
        self.assertEqual(ticket["quality_status"], "review")
        self.assertIn("原文未说明是火车票", ticket["quality_warning"])

    def test_argos_pivot_is_only_used_for_chinese_russian(self):
        for route, expected_calls in (("zh-ru", [("zh", "en"), ("en", "ru")]),
                                      ("ru-zh", [("ru", "en"), ("en", "zh")]),
                                      ("en-ru", [("en", "ru")]),
                                      ("ru-en", [("ru", "en")])):
            calls = []
            def fake(text, source, target):
                calls.append((source, target))
                return "actual first-hop English" if target == "en" and source in {"zh", "ru"} else "translated"
            result = translate_with_quality("普通句子", route, fake, "argos")
            self.assertEqual(calls, expected_calls)
            if len(expected_calls) == 2:
                self.assertEqual(result["intermediate_text"], "actual first-hop English")
            else:
                self.assertIsNone(result["intermediate_text"])


if __name__ == "__main__":
    unittest.main()
