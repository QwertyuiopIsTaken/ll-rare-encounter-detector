"""Overlay one call + shimmer, or build a reproducible source-split MP3 dataset."""
import argparse
import hashlib
import json
from pathlib import Path
import random

import numpy as np

from .audio_utils import AUDIO_EXTENSIONS, add_at, load_audio, peak_limit, save_audio


def db_gain(db):
    return 10 ** (db / 20)


def overlay(encounter, shimmer, sample_rate, offset=0, encounter_db=0,
            shimmer_db=0, duration=None):
    if offset < 0 or (duration is not None and duration <= 0):
        raise ValueError("offset must be nonnegative and duration must be positive")
    start = round(offset * sample_rate)
    natural_length = max(len(encounter), start + len(shimmer))
    length = natural_length if duration is None else round(duration * sample_rate)
    if length < natural_length:
        raise ValueError("Duration would truncate a sound; increase it or omit --duration")
    result = np.zeros(length, dtype=np.float32)
    add_at(result, encounter * db_gain(encounter_db), 0)
    add_at(result, shimmer * db_gain(shimmer_db), start)
    return peak_limit(result)


def split_sources(paths, seed):
    """Split before augmentation; identical files cannot cross split boundaries."""
    groups = {}
    for path in sorted(paths):
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        groups.setdefault(digest, []).append(path)
    keys = sorted(groups)
    if len(keys) < 7:
        raise ValueError("Need at least 7 distinct encounter files for train/validation/test")
    random.Random(seed).shuffle(keys)
    held_out = max(1, round(len(keys) * 0.15))
    assignments = {}
    for index, key in enumerate(keys):
        split = "test" if index < held_out else (
            "validation" if index < 2 * held_out else "train")
        for path in groups[key]:
            assignments[path] = (split, key)
    return assignments


def make_dataset(args):
    paths = [p for p in args.encounters.rglob("*")
             if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS]
    assignments = split_sources(paths, args.seed)
    if args.output.exists() and any(args.output.iterdir()):
        raise ValueError(f"Use an empty output directory to avoid stale labels: {args.output}")
    shimmer = load_audio(args.shimmer, args.sample_rate)
    # Remove only leading/trailing digital near-silence, not the shimmer tail.
    active = np.flatnonzero(np.abs(shimmer) > np.abs(shimmer).max() * 0.002)
    if not len(active):
        raise ValueError("The shimmer clip is silent")
    shimmer = shimmer[active[0]:active[-1] + 1]
    if args.seconds < max(1.0, len(shimmer) / args.sample_rate):
        raise ValueError("--seconds must fit the shimmer and be at least one second")
    args.output.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(args.seed)
    length = round(args.seconds * args.sample_rate)
    rows = []
    for source, (split, digest) in sorted(assignments.items()):
        encounter = load_audio(source, args.sample_rate)
        for variant in range(args.variants):
            base = np.zeros(length, dtype=np.float32)
            # Include encounter tails/partial calls, as seen in sliding live windows.
            call_start = int(rng.uniform(-0.25, max(0.01, args.seconds - 0.5))
                             * args.sample_rate)
            call_db = float(rng.uniform(-12, 3))
            # Quiet windows matter too: live capture spends most time between calls.
            include_call = variant % 6 != 0
            if include_call:
                add_at(base, encounter * db_gain(call_db), call_start)
            noise_rms = float(10 ** rng.uniform(-5, -3))
            base += rng.normal(0, noise_rms, length).astype(np.float32)
            shimmer_start = int(rng.uniform(-0.35, args.seconds - 0.85)
                                * args.sample_rate)
            shimmer_db = float(rng.uniform(-15, 1))
            positive = base.copy()
            add_at(positive, shimmer * db_gain(shimmer_db), shimmer_start)
            # Both labels get exactly the same global gain and clipping prevention.
            scale = db_gain(float(rng.uniform(-10, 0))) * min(
                1.0, 0.95 / max(float(np.abs(positive).max()),
                                float(np.abs(base).max()), 1e-8))
            stem = f"{source.stem}_{digest[:10]}_{variant:03d}"
            for label, wave in [(0, base), (1, positive)]:
                relative = Path(split) / ("shimmer" if label else "no_shimmer") / f"{stem}.mp3"
                save_audio(args.output / relative, wave * scale, args.sample_rate)
                rows.append({"path": relative.as_posix(), "label": label,
                             "split": split, "source": str(source.resolve()),
                             "source_sha256": digest, "variant": variant,
                             "encounter_present": include_call,
                             "call_offset_seconds": call_start / args.sample_rate,
                             "shimmer_offset_seconds": shimmer_start / args.sample_rate if label else None,
                             "call_db": call_db, "shimmer_db": shimmer_db if label else None})
    manifest = {"version": 1, "sample_rate": args.sample_rate,
                "seconds": args.seconds, "seed": args.seed,
                "shimmer_source": str(args.shimmer.resolve()),
                "shimmer_sha256": hashlib.sha256(args.shimmer.read_bytes()).hexdigest(),
                "note": "Synthetic evaluation shares one shimmer template; validate on real gameplay.",
                "samples": rows}
    (args.output / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Wrote {len(rows)} MP3 files to {args.output.resolve()}")
    print({s: sum(r["split"] == s for r in rows) for s in ("train", "validation", "test")})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    single = commands.add_parser("pair", help="Overlay two complete sounds")
    single.add_argument("encounter", type=Path)
    single.add_argument("shimmer", type=Path)
    single.add_argument("output", type=Path)
    pairs = commands.add_parser("pairs", help="Overlay every full call with the full shimmer")
    pairs.add_argument("--encounters", type=Path, default=Path("encounter-sounds"))
    pairs.add_argument("--shimmer", type=Path, default=Path("shimmer.mp3"))
    pairs.add_argument("--output", type=Path, default=Path("combined-sounds"))
    for command in (single, pairs):
        command.add_argument("--offset", type=float, default=0, help="Shimmer delay in seconds")
        command.add_argument("--encounter-db", type=float, default=0)
        command.add_argument("--shimmer-db", type=float, default=0)
        command.add_argument("--duration", type=float)
        command.add_argument("--sample-rate", type=int, default=44100)
    batch = commands.add_parser("dataset", help="Export both classes with source-disjoint splits")
    batch.add_argument("--encounters", type=Path, default=Path("encounter-sounds"))
    batch.add_argument("--shimmer", type=Path, default=Path("shimmer.mp3"))
    batch.add_argument("--output", type=Path, default=Path("dataset"))
    batch.add_argument("--variants", type=int, default=12, help="Pairs per animal call")
    batch.add_argument("--seconds", type=float, default=4)
    batch.add_argument("--sample-rate", type=int, default=16000)
    batch.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if args.sample_rate not in (16000, 22050, 24000, 32000, 44100, 48000):
        parser.error("Choose a supported MP3 sample rate (16000 through 48000)")
    try:
        if args.command == "pair":
            if args.output.resolve() in {args.encounter.resolve(), args.shimmer.resolve()}:
                raise ValueError("Output must not overwrite an input")
            if args.output.exists():
                raise ValueError("Output already exists; choose a new filename")
            wave = overlay(load_audio(args.encounter, args.sample_rate),
                           load_audio(args.shimmer, args.sample_rate), args.sample_rate,
                           args.offset, args.encounter_db, args.shimmer_db, args.duration)
            save_audio(args.output, wave, args.sample_rate)
            print(f"Wrote {args.output.resolve()}")
        elif args.command == "pairs":
            paths = sorted(p for p in args.encounters.rglob("*")
                           if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS)
            if not paths:
                raise ValueError("No encounter audio files found")
            if args.output.exists() and any(args.output.iterdir()):
                raise ValueError("Use an empty output directory")
            targets = [p.relative_to(args.encounters).with_suffix(".mp3") for p in paths]
            if len(set(str(p).lower() for p in targets)) != len(targets):
                raise ValueError("Input stems collide; rename conflicting files before exporting")
            shimmer = load_audio(args.shimmer, args.sample_rate)
            for source, target in zip(paths, targets):
                wave = overlay(load_audio(source, args.sample_rate), shimmer, args.sample_rate,
                               args.offset, args.encounter_db, args.shimmer_db, args.duration)
                save_audio(args.output / target, wave, args.sample_rate)
            print(f"Wrote {len(paths)} complete overlays to {args.output.resolve()}")
        else:
            if args.variants <= 0:
                raise ValueError("--variants must be positive")
            make_dataset(args)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Error: {exc}\n")


if __name__ == "__main__":
    main()
