"""汇总 runs/ 下的产物，供指标看板渲染。

数据来源：
- `runs/resnet18/log.csv`           每 epoch 的 train loss / dev 指标（训练曲线）
- `runs/resnet18/summary.json`      best epoch 与 val 终评
- `runs/eval_val/metrics.json`      评估脚本写入的 val 整体指标（含 AUC/AP）
- `runs/eval_val/per_class.csv`     逐类 P/R/F1/AUC/AP
- `runs/eval_val/*.png`             混淆矩阵、ROC、PR

曲线图用服务端手写 SVG：不引 chart.js / CDN，断网也能显示。
"""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

from markupsafe import Markup

from src.dataset import ROOT

# 默认看 runs/resnet18 与 runs/eval_val。训练/评估若用 --output 换目录、或用 --split-name
# 输出到别的目录，用环境变量 REPORT_TRAIN_DIR / REPORT_EVAL_DIR 覆盖即可，无需改代码。
_DEFAULT_TRAIN_DIR = ROOT / "runs" / "resnet18"
_DEFAULT_EVAL_DIR = ROOT / "runs" / "eval_val"


def _resolve_dir(env_key, default):
    raw = os.environ.get(env_key, "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    return path if path.is_absolute() else ROOT / path


TRAIN_DIR = _resolve_dir("REPORT_TRAIN_DIR", _DEFAULT_TRAIN_DIR)
EVAL_DIR = _resolve_dir("REPORT_EVAL_DIR", _DEFAULT_EVAL_DIR)

ARTIFACT_TITLES = {
    "confusion_matrix.png": "混淆矩阵（val）",
    "roc_curve.png": "ROC 曲线（One-vs-Rest）",
    "pr_curve.png": "Precision-Recall 曲线",
}


def _read_csv(path):
    path = Path(path)
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _read_json(path):
    path = Path(path)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def training_log():
    """把 log.csv 转成 float 列，列名随监控集变化，这里只取需要的几列。"""
    rows = _read_csv(TRAIN_DIR / "log.csv")
    parsed = []
    for row in rows:
        item = {"epoch": int(row["epoch"])}
        for key, value in row.items():
            if key in ("epoch",):
                continue
            try:
                item[key] = float(value)
            except (TypeError, ValueError):
                item[key] = None
        parsed.append(item)
    return parsed


def _series(log, prefix):
    """log 的列名可能是 dev_* 也可能是 val_*，这里按前缀探测。"""
    if not log:
        return None
    for key in (f"{prefix}_loss", f"{prefix}_acc", f"{prefix}_macro_f1"):
        if key not in log[0]:
            return None
    return {
        "loss": [row[f"{prefix}_loss"] for row in log],
        "acc": [row[f"{prefix}_acc"] for row in log],
        "macro_f1": [row[f"{prefix}_macro_f1"] for row in log],
    }


def line_chart(series, width=560, height=210, fmt="{:.3f}"):
    """series: [(名称, 颜色, [数值...])]，返回内联 SVG。"""
    values = [value for _, _, numbers in series for value in numbers if value is not None]
    if len(values) < 2:
        return Markup("")

    pad_left, pad_right, pad_top, pad_bottom = 48, 14, 14, 26
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    low, high = min(values), max(values)
    if high - low < 1e-9:
        high = low + 1e-3
    longest = max(len(numbers) for _, _, numbers in series)

    def x_at(index):
        return pad_left + plot_w * (index / max(longest - 1, 1))

    def y_at(value):
        return pad_top + plot_h * (1 - (value - low) / (high - low))

    parts = [f'<svg viewBox="0 0 {width} {height}" class="chart" role="img">']
    for step in range(3):
        value = low + (high - low) * step / 2
        y = y_at(value)
        parts.append(f'<line class="grid" x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}"/>')
        parts.append(f'<text class="axis" x="{pad_left - 8}" y="{y + 4:.1f}" text-anchor="end">{fmt.format(value)}</text>')

    for _, color, numbers in series:
        points = " ".join(
            f"{x_at(index):.1f},{y_at(value):.1f}" for index, value in enumerate(numbers) if value is not None
        )
        if points:
            parts.append(f'<polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round"/>')

    parts.append(f'<text class="axis" x="{pad_left}" y="{height - 8}" text-anchor="start">epoch 1</text>')
    parts.append(f'<text class="axis" x="{width - pad_right}" y="{height - 8}" text-anchor="end">epoch {longest}</text>')
    parts.append("</svg>")
    return Markup("".join(parts))


def collect():
    log = training_log()
    monitor = _series(log, "dev") or _series(log, "val") or {"loss": [], "acc": [], "macro_f1": []}
    monitor_name = "dev" if _series(log, "dev") else "val"

    charts = []
    if len(log) >= 2:
        charts.append({
            "title": "损失曲线",
            "legend": [("train loss", "#b08968"), (f"{monitor_name} loss", "#2f6b4f")],
            "svg": line_chart([("train", "#b08968", [row.get("train_loss") for row in log]),
                               ("monitor", "#2f6b4f", monitor["loss"])]),
        })
        charts.append({
            "title": f"{monitor_name} 准确率与 macro-F1",
            "legend": [("acc", "#2f6b4f"), ("macro-F1", "#c0603a")],
            "svg": line_chart([("acc", "#2f6b4f", monitor["acc"]),
                               ("macro-f1", "#c0603a", monitor["macro_f1"])], fmt="{:.2f}"),
        })

    per_class = []
    for row in _read_csv(EVAL_DIR / "per_class.csv"):
        per_class.append({
            "class": row["class"],
            "support": int(float(row["support"])),
            "precision": float(row["precision"]),
            "recall": float(row["recall"]),
            "f1": float(row["f1"]),
            "auc": float(row.get("roc_auc") or 0),
            "ap": float(row.get("avg_precision") or 0),
        })

    overall = _read_json(EVAL_DIR / "metrics.json")
    if overall is None:
        summary = _read_json(TRAIN_DIR / "summary.json") or {}
        if summary.get("val"):
            overall = {"split": "val", **summary["val"], "epoch": summary.get("best_epoch")}

    artifacts = [
        {"name": name, "title": title, "exists": (EVAL_DIR / name).exists()}
        for name, title in ARTIFACT_TITLES.items()
    ]

    best_epoch = 0
    best_f1 = None
    for row in log:
        value = row.get(f"{monitor_name}_macro_f1")
        if value is not None and (best_f1 is None or value > best_f1):
            best_epoch, best_f1 = row["epoch"], value

    return {
        "charts": charts,
        "overall": overall,
        "per_class": per_class,
        "artifacts": artifacts,
        "best_epoch": best_epoch,
        "best_f1": best_f1,
        "epochs_run": len(log),
        "monitor": monitor_name,
        "has_eval": bool(overall and per_class),
    }
