#!/usr/bin/env python3
"""Evaluate the local TranslateGemma model on fixed travel text cases.

Example:
  HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv-hymt/bin/python \
    tools/eval_translategemma.py --cases evals/travel_dialogue_enru_20260929.jsonl
"""

import argparse
import json
import time
from pathlib import Path

import mlx.core as mx
from mlx_lm import load, stream_generate
from mlx_lm.tokenizer_utils import TokenizerWrapper

from travel_quality import (
    ENTITIES, _CODE_RE, _matched_alias, detect_entities, translate_with_quality,
)


ROOT = Path(__file__).resolve().parents[1]
MODEL = ROOT / "models" / "TranslateGemma-12B-4bit"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument(
        "--engineering", action="store_true",
        help="Use the same matched terminology, phrasebook and QA as Hy-MT2",
    )
    args = parser.parse_args()

    model, tokenizer = load(str(MODEL), tokenizer_config={"local_files_only": True})
    # TranslateGemma ends a reply with <end_of_turn>, while the converted
    # tokenizer only advertises <eos>. Treat either token as a stop marker.
    end_turn_id = tokenizer.convert_tokens_to_ids("<end_of_turn>")
    if isinstance(tokenizer, TokenizerWrapper):
        tokenizer._eos_token_ids.add(end_turn_id)
    else:
        tokenizer = TokenizerWrapper(
            tokenizer, eos_token_ids={tokenizer.eos_token_id, end_turn_id}
        )
    stream = mx.new_thread_unsafe_stream(mx.gpu)
    with args.cases.open(encoding="utf-8") as source_file:
        for index, line in enumerate(source_file):
            if args.limit is not None and index >= args.limit:
                break
            case = json.loads(line)
            started = time.monotonic()
            stats = {}

            def translate(text, source, target):
                prompt = tokenizer.apply_chat_template(
                    [{"role": "user", "content": [{
                        "type": "text",
                        "source_lang_code": source,
                        "target_lang_code": target,
                        "text": text,
                    }]}],
                    tokenize=False,
                    add_generation_prompt=True,
                )
                if args.engineering:
                    entities = detect_entities(text, source)
                    terms = []
                    for entity_id in entities:
                        alias = _matched_alias(text, source, entity_id)
                        if not alias:
                            continue
                        target_name = ENTITIES[entity_id]["canonical"][target]
                        if (entity_id.endswith("_airport")
                                and alias == entity_id.split("_")[0].upper()):
                            target_name += f" ({alias})"
                        terms.append(f"{alias} translates to {target_name}")
                    if terms:
                        instruction = ""
                        if _CODE_RE.search(text):
                            instruction += (
                                "Preserve every source airport code unchanged and "
                                "uppercase in the translation.\n"
                            )
                        instruction += (
                            "Reference the following translations:\n"
                            + "\n".join(terms) + "\n\n"
                        )
                        marker = "Produce only the "
                        if marker not in prompt:
                            raise RuntimeError("TranslateGemma chat template changed")
                        prompt = prompt.replace(marker, instruction + marker, 1)
                with mx.stream(stream):
                    responses = stream_generate(
                        model, tokenizer, prompt=prompt, max_tokens=384,
                        sampler=lambda logits: mx.argmax(logits, axis=-1),
                    )
                    chunks = []
                    for response in responses:
                        chunks.append(response.text)
                stats.update({
                    "generation_tokens": response.generation_tokens,
                    "peak_memory_gb": round(response.peak_memory, 2),
                    "finish_reason": response.finish_reason,
                })
                return "".join(chunks).strip()

            if args.engineering:
                result = translate_with_quality(
                    case["source"], case["route"], translate, backend="gemma"
                )
                translation = result["text"]
                engineering = {
                    "method": result["translation_method"],
                    "qa": result["quality_status"],
                    "warning": result["quality_warning"],
                }
            else:
                source, target = case["route"].split("-")
                translation = translate(case["source"], source, target)
                engineering = {}
            print(json.dumps({
                **{key: case[key] for key in ("id", "scenario") if key in case},
                "route": case["route"],
                "source": case["source"],
                "translation": translation,
                "elapsed_ms": round((time.monotonic() - started) * 1000),
                **engineering,
                **stats,
            }, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
