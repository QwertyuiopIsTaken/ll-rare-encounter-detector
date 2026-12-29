"""Diagnostics for the game's light lettering on colored headers."""
import numpy as np


def bright_letter_mask(image):
    image = np.asarray(image, dtype=np.uint8)
    return (image.min(axis=2) >= 170) & (np.ptp(image.astype(np.int16), axis=2) <= 80)


def crop_diagnosis(image):
    fraction = float(bright_letter_mask(image).mean())
    issue = "no_bright_name_text" if fraction < 0.002 else "ocr_unreadable"
    reason = ("No bright name lettering in selected crop; header may not be visible yet or region may be misplaced"
              if issue == "no_bright_name_text" else "Name-like lettering is present but OCR could not read it")
    return {"ocr_issue": issue, "bright_text_fraction": fraction, "reason": reason}
