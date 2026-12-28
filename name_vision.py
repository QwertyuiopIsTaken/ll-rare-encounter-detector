"""Offline OCR of a selected name rectangle, requested only for new encounters."""
import queue
import time

from encounters import classify_name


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


def vision_loop(region, protected, known, requests, results, stopped, engine, scan_delay=1.2):
    import mss
    import numpy as np
    with mss.mss() as screen:
        while not stopped.is_set():
            try:
                encounter_id, onset, due = requests.get(timeout=0.1)
            except queue.Empty:
                continue
            previous, repeats = None, 0
            final = ("unreadable", "", time.monotonic())
            # Let the encounter UI settle; retries are bounded by its click deadline.
            if stopped.wait(max(0, onset + scan_delay - time.monotonic())):
                return
            for attempt in range(4):
                # Spread checks through the delay, including a final read near
                # the deadline so an early, previous name cannot alone approve.
                target = onset + scan_delay + attempt * max(0, (due - onset - scan_delay - 0.5) / 3)
                if stopped.wait(max(0, target - time.monotonic())):
                    return
                if stopped.is_set() or time.monotonic() >= due:
                    break
                started = time.monotonic()
                image = np.asarray(screen.grab(region))[:, :, :3].copy()
                text, confidence = read_name(engine, image)
                outcome, name = classify_name(text, confidence, protected, known)
                # Results always carry the encounter id; late OCR cannot approve
                # a different encounter or move the scheduled click.
                if outcome == "legendary":
                    results.put((encounter_id, outcome, name, time.monotonic()))
                    break
                if outcome == "ordinary":
                    repeats = repeats + 1 if name == previous else 1
                    previous = name
                    if repeats >= 2:
                        final = (outcome, name, time.monotonic())
                    else:
                        final = ("unreadable", "", started)
                else:
                    previous, repeats = None, 0
                    final = ("unreadable", "", started)
                if stopped.wait(0.15):
                    return
            else:
                results.put((encounter_id, *final))


def vision_worker(*args):
    # Report capture/OCR exceptions to the main loop, where they inhibit clicks.
    results = args[4]
    try:
        vision_loop(*args)
    except Exception as exc:
        results.put((None, "error", str(exc), time.monotonic()))
