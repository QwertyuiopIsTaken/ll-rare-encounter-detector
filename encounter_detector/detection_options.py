"""Detection choices shared by the GUI and live runner."""
from dataclasses import dataclass


@dataclass(frozen=True)
class DetectionOptions:
    names: bool = False
    shimmer: bool = True
    corrupted: bool = False

    @classmethod
    def from_settings(cls, settings):
        return cls(bool(settings.get("target_names", settings.get("verify_names", False))),
                   bool(settings.get("detect_shimmer", True)),
                   bool(settings.get("detect_corrupted", False)))

    def validate(self, names=None):
        if not any((self.names, self.shimmer, self.corrupted)):
            raise ValueError("Choose at least one target: listed names, shimmer, or corrupted animals.")
        if self.names and names is not None and not names:
            raise ValueError("Add at least one target name, or turn off listed-name targeting.")

    def load_detector(self, path, threshold=None):
        if not self.shimmer:
            return None
        from .inference import ShimmerDetector
        return ShimmerDetector(path, threshold=threshold)
