"""Offline OCR of a selected name rectangle, requested only for new encounters."""
import queue
import time

from encounters import classify_name
from header_color import purple_header_stats


def make_engine():
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1,
                    det_use_cuda=False, rec_use_cuda=False, cls_use_cuda=False)


def read_name(engine, image):
    # The user already selected a single line. Bypass full-page text detection
    # and angle classification, which otherwise dominate the per-encounter cost.
    result, _ = engine(image, use_det=False, use_cls=False)
    if not result:
        return "", 0.0
    # The selection should contain the name only. Reject multiple lines rather
    # than treating random menu text as an ordinary animal name.
    if len(result) != 1:
        return "", 0.0
    return result[0][0], float(result[0][1])


def vision_loop(region, protected, requests, results, stopped, engine,
                detect_corrupted=False, read_names=True):
    import mss
    import numpy as np
    with mss.mss() as screen:
        while not stopped.is_set():
            try:
                encounter_id, onset, due = requests.get(timeout=0.1)
            except queue.Empty:
                continue
            # The scan wait is always exactly one second less than click delay.
            for attempt in range(4):
                target = due - 1.0 + attempt * 0.15
                if stopped.wait(max(0, target - time.monotonic())):
                    return
                if stopped.is_set() or time.monotonic() >= due:
                    break
                image = np.asarray(screen.grab(region))[:, :, :3].copy()
                if detect_corrupted and purple_header_stats(image)["detected"]:
                    results.put((encounter_id, "corrupted", "", time.monotonic()))
                    break
                if not read_names:
                    continue
                text, confidence = read_name(engine, image)
                outcome, name = classify_name(text, confidence, protected)
                results.put((encounter_id, outcome, name, time.monotonic()))
                if outcome == "legendary":
                    break


def vision_worker(*args):
    results = args[3]
    try:
        vision_loop(*args)
    except Exception as exc:
        results.put((None, "error", str(exc), time.monotonic()))
