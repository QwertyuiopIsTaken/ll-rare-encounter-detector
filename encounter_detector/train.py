"""Train the adapted CNN; select on validation, report held-out synthetic results."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import random

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from .cnn import CNNNetwork
from .features import AudioConfig
from .transition_dataset import ShimmerDataset, read_manifest


def metrics(labels, scores, threshold):
    labels = np.asarray(labels, dtype=int)
    predictions = np.asarray(scores) >= threshold
    tp = int(np.sum(predictions & (labels == 1)))
    fp = int(np.sum(predictions & (labels == 0)))
    fn = int(np.sum(~predictions & (labels == 1)))
    tn = int(np.sum(~predictions & (labels == 0)))
    return {"threshold": float(threshold), "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "precision": tp / max(1, tp + fp), "recall": tp / max(1, tp + fn),
            "false_positive_rate": fp / max(1, fp + tn),
            "accuracy": (tp + tn) / max(1, len(labels))}


def calibrate_threshold(labels, scores, max_fpr=0.01):
    """Maximize recall subject to an empirical validation FPR limit; handle ties."""
    labels, scores = np.asarray(labels), np.asarray(scores, dtype=np.float64)
    if set(labels.tolist()) != {0, 1} or not np.isfinite(scores).all():
        raise ValueError("Calibration needs finite scores and both classes")
    # Include the reject-all operating point, even if sigmoid saturates at 1.
    unique = np.unique(scores)
    # Place thresholds between observed scores, giving a margin on either side.
    candidates = np.concatenate(([0.0], (unique[:-1] + unique[1:]) / 2,
                                  [np.nextafter(unique[-1], np.inf)]))
    eligible = [metrics(labels, scores, t) for t in candidates]
    eligible = [m for m in eligible if m["false_positive_rate"] <= max_fpr]
    chosen = max(eligible, key=lambda m: (m["recall"], -m["false_positive_rate"],
                                         m["precision"], m["threshold"]))
    if chosen["recall"] == 0:
        print("WARNING: no positive validation examples pass the false-positive constraint.", flush=True)
    return chosen


def evaluate(model, loader, device):
    model.eval()
    total_loss, labels, scores = 0.0, [], []
    with torch.inference_mode():
        for features, targets in loader:
            logits = model(features.to(device))
            total_loss += nn.functional.binary_cross_entropy_with_logits(
                logits, targets.to(device), reduction="sum").item()
            scores.extend(logits.sigmoid().cpu().tolist())
            labels.extend(targets.tolist())
    return total_loss / len(loader.dataset), labels, scores


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=Path("dataset/manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("saved_models/shimmer.pt"))
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--patience", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    parser.add_argument("--max-fpr", type=float, default=0.01)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = parser.parse_args()
    if min(args.epochs, args.patience, args.batch_size, args.threads) < 1:
        parser.error("epochs, patience, batch-size, and threads must be positive")
    if not 0 <= args.max_fpr < 1 or args.learning_rate <= 0:
        parser.error("Need 0 <= max-fpr < 1 and learning-rate > 0")
    if args.output.exists() or args.output.with_suffix(".metrics.json").exists():
        parser.error("Output already exists; use a new --output to preserve the previous model")
    torch.set_num_threads(args.threads)
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    if torch.cuda.is_available():
        torch.cuda.manual_seed_all(args.seed)
    manifest = read_manifest(args.manifest)
    config = AudioConfig(sample_rate=manifest["sample_rate"], seconds=manifest["seconds"])
    datasets = {}
    for split in ("train", "validation", "test"):
        print(f"Loading {split} features...", flush=True)
        datasets[split] = ShimmerDataset(args.manifest, manifest, split, config)
    loaders = {s: DataLoader(d, batch_size=args.batch_size, shuffle=(s == "train"),
                              num_workers=0) for s, d in datasets.items()}
    model = CNNNetwork().to(args.device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)
    loss_fn = nn.BCEWithLogitsLoss()
    best_loss, best_state, best_epoch, stale, history = float("inf"), None, 0, 0, []
    for epoch in range(1, args.epochs + 1):
        model.train()
        total = 0.0
        for features, targets in loaders["train"]:
            features, targets = features.to(args.device), targets.to(args.device)
            # Small frequency/time masks; validation and inference remain deterministic.
            features = features.clone()
            if random.random() < 0.5:
                start = random.randrange(features.shape[-2] - 3)
                features[:, :, start:start + 3, :] = -1
            optimizer.zero_grad(set_to_none=True)
            loss = loss_fn(model(features), targets)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5)
            optimizer.step()
            total += loss.item() * len(targets)
        validation_loss, _, _ = evaluate(model, loaders["validation"], args.device)
        history.append({"epoch": epoch, "train_loss": total / len(datasets["train"]),
                        "validation_loss": validation_loss})
        print(f"Epoch {epoch:02d}: train={history[-1]['train_loss']:.5f} "
              f"validation={validation_loss:.5f}", flush=True)
        if validation_loss < best_loss:
            best_loss, best_epoch, stale = validation_loss, epoch, 0
            best_state = copy.deepcopy({k: v.cpu() for k, v in model.state_dict().items()})
        else:
            stale += 1
            if stale >= args.patience:
                break
    model.load_state_dict(best_state)
    _, val_labels, val_scores = evaluate(model, loaders["validation"], args.device)
    calibration = calibrate_threshold(val_labels, val_scores, args.max_fpr)
    _, test_labels, test_scores = evaluate(model, loaders["test"], args.device)
    test_metrics = metrics(test_labels, test_scores, calibration["threshold"])
    report = {"best_epoch": best_epoch, "validation": calibration, "test": test_metrics,
              "history": history, "training_arguments": vars(args) | {
                  "manifest": str(args.manifest.resolve()), "output": str(args.output.resolve())},
              "counts": {s: len(d) for s, d in datasets.items()},
              "warning": "Synthetic clips share one shimmer template. Real gameplay accuracy is unmeasured.",
              "test_predictions": [{"path": r["path"], "label": int(y), "score": float(p)}
                                   for r, y, p in zip(datasets["test"].rows, test_labels, test_scores)]}
    checkpoint = {"format_version": 1, "model_state": best_state,
                  "audio_config": config.to_dict(), "threshold": calibration["threshold"],
                  "seed": args.seed, "best_epoch": best_epoch,
                  "manifest_sha256": hashlib.sha256(args.manifest.read_bytes()).hexdigest(),
                  "validation": calibration, "synthetic_test": test_metrics}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    torch.save(checkpoint, args.output)
    args.output.with_suffix(".metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print("Validation:", json.dumps(calibration), flush=True)
    print("Held-out synthetic test:", json.dumps(test_metrics), flush=True)
    print(f"Saved {args.output.resolve()} (best epoch {best_epoch})", flush=True)
    print(report["warning"], flush=True)


if __name__ == "__main__":
    main()
