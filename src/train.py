"""ResNet-18 训练入口：手写 train/eval 循环，配置从 TOML 读取。

用法：
    uv run python -m src.train --config configs/resnet18.toml
"""

import argparse
import csv
import json
import math
import random
import time
import tomllib
from pathlib import Path

import torch
import torch.nn as nn
from torch.utils.data import DataLoader

from src.dataset import ROOT, build_datasets, read_label_names, subset_paths
from src.metrics import macro_f1
from src.models import build_model


def set_seed(seed):
    random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)
    torch.backends.cudnn.deterministic = True
    torch.backends.cudnn.benchmark = False


def load_config(path):
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))


def make_optimizer(cfg, model):
    train_cfg = cfg["train"]  #从configs/resnet18.toml中读取train部分的配置
    if train_cfg["optimizer"] == "adamw":
        return torch.optim.AdamW(model.parameters(), lr=train_cfg["lr"], weight_decay=train_cfg["weight_decay"])
    return torch.optim.SGD(model.parameters(), lr=train_cfg["lr"], momentum=0.9, weight_decay=train_cfg["weight_decay"])


def make_scheduler(cfg, optimizer, steps_per_epoch):
    """线性 warmup + 余弦退火，按 step 更新。"""
    epochs = cfg["train"]["epochs"]
    warmup_steps = cfg["train"]["warmup_epochs"] * steps_per_epoch
    total_steps = max(epochs * steps_per_epoch, warmup_steps + 1)

    def lr_lambda(step):
        if step < warmup_steps:
            return (step + 1) / max(warmup_steps, 1)
        progress = (step - warmup_steps) / (total_steps - warmup_steps)
        return 0.5 * (1 + math.cos(math.pi * progress))

    return torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)


def train_one_epoch(model, loader, criterion, optimizer, scheduler, scaler, device, use_amp):
    model.train()
    running_loss, seen = 0.0, 0
    for images, labels in loader:
        images, labels = images.to(device, non_blocking=True), labels.to(device, non_blocking=True)
        optimizer.zero_grad(set_to_none=True)
        with torch.amp.autocast(device_type="cuda", enabled=use_amp):
            loss = criterion(model(images), labels)
        scaler.scale(loss).backward()
        scaler.step(optimizer)
        scaler.update()
        scheduler.step()
        running_loss += loss.item() * labels.size(0)
        seen += labels.size(0)
    return running_loss / seen


@torch.no_grad()
def evaluate(model, loader, criterion, device, num_classes, use_amp, return_probs=False):
    model.eval()
    confusion = torch.zeros(num_classes, num_classes, dtype=torch.long)
    running_loss, seen, top3_hits = 0.0, 0, 0
    probs_all, labels_all = [], []
    for images, labels in loader:
        images, labels = images.to(device, non_blocking=True), labels.to(device, non_blocking=True)
        with torch.amp.autocast(device_type="cuda", enabled=use_amp):
            logits = model(images)
            loss = criterion(logits, labels)
        running_loss += loss.item() * labels.size(0)
        preds = logits.argmax(1)
        confusion += torch.bincount(labels * num_classes + preds, minlength=num_classes**2).reshape(num_classes, num_classes).cpu()
        top3 = logits.topk(min(3, num_classes), dim=1).indices
        top3_hits += (top3 == labels.unsqueeze(1)).any(1).sum().item()
        seen += labels.size(0)
        if return_probs:
            probs_all.append(logits.float().softmax(1).cpu())
            labels_all.append(labels.cpu())

    metrics = {
        "loss": running_loss / seen,
        "acc": confusion.diag().sum().item() / seen,
        "macro_f1": macro_f1(confusion),
        "top3": top3_hits / seen,
        "confusion": confusion,
    }
    if return_probs:
        metrics["probs"] = torch.cat(probs_all)
        metrics["targets"] = torch.cat(labels_all)
    return metrics


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="configs/resnet18.toml")
    parser.add_argument("--output", default=None, help="覆盖配置里的输出目录")
    parser.add_argument("--seed", type=int, default=None, help="覆盖配置里的随机种子")
    args = parser.parse_args()

    cfg = load_config(args.config)
    if args.seed is not None:
        cfg["train"]["seed"] = args.seed

    run_dir = ROOT / (args.output or cfg["output"]["dir"])
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "config.toml").write_text(Path(args.config).read_text(encoding="utf-8"), encoding="utf-8")

    seed = cfg["train"]["seed"]
    set_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    use_amp = cfg["train"]["amp"] and device.type == "cuda"

    train_ds, dev_ds, val_ds = build_datasets(cfg)
    num_classes = len(read_label_names())
    monitor_ds = dev_ds if dev_ds is not None else val_ds
    monitor_name = "dev" if dev_ds is not None else "val"
    worker_kwargs = {
        "batch_size": cfg["train"]["batch_size"],
        "num_workers": cfg["data"]["num_workers"],
        "pin_memory": device.type == "cuda",
        "persistent_workers": cfg["data"]["num_workers"] > 0,
    }
    train_loader = DataLoader(train_ds, shuffle=True, drop_last=True, **worker_kwargs)
    monitor_loader = DataLoader(monitor_ds, shuffle=False, **worker_kwargs)
    val_loader = DataLoader(val_ds, shuffle=False, **worker_kwargs)

    model = build_model(num_classes, pretrained=cfg["model"]["pretrained"]).to(device)
    criterion = nn.CrossEntropyLoss(label_smoothing=cfg["train"]["label_smoothing"])
    optimizer = make_optimizer(cfg, model)
    scheduler = make_scheduler(cfg, optimizer, len(train_loader))
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    print(f"device={device} amp={use_amp} train={len(train_ds)} {monitor_name}={len(monitor_ds)} val={len(val_ds)} classes={num_classes} seed={seed}")
    print(f"run_dir={run_dir}")
    if dev_ds is not None:
        (run_dir / "dev_manifest.txt").write_text("\n".join(subset_paths(dev_ds)) + "\n", encoding="utf-8")
        print(f"dev 划分已落盘 {run_dir / 'dev_manifest.txt'}（dev_seed={cfg['data'].get('dev_seed', 0)}，固定不随训练种子变化）")

    patience = cfg["train"].get("early_stop_patience", 0)
    min_delta = cfg["train"].get("early_stop_min_delta", 0.0)
    best_f1, best_epoch, bad_epochs = None, 0, 0

    log_path = run_dir / "log.csv"
    with open(log_path, "w", newline="", encoding="utf-8") as log_file:
        writer = csv.writer(log_file)
        writer.writerow(["epoch", "train_loss", f"{monitor_name}_loss", f"{monitor_name}_acc",
                         f"{monitor_name}_macro_f1", f"{monitor_name}_top3", "lr", "seconds", "is_best"])

        for epoch in range(1, cfg["train"]["epochs"] + 1):
            started = time.time()
            train_loss = train_one_epoch(model, train_loader, criterion, optimizer, scheduler, scaler, device, use_amp)
            metrics = evaluate(model, monitor_loader, criterion, device, num_classes, use_amp)
            elapsed = time.time() - started
            lr = optimizer.param_groups[0]["lr"]

            improved = best_f1 is None or metrics["macro_f1"] > best_f1 + min_delta
            if improved:
                best_f1, best_epoch, bad_epochs = metrics["macro_f1"], epoch, 0
            else:
                bad_epochs += 1

            writer.writerow([epoch, train_loss, metrics["loss"], metrics["acc"], metrics["macro_f1"],
                             metrics["top3"], lr, elapsed, int(improved)])
            log_file.flush()
            print(
                f"epoch {epoch:3d}/{cfg['train']['epochs']} train_loss={train_loss:.4f} "
                f"{monitor_name}_loss={metrics['loss']:.4f} acc={metrics['acc']:.4f} macro_f1={metrics['macro_f1']:.4f} "
                f"top3={metrics['top3']:.4f} lr={lr:.5f} {elapsed:.1f}s"
            )

            checkpoint = {"model": model.state_dict(), "epoch": epoch, "config": cfg,
                          "metrics": {k: v for k, v in metrics.items() if k in ("loss", "acc", "macro_f1", "top3")}}
            torch.save(checkpoint, run_dir / "last.pth")
            if improved:
                torch.save(checkpoint, run_dir / "best.pth")
                print(f"  -> new best {monitor_name} macro_f1={best_f1:.4f}, saved {run_dir / 'best.pth'}")

            if patience > 0 and bad_epochs >= patience:
                print(f"early stop: {monitor_name} macro_f1 连续 {patience} 个 epoch 提升不足 {min_delta}（best={best_f1:.4f} @ epoch {best_epoch}）")
                break

    summary = {"monitor": monitor_name, "best_epoch": best_epoch, "best_macro_f1": best_f1,
               "seed": seed, "train_size": len(train_ds), "monitor_size": len(monitor_ds), "val_size": len(val_ds)}

    if dev_ds is not None:
        best_state = torch.load(run_dir / "best.pth", map_location=device, weights_only=False)
        model.load_state_dict(best_state["model"])
        final = evaluate(model, val_loader, criterion, device, num_classes, use_amp)
        summary["val"] = {k: final[k] for k in ("loss", "acc", "macro_f1", "top3")}
        print(f"\nbest epoch={best_epoch} {monitor_name}_macro_f1={best_f1:.4f}")
        print(f"val（仅此处评一次，不参与选模型）acc={final['acc']:.4f} macro_f1={final['macro_f1']:.4f} top3={final['top3']:.4f}")

    (run_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"done. saved {run_dir / 'summary.json'}")


if __name__ == "__main__":
    main()
