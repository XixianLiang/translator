#!/usr/bin/env python3
"""Small, repeatable travel-text comparison for local MLX Hy-MT2 checkpoints.

Usage: .venv-hymt/bin/python tools/compare_travel_models.py MODEL_PATH > results.jsonl
This is an inspection set, not an automatic accuracy score.
"""
import argparse
import json
import time

import mlx.core as mx
from mlx_lm import generate, load

from travel_quality import build_translation_prompt, detect_entities, translate_with_quality
from travel_quality import ENTITIES, ROUTE_LANGS, _matched_alias


CASES = [
    ("zh-ru", "你好你可以告诉我红场怎么走吗"),
    ("zh-ru", "带我去红场。"),
    ("zh-ru", "我不想去红场，我想去特里别尔卡。"),
    ("zh-ru", "我想从摩尔曼斯克去特里别尔卡。"),
    ("zh-ru", "明天从CAN飞往SVO。"),
    ("zh-ru", "我后天从SVO转机去MMK。"),
    ("zh-ru", "从摩尔曼斯克到特里别尔卡的车多少钱？"),
    ("zh-ru", "去红场的车票是150卢布，不是15卢布。"),
    ("zh-ru", "请在这里停车，我要下车。"),
    ("zh-ru", "请问能刷卡吗？"),
    ("zh-ru", "我预订了今晚的房间。"),
    ("zh-ru", "我的航班取消了，我需要改签。"),
    ("zh-ru", "去特里别尔卡的路今天通车吗？"),
    ("zh-ru", "我的护照丢了，请帮我报警。"),
    ("ru-zh", "Как пройти на Красную площадь?"),
    ("ru-zh", "Мне нужен билет до Териберки."),
    ("ru-zh", "Отвезите меня в аэропорт Мурманска, пожалуйста."),
    ("ru-zh", "Сегодня дорога в Териберку закрыта из-за погоды."),
    ("ru-zh", "Автобус отправляется в 15:30, а не в 13:30."),
    ("ru-zh", "Вы можете оплатить картой?"),
    ("en-ru", "How do I get to the nearest metro station?"),
    ("en-ru", "Can you take me to Red Square?"),
    ("en-ru", "My flight from CAN to SVO has been delayed."),
    ("ru-en", "Где находится ближайшая станция метро?"),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_path")
    parser.add_argument("--prompt-style", choices=("current", "official", "legacy-mixed"), default="current")
    parser.add_argument("--cases-file", help="JSONL with id, scenario, route and source fields")
    args = parser.parse_args()
    if args.cases_file:
        with open(args.cases_file, encoding="utf-8") as source_file:
            cases = [json.loads(line) for line in source_file if line.strip()]
        for case in cases:
            if case.get("route") not in ROUTE_LANGS or not isinstance(case.get("source"), str):
                parser.error("cases must contain a supported route and string source")
    else:
        cases = [{"route": route, "source": source} for route, source in CASES]
    model, tokenizer = load(args.model_path, tokenizer_config={"local_files_only": True})
    stream = mx.new_thread_unsafe_stream(mx.gpu)

    def translate(text, source, target):
        entities = detect_entities(text, source)
        if args.prompt_style == "official":
            terms = []
            for entity_id in entities:
                alias = _matched_alias(text, source, entity_id)
                if alias:
                    target_name = ENTITIES[entity_id]["canonical"][target]
                    if entity_id.endswith("_airport") and alias in {"CAN", "SVO", "MMK"}:
                        target_name += f" ({alias})"
                    terms.append((alias, target_name))
            if source == "zh" or target == "zh":
                glossary = "参考下面的翻译：\n" + "\n".join(f"{s} 翻译成 {t}" for s, t in terms) + "\n\n" if terms else ""
                prompt = (f"{glossary}将以下文本翻译为{'俄语' if target == 'ru' else '中文'}，"
                          f"注意只需要输出翻译后的结果，不要额外解释：\n\n{text}")
            else:
                glossary = "Reference the following translations:\n" + "\n".join(f"{s} translates to {t}" for s, t in terms) + "\n\n" if terms else ""
                prompt = (f"{glossary}Translate the following text into {'Russian' if target == 'ru' else 'English'}. "
                          f"Note that you should only output the translated result without any additional explanation:\n\n{text}")
        else:
            prompt = build_translation_prompt(text, source, target, entities)
            if args.prompt_style == "legacy-mixed":
                prompt = prompt.replace("into Chinese.", "into 中文.").replace(
                    "into Russian.", "into 俄语.").replace("into English.", "into 英语.")
        encoded = tokenizer.apply_chat_template([{"role": "user", "content": prompt}],
                                                tokenize=False, add_generation_prompt=True)
        with mx.stream(stream):
            return generate(model, tokenizer, prompt=encoded, max_tokens=256,
                            sampler=lambda logits: mx.argmax(logits, axis=-1)).strip()

    for case in cases:
        route, source = case["route"], case["source"]
        started = time.monotonic()
        result = translate_with_quality(source, route, translate, backend="hymt")
        print(json.dumps({**{k: case[k] for k in ("id", "scenario") if k in case},
                          "route": route, "source": source, "translation": result["text"],
                          "method": result["translation_method"], "qa": result["quality_status"],
                          "warning": result["quality_warning"],
                          "elapsed_ms": round((time.monotonic() - started) * 1000)},
                         ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
