"""Crop-identification network definitions (PyTorch).

Architectures
-------------
* ``small_cnn``            – compact CNN defined here; trains on a laptop CPU, needs no downloads.
* ``mobilenet_v3_small``   – torchvision backbone; with ``pretrained=True`` it starts from ImageNet
* ``resnet18``               weights (downloaded by torchvision on first use) for transfer learning.
"""
from __future__ import annotations

import torch
from torch import nn

ARCHITECTURES = ("small_cnn", "mobilenet_v3_small", "resnet18")
IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)


class SmallCropCNN(nn.Module):
    """Four conv blocks + global average pooling. ~0.4 M parameters."""

    def __init__(self, num_classes: int, width: int = 32) -> None:
        super().__init__()

        def block(cin: int, cout: int) -> nn.Sequential:
            return nn.Sequential(
                nn.Conv2d(cin, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
                nn.Conv2d(cout, cout, 3, padding=1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
                nn.MaxPool2d(2),
            )

        self.features = nn.Sequential(block(3, width), block(width, width * 2), block(width * 2, width * 4),
                                      block(width * 4, width * 4))
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.classifier = nn.Sequential(nn.Dropout(0.3), nn.Linear(width * 4, num_classes))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.classifier(torch.flatten(self.pool(self.features(x)), 1))


def build_model(arch: str, num_classes: int, pretrained: bool = False) -> nn.Module:
    if arch == "small_cnn":
        return SmallCropCNN(num_classes)
    if arch in ("mobilenet_v3_small", "resnet18"):
        from torchvision import models

        if arch == "mobilenet_v3_small":
            weights = models.MobileNet_V3_Small_Weights.DEFAULT if pretrained else None
            net = models.mobilenet_v3_small(weights=weights)
            net.classifier[-1] = nn.Linear(net.classifier[-1].in_features, num_classes)
        else:
            weights = models.ResNet18_Weights.DEFAULT if pretrained else None
            net = models.resnet18(weights=weights)
            net.fc = nn.Linear(net.fc.in_features, num_classes)
        return net
    raise ValueError(f"Unknown architecture '{arch}'. Choose one of {ARCHITECTURES}.")
