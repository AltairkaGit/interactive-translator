"""Evaluate the saved source, hypothesis and reference triples with COMET."""
from pathlib import Path
import json
import hashlib
import argparse
import torch
from comet.models import RegressionMetric
from statistics import mean

HERE = Path(__file__).resolve().parent

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=HERE / "local")
    data = parser.parse_args().data
    torch.set_num_threads(4)
    model = RegressionMetric.load_from_checkpoint(
        str(HERE / "comet/checkpoints/model.ckpt"),
        load_pretrained_weights=False, local_files_only=True,
        pretrained_model=str(HERE / "xlmr"), map_location="cpu", strict=False)
    out = data / "semantic"
    out.mkdir(exist_ok=True)
    predictions = sorted((data / "run").glob("*.json"))
    if not predictions:
        raise FileNotFoundError(f"No predictions in {data / 'run'}")
    for path in predictions:
        dest = out / path.name
        raw = path.read_bytes()
        rows = json.loads(raw)
        records = [dict(src=r["ru"], mt=r["mt"], ref=r["en"]) for r in rows]
        result = model.predict(records, batch_size=8, gpus=0, num_workers=0, progress_bar=False)
        scores = [float(score) for score in result.scores]
        if len(scores) != len(rows):
            raise ValueError(f"{path.name}: incomplete COMET result")
        print(path.stem, mean(scores), flush=True)
        artifact = {"sha256": hashlib.sha256(raw).hexdigest(), "scores": scores}
        dest.write_text(json.dumps(artifact, allow_nan=False, indent=2) + "\n")

if __name__ == "__main__":
    main()
