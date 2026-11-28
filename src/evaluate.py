"""在指定划分上评估权重，输出指标、per-class 报表与混淆矩阵。

用法：
    uv run python -m src.evaluate --weights runs/resnet18/best.pth
"""

import argparse
import csv
import json
import tomllib
from pathlib import Path

import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from src.dataset import ROOT, ManifestDataset, read_label_names
from src.metrics import macro_f1, ovr_curves, per_class_report
from src.models import build_model
from src.transforms import build_transforms
from src.train import evaluate


def save_confusion_png(confusion, names, path):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, ax = plt.subplots(figsize=(9, 8))
    image = ax.imshow(confusion, cmap="Blues")
    ax.set_xticks(range(len(names)), names, rotation=90, fontsize=7)
    ax.set_yticks(range(len(names)), names, fontsize=7)
    ax.set_xlabel("predicted")
    ax.set_ylabel("true")
    ax.set_title(f"confusion matrix (val={int(confusion.sum())})")
    figure.colorbar(image, ax=ax, fraction=0.046)
    figure.tight_layout()
    figure.savefig(path, dpi=200)
    plt.close(figure)


def save_curves_png(curves, path_roc, path_pr):
    """逐类曲线用细灰线，macro 与 micro 用粗线；20 类全画会糊，重点看汇总线。"""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, ax = plt.subplots(figsize=(7, 6))
    for one in curves["per_class"]:
        ax.plot(one["fpr"].numpy(), one["tpr"].numpy(), color="0.85", linewidth=0.8)
    ax.plot(curves["macro"]["fpr"].numpy(), curves["macro"]["tpr"].numpy(), color="#c0392b", linewidth=2.0,
            label=f"macro (AUC={curves['macro_auc']:.4f})")
    ax.plot(curves["micro"]["fpr"].numpy(), curves["micro"]["tpr"].numpy(), color="#2c3e50", linewidth=1.5,
            linestyle="--", label=f"micro (AUC={curves['micro_auc']:.4f})")
    ax.plot([0, 1], [0, 1], "k:", linewidth=1)
    ax.set_xlabel("false positive rate")
    ax.set_ylabel("true positive rate")
    ax.set_title("ROC (one-vs-rest, gray = per class)")
    ax.legend(loc="lower right", fontsize=9)
    ax.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path_roc, dpi=200)
    plt.close(figure)

    figure, ax = plt.subplots(figsize=(7, 6))
    for one in curves["per_class"]:
        ax.plot(one["recall"].numpy(), one["precision"].numpy(), color="0.85", linewidth=0.8)
    ax.plot(curves["macro"]["recall"].numpy(), curves["macro"]["precision"].numpy(), color="#c0392b", linewidth=2.0,
            label=f"macro (AP={curves['macro_ap']:.4f})")
    ax.plot(curves["micro"]["recall"].numpy(), curves["micro"]["precision"].numpy(), color="#2c3e50", linewidth=1.5,
            linestyle="--", label=f"micro (AP={curves['micro_ap']:.4f})")
    ax.set_xlabel("recall")
    ax.set_ylabel("precision")
    ax.set_title("precision-recall (one-vs-rest, gray = per class)")
    ax.legend(loc="lower left", fontsize=9)
    ax.grid(alpha=0.3)
    figure.tight_layout()
    figure.savefig(path_pr, dpi=200)
    plt.close(figure)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--weights", default="runs/resnet18/best.pth")
    parser.add_argument("--config", default=None, help="默认取权重里保存的配置")
    parser.add_argument("--manifest", default=None, help="默认用配置里的验证集清单")
    parser.add_argument("--split-name", default="val")
    parser.add_argument("--img-size", type=int, default=None)
    parser.add_argument("--batch-size", type=int, default=128)
    args = parser.parse_args()

    checkpoint = torch.load(ROOT / args.weights, map_location="cpu", weights_only=False)
    cfg = tomllib.loads(Path(args.config).read_text(encoding="utf-8")) if args.config else checkpoint["config"]
    img_size = args.img_size or cfg["data"]["img_size"]

    names = read_label_names()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = device.type == "cuda"

    manifest = args.manifest or cfg["data"]["val_manifest"]
    dataset = ManifestDataset(manifest, build_transforms(img_size, train=False))
    loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=False, num_workers=cfg["data"]["num_workers"], pin_memory=device.type == "cuda")

    model = build_model(len(names), pretrained=False).to(device)
    model.load_state_dict(checkpoint["model"])
    criterion = nn.CrossEntropyLoss(label_smoothing=cfg["train"]["label_smoothing"])
    metrics = evaluate(model, loader, criterion, device, len(names), use_amp, return_probs=True)

    out_dir = ROOT / "runs" / f"eval_{args.split_name}"
    out_dir.mkdir(parents=True, exist_ok=True)

    print(f"weights={args.weights} epoch={checkpoint.get('epoch')} split={args.split_name} n={len(dataset)} img_size={img_size}")
    print(f"acc={metrics['acc']:.4f} macro_f1={metrics['macro_f1']:.4f} top3={metrics['top3']:.4f} loss={metrics['loss']:.4f}")

    curves = ovr_curves(metrics["probs"], metrics["targets"])
    print(f"macro_auc={curves['macro_auc']:.4f} macro_ap={curves['macro_ap']:.4f} "
          f"micro_auc={curves['micro_auc']:.4f} micro_ap={curves['micro_ap']:.4f}")

    summary = {
        "split": args.split_name,
        "weights": args.weights,
        "epoch": checkpoint.get("epoch"),
        "n": len(dataset),
        "img_size": img_size,
        "acc": round(metrics["acc"], 6),
        "macro_f1": round(metrics["macro_f1"], 6),
        "top3": round(metrics["top3"], 6),
        "loss": round(metrics["loss"], 6),
        "macro_auc": round(curves["macro_auc"], 6),
        "macro_ap": round(curves["macro_ap"], 6),
        "micro_auc": round(curves["micro_auc"], 6),
        "micro_ap": round(curves["micro_ap"], 6),
    }
    (out_dir / "metrics.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    rows = per_class_report(metrics["confusion"], names)
    print(f"\n{'class':<14}{'n':>5}{'precision':>11}{'recall':>9}{'f1':>8}{'auc':>8}{'ap':>8}")
    for (name, support, precision, recall, f1), one in zip(rows, curves["per_class"]):
        print(f"{name:<14}{support:>5}{precision:>11.4f}{recall:>9.4f}{f1:>8.4f}{one['auc']:>8.4f}{one['ap']:>8.4f}")

    with open(out_dir / "per_class.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["class", "support", "precision", "recall", "f1", "roc_auc", "avg_precision"])
        for (name, support, precision, recall, f1), one in zip(rows, curves["per_class"]):
            writer.writerow([name, support, precision, recall, f1, round(one["auc"], 6), round(one["ap"], 6)])

    with open(out_dir / "confusion_matrix.csv", "w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["true\\pred", *names])
        for name, row in zip(names, metrics["confusion"].tolist()):
            writer.writerow([name, *row])

    save_confusion_png(metrics["confusion"], names, out_dir / "confusion_matrix.png")
    save_curves_png(curves, out_dir / "roc_curve.png", out_dir / "pr_curve.png")
    print(f"\nsaved -> {out_dir}")
    print("  per_class.csv  confusion_matrix.csv  metrics.json  confusion_matrix.png  roc_curve.png  pr_curve.png")

    worst = sorted(rows, key=lambda row: row[4])[:5]
    print("\n最低 F1 的 5 类：" + ", ".join(f"{name}({f1:.3f})" for name, _, _, _, f1 in worst))


if __name__ == "__main__":
    main()
