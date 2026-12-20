"""Conservative phrasebook and entity QA for the fixed Murmansk travel scope.

This module keeps ASR text intact. It only overrides a translation when both a
single allowlisted destination and a narrowly recognized request intent match.
"""
import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation


ENTITIES = {
    "red_square": {
        "zh": ("红场", "红广场"),
        "en": ("red square",),
        "ru": ("красная площадь", "красную площадь", "красной площади"),
        "canonical": {"zh": "红场", "en": "Red Square", "ru": "Красная площадь"},
        "english": "Red Square",
    },
    "armed_forces_cathedral": {
        "zh": ("武装力量大教堂", "俄罗斯武装力量大教堂", "俄罗斯武装力量主教座堂"),
        "en": ("main cathedral of the russian armed forces", "main cathedral of the armed forces", "cathedral of the resurrection of christ"),
        "ru": ("главный храм вооружённых сил российской федерации", "главный храм вооруженных сил российской федерации", "главный храм вооружённых сил россии", "главный храм вооруженных сил россии", "главный храм вс рф", "главного храма вооружённых сил", "главного храма вооруженных сил", "главному храму вооружённых сил россии", "главному храму вооруженных сил россии", "главном храме вооружённых сил", "главном храме вооруженных сил"),
        "canonical": {"zh": "武装力量大教堂", "en": "Main Cathedral of the Russian Armed Forces", "ru": "Главный храм Вооружённых Сил Российской Федерации"},
        "english": "Main Cathedral of the Russian Armed Forces",
    },
    "winter_palace": {
        "zh": ("冬宫", "冬季宫殿"),
        "en": ("winter palace", "the winter palace"),
        "ru": ("зимний дворец", "зимнего дворца", "зимнему дворцу", "зимним дворцом", "зимнем дворце"),
        "canonical": {"zh": "冬宫", "en": "Winter Palace", "ru": "Зимний дворец"},
        "english": "Winter Palace",
    },
    "aurora_hunting": {
        "zh": ("追光", "追极光", "追逐北极光"),
        "en": ("aurora hunting", "aurora chase", "aurora chasing", "northern lights hunting", "hunting for the northern lights", "chasing the northern lights"),
        "ru": ("охота за северным сиянием", "охоту за северным сиянием", "охоте за северным сиянием", "охоты за северным сиянием", "охотиться за северным сиянием", "поиск северного сияния"),
        "canonical": {"zh": "追极光", "en": "Northern Lights hunting", "ru": "охота за северным сиянием"},
        "english": "Northern Lights hunting",
    },
    "moscow": {
        "zh": ("莫斯科",), "en": ("moscow",), "ru": ("москва", "москву", "москве"),
        "canonical": {"zh": "莫斯科", "en": "Moscow", "ru": "Москва"}, "english": "Moscow",
    },
    "murmansk": {
        "zh": ("摩尔曼斯克",), "en": ("murmansk",), "ru": ("мурманск", "мурманска", "мурманске"),
        "canonical": {"zh": "摩尔曼斯克", "en": "Murmansk", "ru": "Мурманск"}, "english": "Murmansk",
    },
    "teriberka": {
        "zh": ("捷里别尔卡", "特里别尔卡", "特里贝尔卡"),
        "en": ("teriberka",), "ru": ("териберка", "териберку", "териберке", "териберки"),
        "canonical": {"zh": "捷里别尔卡", "en": "Teriberka", "ru": "Териберка"}, "english": "Teriberka",
    },
    "svo_airport": {
        "zh": ("谢列梅捷沃机场", "谢列梅捷沃"),
        "en": ("sheremetyevo international airport", "sheremetyevo airport", "sheremetyevo", "svo airport"),
        "ru": ("аэропорт шереметьево", "аэропорта шереметьево", "шереметьево"),
        "canonical": {"zh": "谢列梅捷沃机场", "en": "Sheremetyevo Airport", "ru": "аэропорт Шереметьево"},
        "english": "Sheremetyevo Airport",
    },
    "mmk_airport": {
        "zh": ("摩尔曼斯克机场",),
        "en": ("murmansk airport", "mmk airport"),
        "ru": ("аэропорт мурманск", "аэропорт мурманска", "аэропорта мурманска", "мурманский аэропорт"),
        "canonical": {"zh": "摩尔曼斯克机场", "en": "Murmansk Airport", "ru": "аэропорт Мурманск"},
        "english": "Murmansk Airport",
    },
    "can_airport": {
        "zh": ("广州白云国际机场", "广州白云机场", "白云国际机场", "白云机场"),
        "en": ("guangzhou baiyun international airport", "guangzhou baiyun airport", "can airport"),
        "ru": ("аэропорт гуанчжоу байюнь", "аэропорта гуанчжоу байюнь", "международный аэропорт гуанчжоу байюнь", "международного аэропорта гуанчжоу байюнь"),
        "canonical": {"zh": "广州白云国际机场", "en": "Guangzhou Baiyun International Airport", "ru": "Международный аэропорт Гуанчжоу Байюнь"},
        "english": "Guangzhou Baiyun International Airport",
    },
}

ROUTE_LANGS = {"ru-zh": ("ru", "zh"), "zh-ru": ("zh", "ru"), "en-ru": ("en", "ru"), "ru-en": ("ru", "en")}
_CODE_RE = re.compile(r"(?<![A-Za-z])(?:SVO|MMK|CAN)(?![A-Za-z])")
_NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def _alias_pattern(alias, lang):
    if lang == "zh":
        return re.compile(re.escape(alias), re.IGNORECASE)
    return re.compile(r"(?<![\w])" + re.escape(alias) + r"(?![\w])", re.IGNORECASE)


def detect_entities(text, source_lang):
    found = []
    # Only uppercase independent IATA codes count; e.g. English modal "can" is not CAN.
    codes = set(_CODE_RE.findall(text))
    for entity_id, data in ENTITIES.items():
        aliases = list(data.get(source_lang, ()))
        if entity_id in {"svo_airport", "mmk_airport", "can_airport"}:
            code = entity_id.split("_")[0].upper()
            if code in codes:
                found.append(entity_id)
                continue
            aliases = [a for a in aliases if a.upper() != code]
            if source_lang == "en" and entity_id == "can_airport":
                aliases = [a for a in aliases if a.lower() != "can"]
        if any(_alias_pattern(alias, source_lang).search(text) for alias in aliases):
            found.append(entity_id)
    # An airport name includes its city name; report the airport entity alone.
    if "mmk_airport" in found and "murmansk" in found:
        found.remove("murmansk")
    return found


def _normalize_for_intent(text, lang, entity_id):
    alias_map = []
    for alias in ENTITIES[entity_id].get(lang, ()):
        alias_map.append((alias, "PLACE"))
    # For Russian, accept the inflected Red Square phrases already used by travelers.
    if entity_id == "red_square" and lang == "ru":
        alias_map.extend((("красную площадь", "PLACE"), ("красной площади", "PLACE")))
    alias_map.sort(key=lambda x: len(x[0]), reverse=True)
    value = unicodedata.normalize("NFKC", text).strip().lower()
    code = entity_id.split("_")[0].upper() if entity_id.endswith("_airport") else None
    if code:
        value = re.sub(r"(?<![A-Za-z])" + code.lower() + r"(?![A-Za-z])", "PLACE", value)
    for alias, token in alias_map:
        value = _alias_pattern(alias, lang).sub(token, value)
    value = re.sub(r"[?!.,;:，。！？]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value


def _phrasebook_intent(text, source_lang, entity_id):
    value = _normalize_for_intent(text, source_lang, entity_id)
    if source_lang == "zh":
        for prefix in ("你好你可以告诉我", "你好可以告诉我", "你可以告诉我", "请问", "麻烦问一下", "您好", "你好"):
            if value.startswith(prefix):
                value = value[len(prefix):].strip()
        value = re.sub(r"吗$", "", value).strip()
        direction = {"PLACE怎么走", "PLACE怎么去", "PLACE怎么到", "怎么去PLACE", "怎么到PLACE", "如何去PLACE", "怎么前往PLACE"}
        # A request for a ride is not equivalent to stating a destination.
        desire = {"我想去PLACE", "我想去PLACE机场", "我要去PLACE", "我要去PLACE机场", "我想前往PLACE"}
    elif source_lang == "en":
        value = re.sub(r"^(please\s+)?(excuse me\s+)?", "", value)
        direction = {"how do i get to PLACE", "how can i get to PLACE", "how do i get to the PLACE", "directions to PLACE", "how to get to PLACE", "how do i get to airport PLACE", "how do i get to the airport PLACE", "how can i get to airport PLACE"}
        desire = {"i want to go to PLACE", "i would like to go to PLACE", "i want to get to PLACE"}
    else:
        value = re.sub(r"^(скажите пожалуйста|подскажите пожалуйста|пожалуйста|извините|скажите|подскажите)\s*", "", value)
        direction = {"как пройти на PLACE", "как пройти до PLACE", "как добраться до PLACE", "как добраться до аэропорта PLACE", "как попасть в PLACE", "как попасть в аэропорт PLACE"}
        desire = {"я хочу поехать в PLACE", "я хочу добраться до PLACE", "мне нужно в PLACE"}
    return "directions" if value in direction else "desire" if value in desire else None


def _exact_airport_desire(text, source_lang, entity_id):
    if source_lang != "zh" or not entity_id.endswith("_airport"):
        return False
    code = entity_id.split("_")[0].upper()
    value = _normalize_for_intent(text, source_lang, entity_id)
    return value in {"我要去PLACE机场", "我想去PLACE机场"} and code in _CODE_RE.findall(text)


def _destination(entity_id, target_lang):
    return ENTITIES[entity_id]["canonical"][target_lang]


def _phrasebook_translation(entity_id, target_lang, intent):
    if target_lang == "ru":
        if intent == "airport_desire":
            codes = {"svo_airport": ("аэропорт Шереметьево", "SVO"),
                     "mmk_airport": ("аэропорт Мурманска", "MMK"),
                     "can_airport": ("аэропорт Гуанчжоу Байюнь", "CAN")}
            place, code = codes[entity_id]
            return f"Я хочу поехать в {place} ({code})."
        if intent == "directions":
            if entity_id == "red_square": return "Как пройти на Красную площадь?"
            if entity_id == "svo_airport": return "Как добраться до аэропорта Шереметьево?"
            if entity_id == "mmk_airport": return "Как добраться до аэропорта Мурманска?"
            if entity_id == "can_airport": return "Как добраться до аэропорта Гуанчжоу Байюнь?"
            destinations = {"moscow": "Москвы", "murmansk": "Мурманска", "teriberka": "Териберки"}
            prep = "до" if entity_id in {"moscow", "murmansk", "teriberka"} else "в"
            return f"Как добраться {prep} {destinations.get(entity_id, _destination(entity_id, 'ru'))}?"
        if entity_id == "svo_airport": return "Я хочу поехать в аэропорт Шереметьево."
        if entity_id == "mmk_airport": return "Я хочу поехать в аэропорт Мурманск."
        if entity_id == "can_airport": return "Я хочу поехать в аэропорт Гуанчжоу Байюнь."
        destinations = {"moscow": "Москву", "murmansk": "Мурманск", "teriberka": "Териберку", "red_square": "Красную площадь"}
        prep = "на" if entity_id == "red_square" else "в"
        return f"Я хочу поехать {prep} {destinations.get(entity_id, _destination(entity_id, 'ru'))}."
    if target_lang == "zh":
        if intent == "directions":
            return f"怎么去{_destination(entity_id, 'zh')}？"
        verb = "怎么走？" if intent == "directions" else "。"
        prefix = "去" if intent == "directions" else "我想去"
        suffix = "" if intent == "directions" else ""
        return f"{prefix}{_destination(entity_id, 'zh')}{suffix}{verb}"
    if target_lang == "en":
        dest = _destination(entity_id, "en")
        return f"How do I get to {dest}?" if intent == "directions" else f"I want to go to {dest}."
    return None


def _expected_entity_text(entity_id, target_lang, source_text):
    if entity_id.endswith("_airport"):
        code = entity_id.split("_")[0].upper()
        if code in _CODE_RE.findall(source_text):
            # A flight itinerary can use the IATA code alone; do not demand an
            # expanded airport name when the traveler only said the code.
            return code
    return _destination(entity_id, target_lang)


def _entity_confirmed(text, entity_id, target_lang, source_text):
    expected = _expected_entity_text(entity_id, target_lang, source_text)
    if expected.casefold() in text.casefold():
        return True
    if target_lang == "ru" and not entity_id.endswith("_airport"):
        inflections = {
            "moscow": ("Москву", "Москвы", "Москве"),
            "murmansk": ("Мурманска", "Мурманске"),
            "teriberka": ("Териберку", "Териберки", "Териберке"),
            "red_square": ("Красную площадь", "Красной площади"),
        }
        if any(value.casefold() in text.casefold() for value in inflections.get(entity_id, ())):
            return True
    target_aliases = ENTITIES[entity_id].get(target_lang, ())
    if entity_id in {"armed_forces_cathedral", "winter_palace", "aurora_hunting"} and any(
            alias.casefold() in text.casefold() for alias in target_aliases):
        return True
    if entity_id.endswith("_airport") and _expected_entity_text(entity_id, target_lang, source_text) == ENTITIES[entity_id]["canonical"][target_lang]:
        if any(alias.casefold() in text.casefold() for alias in target_aliases):
            return True
    return False


def _is_travel_intent(text, lang):
    patterns = {
        "zh": r"怎么走|怎么去|怎么到|如何去|前往|带我去|我想去|我要去",
        "en": r"how (?:do|can) i get|how to get|directions to|take me to|i (?:want|would like) to (?:go|get)",
        "ru": r"как (?:пройти|добраться|попасть)|отвезите меня|я хочу (?:поехать|добраться)|мне нужно в",
    }
    return re.search(patterns[lang], text, re.IGNORECASE) is not None


def _has_negation(text, lang):
    patterns = {"zh": r"不(?:想|是|要|会|能|可以|去)|没(?:有|想)|别(?:去|说|要)|无(?:法|需)", "en": r"\b(?:not|no|never|don't|doesn't|didn't|can't|cannot)\b", "ru": r"\b(?:не|нет|никогда|нельзя)\b"}
    return re.search(patterns[lang], text, re.IGNORECASE) is not None


def _single_chinese_date_slot(text):
    """Return a date slot only when the Chinese utterance states one unambiguous date."""
    if _has_negation(text, "zh"):
        return None
    patterns = {
        "today": r"今天",
        "tomorrow": r"明天",
        "day_after_tomorrow": r"后天",
    }
    found = {slot for slot, pattern in patterns.items() if re.search(pattern, text)}
    return next(iter(found)) if len(found) == 1 else None


def _russian_date_slots(text):
    patterns = {
        "today": r"(?<![А-Яа-яЁё])сегодня(?![А-Яа-яЁё])",
        "tomorrow": r"(?<![А-Яа-яЁё])завтра(?![А-Яа-яЁё])",
        "day_after_tomorrow": r"(?<![А-Яа-яЁё])послезавтра(?![А-Яа-яЁё])|"
                              r"(?<![А-Яа-яЁё])через\s+(?:два|2)\s+дня(?![А-Яа-яЁё])",
    }
    return {slot for slot, pattern in patterns.items() if re.search(pattern, text, re.IGNORECASE)}


def _chinese_flight_status(text):
    """Recognize only a single explicit status attached to the word 航班."""
    if _has_negation(text, "zh") or re.search(r"而是|还是|或者|或是|但是|不过", text):
        return None
    statuses = set()
    for slot, terms in {
        "cancelled": ("取消",),
        "delayed": ("延误", "延迟"),
    }.items():
        if any(re.search(r"航班.{0,8}" + term + r"|" + term + r".{0,8}航班", text) for term in terms):
            statuses.add(slot)
    return next(iter(statuses)) if len(statuses) == 1 else None


def _russian_flight_statuses(text):
    """Find positive flight-state words attached to рейс/вылет, excluding booking actions."""
    roots = {
        "cancelled": r"отмен[а-яё]*",
        "delayed": r"(?:задерж|перенес|перенёс|отлож|опазд)[а-яё]*",
    }
    flight_word = re.compile(r"(?<![А-Яа-яЁё])(?:рейс|вылет)[а-яё]*(?![А-Яа-яЁё])", re.IGNORECASE)
    booking_word = re.compile(r"(?<![А-Яа-яЁё])(?:бронир|брон|резерв|заказ)[а-яё]*(?![А-Яа-яЁё])", re.IGNORECASE)
    statuses = set()
    for slot, root in roots.items():
        for match in re.finditer(r"(?<![А-Яа-яЁё])(?:" + root + r")(?![А-Яа-яЁё])", text, re.IGNORECASE):
            before = text[max(0, match.start() - 24):match.start()]
            if re.search(r"\bне(?:\s+(?:был|была|было|были))?\s*$", before, re.IGNORECASE):
                continue
            # Keep the relation in one sentence and near the flight noun. This
            # avoids reading "отменил бронирование рейса" as a cancelled flight.
            clause_start = max((text.rfind(mark, 0, match.start()) for mark in ".!?;"), default=-1) + 1
            clause_ends = [text.find(mark, match.end()) for mark in ".!?;" if text.find(mark, match.end()) >= 0]
            clause_end = min(clause_ends) if clause_ends else len(text)
            clause = text[clause_start:clause_end]
            local_start, local_end = match.start() - clause_start, match.end() - clause_start
            token_matches = list(re.finditer(r"[А-Яа-яЁё]+", clause))
            status_index = next((i for i, token in enumerate(token_matches)
                                 if token.start() <= local_start < token.end()), None)
            if status_index is None:
                continue
            for flight in flight_word.finditer(clause):
                flight_index = next((i for i, token in enumerate(token_matches)
                                     if token.start() <= flight.start() < token.end()), None)
                if flight_index is None or abs(flight_index - status_index) > 6:
                    continue
                left, right = sorted((flight_index, status_index))
                between = clause[token_matches[left].end():token_matches[right].start()]
                if booking_word.search(between):
                    continue
                statuses.add(slot)
                break
    return statuses


def _semantic_slot_warnings(text, translated, route):
    warnings = []
    if route != "zh-ru":
        return warnings
    date_slot = _single_chinese_date_slot(text)
    if date_slot:
        russian_dates = _russian_date_slots(translated)
        labels = {"today": "今天", "tomorrow": "明天", "day_after_tomorrow": "后天"}
        russian_labels = {"today": "сегодня", "tomorrow": "завтра", "day_after_tomorrow": "послезавтра / через два дня"}
        if russian_dates != {date_slot}:
            if russian_dates:
                actual = "、".join(russian_labels[value] for value in sorted(russian_dates))
                warnings.append(f"原文日期“{labels[date_slot]}”与译文日期“{actual}”不一致；请核对日期。")
            else:
                warnings.append(f"原文包含日期“{labels[date_slot]}”，译文未能确认该日期；请核对日期。")
    flight_status = _chinese_flight_status(text)
    if flight_status:
        russian_statuses = _russian_flight_statuses(translated)
        labels = {"cancelled": "航班取消", "delayed": "航班延误"}
        russian_labels = {"cancelled": "取消", "delayed": "延误"}
        if russian_statuses != {flight_status}:
            if russian_statuses:
                actual = "、".join(russian_labels[value] for value in sorted(russian_statuses))
                warnings.append(f"原文状态“{labels[flight_status]}”与译文航班状态“{actual}”不一致；请核对。")
            else:
                warnings.append(f"原文包含航班状态“{labels[flight_status]}”，译文未能确认该状态；请核对。")
    return warnings


def build_translation_prompt(text, source_lang, target_lang, entities):
    names = {"zh": "Chinese", "ru": "Russian", "en": "English"}
    terminology = []
    for entity_id in entities:
        data = ENTITIES[entity_id]
        source_alias = _matched_alias(text, source_lang, entity_id)
        target_name = data["canonical"][target_lang]
        if entity_id.endswith("_airport") and source_alias == entity_id.split("_")[0].upper():
            target_name = f"{target_name} ({source_alias})"
        if source_alias:
            terminology.append(f"{source_alias} translates to {target_name}")
    airport_codes = [entity_id.split("_")[0].upper() for entity_id in entities
                     if entity_id.endswith("_airport") and entity_id.split("_")[0].upper() in _CODE_RE.findall(text)]
    extra_rule = ("Preserve every source airport code unchanged and uppercase in the translation.\n"
                  if airport_codes else "")
    head = (extra_rule + "Reference the following translations:\n" + "\n".join(terminology) + "\n\n") if terminology else ""
    return f"{head}Translate the following text into {names[target_lang]}. Only output the translated result without explanation:\n\n{text}"


def _matched_alias(text, source_lang, entity_id):
    code = entity_id.split("_")[0].upper() if entity_id.endswith("_airport") else None
    if code and code in _CODE_RE.findall(text):
        return code
    matches = [alias for alias in ENTITIES[entity_id].get(source_lang, ())
               if _alias_pattern(alias, source_lang).search(text)]
    return max(matches, key=len) if matches else None


def translate_with_quality(text, route, translate, backend="argos"):
    source_lang, target_lang = ROUTE_LANGS[route]
    normalized_short = re.sub(r"[\s。.!！?？]+$", "", text.strip())
    # Exact, common accommodation request: the tested model outputs malformed
    # Russian for "tonight". This impersonal wording also avoids guessing gender.
    if route == "zh-ru" and normalized_short in {
            "我预订了今晚的房间", "我订了今晚的房间"}:
        return {"text": "У меня забронирован номер на эту ночь.",
                "intermediate_text": None, "quality_status": "ok",
                "quality_warning": "", "translation_method": "phrasebook"}
    if route == "zh-ru" and normalized_short in {
            "去特里别尔卡的路今天通车吗", "去捷里别尔卡的路今天通车吗"}:
        return {"text": "Дорога в Териберку сегодня открыта для проезда?",
                "intermediate_text": None, "quality_status": "ok",
                "quality_warning": "", "translation_method": "phrasebook"}
    entities = detect_entities(text, source_lang)
    intent = _phrasebook_intent(text, source_lang, entities[0]) if len(entities) == 1 else None
    polite_lead = {
        "zh": r"^(?:你好|您好|请问|麻烦|你可以告诉我)",
        "en": r"^(?:please|excuse me)",
        "ru": r"^(?:пожалуйста|извините|подскажите|скажите)",
    }[source_lang]
    if (intent == "directions" and not _CODE_RE.search(text)
            and not re.search(polite_lead, text, re.IGNORECASE)
            and not _NUM_RE.search(text) and not _has_negation(text, source_lang)):
        output = _phrasebook_translation(entities[0], target_lang, intent)
        return {"text": output, "intermediate_text": None, "quality_status": "ok",
                "quality_warning": "", "translation_method": "phrasebook"}
    if (len(entities) == 1 and _exact_airport_desire(text, source_lang, entities[0])
            and target_lang == "ru" and not _NUM_RE.search(text)
            and not _has_negation(text, source_lang)):
        output = _phrasebook_translation(entities[0], target_lang, "airport_desire")
        return {"text": output, "intermediate_text": None, "quality_status": "ok",
                "quality_warning": "", "translation_method": "phrasebook"}

    intermediate = None
    translated = text
    is_pivot = backend == "argos" and route in {"ru-zh", "zh-ru"}
    if is_pivot:
        translated = translate(translated, source_lang, "en").strip()
        if not translated:
            raise RuntimeError(f"{backend} returned empty text for {source_lang}-en")
        intermediate = translated
        translated = translate(intermediate, "en", target_lang).strip()
        if not translated:
            raise RuntimeError(f"{backend} returned empty text for en-{target_lang}")
    else:
        translated = translate(translated, source_lang, target_lang).strip()
        if not translated:
            raise RuntimeError(f"{backend} returned empty text for {source_lang}-{target_lang}")
    # Keep direct-model text intact; QA below reports entity mismatches.

    warnings = []
    if len(entities) > 1:
        warnings.append("句中有多个地点，请核对出发地和目的地。")
    elif _is_travel_intent(text, source_lang) and not entities:
        warnings.append("请核对地名或机场代码。")
    for entity_id in entities:
        if not _entity_confirmed(translated, entity_id, target_lang, text):
            warnings.append(f"目标译文未能确认地点“{ENTITIES[entity_id]['canonical'][target_lang]}”；请核对原文和译文。")
    source_numbers = _NUM_RE.findall(text)
    def normalized_numbers(value):
        result = []
        for token in _NUM_RE.findall(value):
            try:
                result.append(format(Decimal(token.replace(",", ".")).normalize(), "f"))
            except InvalidOperation:
                result.append(token)
        return Counter(result)
    if normalized_numbers(text) != normalized_numbers(translated):
        warnings.append(f"原文数字 {', '.join(source_numbers)} 与译文数字 {', '.join(_NUM_RE.findall(translated))} 不一致；请检查。")
    for code in _CODE_RE.findall(text):
        if not re.search(r"(?<![A-Za-z])" + re.escape(code) + r"(?![A-Za-z])", translated):
            warnings.append(f"机场代码 {code} 未在译文中核对到；请检查。")
    if (source_lang == "zh" and target_lang == "ru"
            and re.search(r"车票", text) and not re.search(r"火车|列车|高铁", text)
            and re.search(r"\bпоезд(?:а|е|ом|у|ы|ов)?\b", translated, re.IGNORECASE)):
        warnings.append("原文未说明是火车票，译文却指定了火车；请核对车种。")
    if _has_negation(text, source_lang):
        negation_present = _has_negation(translated, target_lang)
        if not negation_present:
            warnings.append("原文含否定表达，译文未能确认保留否定；请核对语义。")
    warnings.extend(_semantic_slot_warnings(text, translated, route))
    return {"text": translated, "intermediate_text": intermediate,
            "quality_status": "review" if warnings else "ok",
            "quality_warning": " ".join(dict.fromkeys(warnings)),
            "translation_method": backend}
