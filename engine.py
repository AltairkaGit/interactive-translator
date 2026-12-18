"""Local neural inference for the RU → EN editor."""
import json
import os
from functools import lru_cache
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

import ctranslate2
import sentencepiece

BASE = Path(__file__).resolve().parent
MODEL_DIR = Path(os.getenv("MARIAN_DIR", BASE / ".runtime/models/marian"))
EDITOR_URL = os.getenv("EDITOR_URL", "http://127.0.0.1:8091/v1/chat/completions")


class ModelError(Exception):
    pass


@lru_cache(maxsize=1)
def marian():
    try:
        translator = ctranslate2.Translator(str(MODEL_DIR), device="cpu",
                                            compute_type="int8", intra_threads=int(os.getenv("MT_THREADS", "4")))
        tokenizers = [sentencepiece.SentencePieceProcessor(model_file=str(MODEL_DIR / name))
                      for name in ("source.spm", "target.spm")]
        return translator, *tokenizers
    except (OSError, RuntimeError, ValueError) as exc:
        raise ModelError("Не удалось загрузить OPUS-MT. Проверьте установку весов.") from exc


def translate(source, prefix=""):
    translator, ru, en = marian()
    tokens = ru.encode(source, out_type=str) + ["</s>"]
    if len(tokens) > 510:
        raise ValueError("Слишком длинное исходное предложение. Разделите его на две части.")
    prefix_tokens = en.encode(prefix, out_type=str)
    if len(prefix_tokens) > 480:
        raise ValueError("Принятое начало слишком длинное для модели.")
    result = translator.translate_batch([tokens], target_prefix=[prefix_tokens],
                                        beam_size=4, max_input_length=512, max_decoding_length=512)
    return en.decode(result[0].hypotheses[0])


def edit(instruction, payload, key, value_type, max_tokens):
    shape = {"type": "object", "properties": {key: value_type}, "required": [key],
             "additionalProperties": False}
    body = {"model": "local", "messages": [
        {"role": "system", "content": instruction},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
        "temperature": 0.25, "max_tokens": max_tokens,
        "response_format": {"type": "json_schema", "json_schema": {"name": "reply", "schema": shape}}}
    req = Request(EDITOR_URL, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=150) as resp:
            message = json.load(resp)["choices"][0]
        if message.get("finish_reason") == "length":
            raise ValueError("truncated")
        return json.loads(message["message"]["content"])[key]
    except (OSError, URLError, ValueError, KeyError, IndexError, TypeError) as exc:
        raise ModelError("Редактор Qwen не вернул полный ответ. Проверьте llama-server и повторите запрос.") from exc


def suggestions(source, left, selected, right, style):
    values = edit(
        "Give alternative ENGLISH wordings for the quoted focus. Match its meaning and grammatical role. "
        "Only the focus is being replaced. Return 3 different English substitutes, each ready to paste. "
        "Example: focus 'begin', sentence 'We begin today.' → options: start, commence, get started.",
        {"Original Russian sentence": source, "English sentence": left + "«" + selected + "»" + right,
         "Style preference": style, "Give synonyms or paraphrases of this exact text": selected},
        "options", {"type": "array", "items": {"type": "string"}, "maxItems": 3}, 360)
    return values if isinstance(values, list) else []


def contextual_translation(source, draft, change):
    value = edit(
        "You edit English translations. Return the draft with minimal changes to respect the approved "
        "wording when used in the same sense. Preserve its subject, verb, tense and all details. "
        "Do not repeat the context. Use the Russian sentence to check the intended meaning.",
        {"earlier_edit": {"old": change["old"], "approved": change["approved"], "example": change["english"]},
         "russian": source, "draft_to_edit": draft},
        "translation", {"type": "string"}, 650)
    if not isinstance(value, str) or not value.strip():
        raise ModelError("Редактор вернул пустой перевод. Предыдущая версия сохранена.")
    return value.strip()
