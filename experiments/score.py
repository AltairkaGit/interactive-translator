"""Compute automatic scores from predictions paired with a frozen reference set."""
import csv
import hashlib
import json
import argparse
from pathlib import Path
from statistics import median, mean
from unittest.mock import patch
import nltk
from nltk.translate.meteor_score import single_meteor_score
from nltk.tokenize import TreebankWordTokenizer
from sacrebleu.metrics import BLEU, TER

# hLEPOR 0.0.4 tries to fetch Punkt at import. Input already has word boundaries.
with patch.object(nltk, "download", return_value=True):
    from hlepor import hlepor_score

HERE = Path(__file__).resolve().parent
tokenize = TreebankWordTokenizer().tokenize

def evaluate(rows):
    refs = [row["en"] for row in rows]
    texts = [row["mt"] for row in rows]
    ref_words = [tokenize(s) for s in refs]
    mt_words = [tokenize(s) for s in texts]
    return {
        "n": len(rows),
        "COMET": mean(row["comet"] for row in rows),
        "BLEU": BLEU(tokenize="13a").corpus_score(texts, [refs]).score,
        "TER": TER().corpus_score(texts, [refs]).score,
        "METEOR": mean(single_meteor_score(r, m) for r, m in zip(ref_words, mt_words)),
        "hLEPOR": float(hlepor_score([" ".join(x) for x in ref_words],
                                    [" ".join(x) for x in mt_words], separate_punctuation=False)),
        "median_ms": median(row["seconds"] for row in rows) * 1000,
    }

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=HERE / "local")
    data = parser.parse_args().data
    with (HERE / "pairs.tsv").open(encoding="utf-8") as f:
        inputs = list(csv.DictReader(f, delimiter="\t"))
    results = {}
    predictions = sorted((data / "run").glob("*.json"))
    if not predictions:
        raise FileNotFoundError(f"No predictions in {data / 'run'}")
    for path in predictions:
        raw = path.read_bytes()
        rows = json.loads(raw)
        if [{k: row[k] for k in ("genre", "ru", "en")} for row in rows] != inputs:
            raise ValueError(f"{path.name}: mismatched inputs")
        artifact = json.loads((data / "semantic" / path.name).read_text())
        if artifact["sha256"] != hashlib.sha256(raw).hexdigest():
            raise ValueError(f"{path.name}: recompute COMET for changed translations")
        for row, score in zip(rows, artifact["scores"], strict=True):
            row["comet"] = score
        totals = {"all": evaluate(rows)}
        for genre in sorted({row["genre"] for row in rows}):
            totals[genre] = evaluate([r for r in rows if r["genre"] == genre])
        results[path.stem] = totals
        print(path.stem, totals["all"])
    (data / "scores.json").write_text(json.dumps(results, indent=2, allow_nan=False) + "\n")
