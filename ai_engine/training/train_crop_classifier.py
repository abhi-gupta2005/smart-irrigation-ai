"""Train the crop-identification CNN from a folder of labelled images.

Dataset layout (one sub-folder per class):

    ai_engine/data/crop_images/
        wheat/img001.jpg ...
        tomato/...

Examples
--------
    # transfer learning (recommended; downloads ImageNet weights once)
    python -m ai_engine.training.train_crop_classifier --arch mobilenet_v3_small --pretrained --epochs 15

    # no internet / CPU only
    python -m ai_engine.training.train_crop_classifier --arch small_cnn --epochs 25 --image-size 128

The best epoch (highest validation accuracy) is saved as a new registry version under
ai_engine/models/crop_identification/ together with its metrics. Accuracy is whatever
this script measures on the held-out validation split – nothing is assumed.
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import torch
from torch import nn
from torch.utils.data import DataLoader, Subset
from torchvision import datasets, transforms

from ai_engine.crop_identification.model import ARCHITECTURES, IMAGENET_MEAN, IMAGENET_STD, build_model
from ai_engine.inference.registry import CROP_ID_DIR_NAME, ModelRegistry

ROOT = Path(__file__).resolve().parents[1]


def make_loaders(data_dir: Path, image_size: int, batch_size: int, val_fraction: float, seed: int,
                 workers: int):
    normalize = transforms.Normalize(IMAGENET_MEAN, IMAGENET_STD)
    train_tf = transforms.Compose([
        transforms.RandomResizedCrop(image_size, scale=(0.6, 1.0)),
        transforms.RandomHorizontalFlip(), transforms.RandomVerticalFlip(),
        transforms.ColorJitter(brightness=0.25, contrast=0.25, saturation=0.2, hue=0.03),
        transforms.ToTensor(), normalize,
    ])
    eval_tf = transforms.Compose([
        transforms.Resize(int(image_size * 1.15)), transforms.CenterCrop(image_size),
        transforms.ToTensor(), normalize,
    ])
    base = datasets.ImageFolder(str(data_dir))
    if len(base.classes) < 2:
        raise SystemExit(f"Need at least 2 class folders in {data_dir}, found {len(base.classes)}.")
    generator = torch.Generator().manual_seed(seed)
    order = torch.randperm(len(base), generator=generator).tolist()
    n_val = max(len(base.classes), int(len(base) * val_fraction))
    val_idx, train_idx = order[:n_val], order[n_val:]
    train_ds = Subset(datasets.ImageFolder(str(data_dir), transform=train_tf), train_idx)
    val_ds = Subset(datasets.ImageFolder(str(data_dir), transform=eval_tf), val_idx)
    train = DataLoader(train_ds, batch_size=batch_size, shuffle=True, num_workers=workers, drop_last=False)
    val = DataLoader(val_ds, batch_size=batch_size, shuffle=False, num_workers=workers)
    return train, val, base.classes, len(train_idx), len(val_idx)


@torch.no_grad()
def evaluate(model: nn.Module, loader: DataLoader, device: torch.device, num_classes: int) -> dict:
    model.eval()
    confusion = torch.zeros(num_classes, num_classes, dtype=torch.long)
    for images, labels in loader:
        preds = model(images.to(device)).argmax(dim=1).cpu()
        for t, p in zip(labels, preds):
            confusion[t, p] += 1
    total = int(confusion.sum())
    correct = int(confusion.diag().sum())
    recall = (confusion.diag().float() / confusion.sum(dim=1).clamp(min=1).float()).tolist()
    precision = (confusion.diag().float() / confusion.sum(dim=0).clamp(min=1).float()).tolist()
    return {"accuracy": correct / max(1, total), "per_class_recall": recall,
            "per_class_precision": precision, "confusion_matrix": confusion.tolist(), "samples": total}


def train(args: argparse.Namespace) -> dict:
    torch.manual_seed(args.seed)
    device = torch.device("cuda" if torch.cuda.is_available() and not args.cpu else "cpu")
    train_loader, val_loader, classes, n_train, n_val = make_loaders(
        args.data_dir, args.image_size, args.batch_size, args.val_fraction, args.seed, args.workers)
    print(f"{len(classes)} classes | {n_train} training / {n_val} validation images | device: {device}")
    model = build_model(args.arch, len(classes), pretrained=args.pretrained).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=max(1, args.epochs))
    criterion = nn.CrossEntropyLoss(label_smoothing=0.05)

    best = {"accuracy": -1.0}
    best_state = None
    history = []
    started = time.time()
    for epoch in range(1, args.epochs + 1):
        model.train()
        running, seen = 0.0, 0
        for images, labels in train_loader:
            images, labels = images.to(device), labels.to(device)
            optimizer.zero_grad()
            loss = criterion(model(images), labels)
            loss.backward()
            optimizer.step()
            running += loss.item() * len(labels)
            seen += len(labels)
        scheduler.step()
        metrics = evaluate(model, val_loader, device, len(classes))
        history.append({"epoch": epoch, "train_loss": running / max(1, seen), "val_accuracy": metrics["accuracy"]})
        print(f"epoch {epoch:3d}  train loss {running / max(1, seen):.4f}  val accuracy {metrics['accuracy']:.4f}")
        if metrics["accuracy"] > best["accuracy"]:
            best = metrics
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    version = datetime.now(timezone.utc).strftime("v%Y%m%d-%H%M%S")
    registry = ModelRegistry(CROP_ID_DIR_NAME, args.models_dir)
    out_dir = registry.version_dir(version)
    out_dir.mkdir(parents=True, exist_ok=True)
    torch.save(best_state, out_dir / "model.pt")
    metadata = {
        "version": version, "created_at": datetime.now(timezone.utc).isoformat(), "arch": args.arch,
        "pretrained_backbone": bool(args.pretrained), "classes": classes, "input_size": args.image_size,
        "mean": IMAGENET_MEAN, "std": IMAGENET_STD, "epochs": args.epochs,
        "best_val_accuracy": best["accuracy"], "validation": best, "history": history,
        "dataset": {"path": str(args.data_dir), "training_images": n_train, "validation_images": n_val},
        "synthetic_smoke_test": bool(args.synthetic_smoke_test),
        "training_seconds": round(time.time() - started, 1),
        "libraries": {"torch": torch.__version__},
    }
    (out_dir / "metadata.json").write_text(json.dumps(metadata, indent=2))
    registry.register(version, {"created_at": metadata["created_at"], "arch": args.arch,
                                "val_accuracy": best["accuracy"], "classes": len(classes)},
                      activate=not args.no_activate)
    print(f"Saved {version} to {out_dir} (best validation accuracy {best['accuracy']:.4f})")
    return metadata


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Train the crop-identification CNN")
    p.add_argument("--data-dir", type=Path, default=ROOT / "data" / "crop_images")
    p.add_argument("--models-dir", type=Path, default=ROOT / "models")
    p.add_argument("--arch", choices=ARCHITECTURES, default="mobilenet_v3_small")
    p.add_argument("--pretrained", action="store_true", help="start from ImageNet weights (needs internet once)")
    p.add_argument("--epochs", type=int, default=15)
    p.add_argument("--batch-size", type=int, default=32)
    p.add_argument("--image-size", type=int, default=160)
    p.add_argument("--lr", type=float, default=1e-3)
    p.add_argument("--val-fraction", type=float, default=0.2)
    p.add_argument("--workers", type=int, default=0)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--cpu", action="store_true")
    p.add_argument("--no-activate", action="store_true")
    p.add_argument("--synthetic-smoke-test", action="store_true",
                   help="mark the model as trained on synthetic images (pipeline test only)")
    args = p.parse_args(argv)
    if not args.data_dir.exists():
        raise SystemExit(f"Dataset folder not found: {args.data_dir}\nSee ai_engine/README.md for the layout.")
    return args


if __name__ == "__main__":
    train(parse_args())
