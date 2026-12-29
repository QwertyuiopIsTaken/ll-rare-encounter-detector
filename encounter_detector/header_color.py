"""Detect a predominantly purple name header, excluding white text/dark scenery."""
import numpy as np


def purple_header_stats(image):
    """Accept a BGR screenshot crop (the MSS/OpenCV channel order)."""
    import cv2
    image = np.asarray(image)
    if image.ndim != 3 or image.shape[2] != 3 or not image.size:
        raise ValueError("Expected a nonempty BGR header image")
    hsv = cv2.cvtColor(image.astype(np.uint8), cv2.COLOR_BGR2HSV)
    hue, saturation, value = hsv[:, :, 0], hsv[:, :, 1], hsv[:, :, 2]
    colored = (saturation >= 65) & (value >= 45)
    purple = colored & (hue >= 125) & (hue <= 165)
    fraction = float(purple.mean())
    dominance = float(purple.sum() / max(1, colored.sum()))
    # Both a substantial area and dominance over other colors are required:
    # a few purple letters or a small decoration on a blue header do not count.
    return {"detected": fraction >= 0.30 and dominance >= 0.65,
            "purple_fraction": fraction, "purple_dominance": dominance}
