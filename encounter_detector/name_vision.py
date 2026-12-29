"""Offline OCR of a selected name rectangle, requested only for new encounters."""
import queue
import time
from pathlib import Path
import json

from .encounters import classify_name, normalize_name
from .header_color import purple_header_stats
from .ocr_preprocess import crop_diagnosis


def save_unknown_crop(image, directory, encounter_id, attempt, region, text, confidence, click_number=1):
    """Save the exact unprocessed crop and metadata; never a full-screen capture."""
    from PIL import Image
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"encounter_{encounter_id}_click_{click_number}_read_{attempt + 1}_{time.time_ns()}"
    path = directory / (stem + ".png")
    Image.fromarray(image[:, :, ::-1].copy()).save(path)
    metadata = {"id": encounter_id, "click_number": click_number, "attempt": attempt + 1, "time_unix": time.time(),
                "region": region, "ocr_text": text, "confidence": float(confidence),
                **crop_diagnosis(image), "crop_path": str(path.resolve())}
    sidecar = path.with_suffix(".json")
    sidecar.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return {"crop_path": str(path.resolve()), "diagnostic_path": str(sidecar.resolve())}


def make_engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1,
                    det_use_cuda=False, rec_use_cuda=False, cls_use_cuda=False)


def read_name(engine, image):
    # The user already selected a single line. Bypass full-page text detection
    # and angle classification, which otherwise dominate the per-encounter cost.
    result, _ = engine(image, use_det=False, use_cls=False)
    def candidate(result):
        if not result or len(result) != 1:
            return "", 0.0
        text, confidence = result[0][0].strip(), float(result[0][1])
        return (text, confidence) if text else ("", 0.0)

    return candidate(result)


def vision_loop(region, protected, requests, results, stopped, engine,
                detect_corrupted=False, read_names=True, diagnostics_dir=None, match_names=True):
    import mss
    import numpy as np
    with mss.mss() as screen:
        while not stopped.is_set():
            try:
                request = requests.get(timeout=0.1)
                encounter_id, onset, due = request[:3]
                click_number = request[3] if len(request) > 3 else 1
            except queue.Empty:
                continue
            # Two fresh captures close to each click, including the backup.
            finished = False
            completed_reads = 0
            for attempt in range(2):
                target = due - 0.5 + attempt * 0.2
                if stopped.wait(max(0, target - time.monotonic())):
                    return
                if stopped.is_set() or time.monotonic() >= due:
                    break
                image = np.asarray(screen.grab(region))[:, :, :3].copy()
                if detect_corrupted and purple_header_stats(image)["detected"]:
                    results.put((encounter_id, "corrupted", "", time.monotonic(), {"click_number": click_number}))
                    finished = True
                    break
                completed_reads += 1
                if not read_names:
                    continue
                text, confidence = read_name(engine, image)
                if match_names:
                    outcome, name = classify_name(text, confidence, protected)
                else:
                    outcome, name = ("not_listed", text.strip()) if normalize_name(text) else ("unreadable", "")
                details = {"confidence": float(confidence), "click_number": click_number}
                if diagnostics_dir is not None and (outcome == "unreadable" or name.casefold() == "unknown"):
                    details.update(crop_diagnosis(image))
                    try:
                        details.update(save_unknown_crop(image, diagnostics_dir, encounter_id, attempt, region, text, confidence, click_number))
                    except OSError as exc:
                        details["diagnostic_error"] = str(exc)
                results.put((encounter_id, outcome, name, time.monotonic(), details))
                if outcome == "legendary":
                    finished = True
                    break
            if not finished:
                results.put((encounter_id, "scan_complete" if completed_reads == 2 else "scan_incomplete", "", time.monotonic(), {"click_number": click_number}))


def vision_worker(*args):
    results = args[3]
    try:
        vision_loop(*args)
    except Exception as exc:
        results.put((None, "error", str(exc), time.monotonic()))
