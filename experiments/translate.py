"""Run one local RU→EN model on the fixed set, after a single warm-up."""
import argparse
import csv
import os
import shutil
import json
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen, Request
from contextlib import contextmanager

HERE = Path(__file__).resolve().parent
SERVER = "http://127.0.0.1:18479"

def prompt(name, text):
    if name.startswith("hy"):
        message = "Translate the following segment into English, without additional explanation.\n\n" + text
        if name == "hy7":
            return "<|startoftext|>" + message + "<|extra_0|>"
        return "<｜hy_begin▁of▁sentence｜><｜hy_User｜>" + message + "<｜hy_Assistant｜>"
    return ("<start_of_turn>user\nYou are a professional Russian (ru) to English (en) translator. "
            "Your goal is to accurately convey the meaning and nuances of the original Russian text "
            "while adhering to English grammar, vocabulary, and cultural sensitivities.\n"
            "Produce only the English translation, without any additional explanations or commentary. "
            "Please translate the following Russian text into English:\n\n\n"
            + text + "<end_of_turn>\n<start_of_turn>model\n")

def complete(name, text):
    data = {"prompt": prompt(name, text), "n_predict": 128, "temperature": 0.0,
            "seed": 42, "cache_prompt": False, "stop": ["<end_of_turn>", "<｜hy_place▁holder▁no▁2｜>"]}
    req = Request(SERVER + "/completion", json.dumps(data).encode(), {"Content-Type": "application/json"})
    with urlopen(req, timeout=180) as response:
        result = json.load(response)
    if result.get("stop_type") == "limit" or result.get("truncated"):
        raise ValueError("Generation limit reached")
    return result["content"].strip()

@contextmanager
def translator(args):
    if args.model == "opus":
        sys.path.insert(0, str(args.prototype))
        import engine
        yield engine.translate
        return
    binary = args.prototype / ".runtime/llama.cpp/build/bin/llama-server"
    binary = os.getenv("LLAMA_SERVER") or shutil.which("llama-server") or binary
    proc = subprocess.Popen([str(binary), "-m", str(args.weights / (args.model + ".gguf")),
                             "--host", "127.0.0.1", "--port", "18479", "-c", "1024",
                             "--threads", "4", "-ngl", "99", "--parallel", "1"])
    try:
        for _ in range(240):
            if proc.poll() is not None:
                raise RuntimeError("Server exited during startup")
            try:
                with urlopen(SERVER + "/health", timeout=1) as r:
                    if r.status == 200:
                        break
            except OSError:
                time.sleep(0.5)
        else:
            raise TimeoutError("Server startup timed out")
        yield lambda text: complete(args.model, text)
    finally:
        proc.terminate()
        proc.wait(timeout=30)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=["opus", "hy18", "hy7", "tg4", "tg12", "tg27"])
    parser.add_argument("--weights", type=Path, default=HERE / "weights")
    parser.add_argument("--prototype", type=Path, default=HERE.parent)
    parser.add_argument("--out", type=Path, default=HERE / "local/run")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    with (HERE / "pairs.tsv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    with translator(args) as predict:
        print("Warm-up", predict("Солнце вышло из-за туч."), flush=True)
        for i, row in enumerate(rows):
            start = time.perf_counter()
            output = predict(row["ru"])
            elapsed = time.perf_counter() - start
            if not output:
                raise ValueError(f"Empty translation at {i}")
            row.update(mt=output, seconds=round(elapsed, 6))
            print(i + 1, output, flush=True)
    (args.out / (args.model + ".json")).write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

if __name__ == "__main__":
    main()
