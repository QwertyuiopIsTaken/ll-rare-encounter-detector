"""Adapted from the user's ml-audio-processing/cnn.py; returns binary logits."""
from torch import nn


class CNNNetwork(nn.Module):
    def __init__(self):
        super().__init__()
        layers = []
        channels = 1
        for output_channels in (16, 32, 64, 128):
            layers.extend([nn.Conv2d(channels, output_channels, 3, padding=1),
                           nn.ReLU(), nn.MaxPool2d(2)])
            channels = output_channels
        self.conv = nn.Sequential(*layers)
        # Preserve local shimmer evidence, rather than averaging it into silence.
        self.pool = nn.AdaptiveMaxPool2d((1, 1))
        self.classifier = nn.Sequential(nn.Flatten(), nn.Linear(128, 64),
                                        nn.ReLU(), nn.Dropout(0.2), nn.Linear(64, 1))

    def forward(self, x):
        return self.classifier(self.pool(self.conv(x))).squeeze(1)
