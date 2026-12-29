"""Conservative preprocessing for the game's light lettering on colored headers."""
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


def prepare_lettering(image):
    """Return one enlarged, padded text-only fallback, or None for scenery."""
    import cv2
    mask = bright_letter_mask(image).astype(np.uint8) * 255
    fraction = float((mask > 0).mean())
    if not 0.002 <= fraction <= 0.6:
        return None
    points = cv2.findNonZero(mask)
    x, y, width, height = cv2.boundingRect(points)
    if height < 5 or width < 8:
        return None
    # Isolate the visible letters rather than stretching an entire wide header.
    text = 255 - mask[y:y + height, x:x + width]
    text = cv2.copyMakeBorder(text, 5, 5, 8, 8, cv2.BORDER_CONSTANT, value=255)
    scale = min(4.0, max(1.0, 64 / text.shape[0]))
    text = cv2.resize(text, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return cv2.cvtColor(text, cv2.COLOR_GRAY2BGR)
