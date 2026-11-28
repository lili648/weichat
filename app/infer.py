"""推理封装：进程内单例加载 best.pth，供 Flask 路由调用。

要点：
- `pretrained=False`。权重马上会被 state_dict 覆盖，设 True 会先联网下 ImageNet 权重，
  答辩现场没网就卡住。
- 模型只在第一次请求时加载（懒加载），这样没有权重时页面仍能打开并给出提示。
- 自带的锁保证同一时刻只有一个前向，Flask 多线程下不会并发进 CUDA。
"""

from __future__ import annotations

import io
import threading
import time
from pathlib import Path

import torch
from PIL import Image

from src.dataset import ROOT, read_label_names
from src.models import build_model
from src.transforms import build_transforms

DEFAULT_WEIGHTS = ROOT / "runs" / "resnet18" / "best.pth"
PACKAGED_WEIGHTS = ROOT / "weights" / "resnet18_best.pth"
LABEL_ZH = ROOT / "label_zh.txt"


def resolve_weights(weights=None):
    """权重解析顺序：显式传入 → 本地训练产物 → 仓库内随代码分发的权重。

    `runs/` 不进 git，所以新克隆的机器上没有训练产物，退回 `weights/` 下那份，
    这样 clone 下来不训练也能直接打开界面。
    """
    if weights:
        return Path(weights)
    return DEFAULT_WEIGHTS if DEFAULT_WEIGHTS.exists() else PACKAGED_WEIGHTS


class ModelNotReady(RuntimeError):
    """权重缺失或加载失败。"""


def _read_label_file(path) -> dict:
    """解析 label_zh.txt，返回 {类别ID: 中文名}。"""
    path = Path(path)
    if not path.exists():
        return {}
    mapping = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.split(maxsplit=1)
        if len(parts) == 2 and parts[0].isdigit():
            mapping[int(parts[0])] = parts[1].strip()
    return mapping


def read_names_zh(path=LABEL_ZH):
    """返回 {类别ID: 中文名}。

    库可用时以 herb_category 表的 ZhName 为准（与图鉴同一份事实来源），
    库内缺项用 label_zh.txt 补齐；库不可用时完全回退文件；都取不到返回
    空字典，界面退回显示拼音。
    """
    file_map = _read_label_file(path)
    try:
        from app import db_herbs

        rows = db_herbs.catalog()
    except Exception:
        rows = None
    if rows:
        mapping = {row["index"]: row["zh"] for row in rows if row.get("zh")}
        for index, name in file_map.items():
            mapping.setdefault(index, name)
        if mapping:
            return mapping
    return file_map


class Predictor:
    def __init__(self, weights=None, device=None):
        self.weights = resolve_weights(weights)
        self.device = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        self.names_en: list[str] = []
        self.names_zh: dict[int, str] = {}
        self.epoch = None
        self.img_size = None
        self._model = None
        self._transform = None
        self._lock = threading.Lock()
        self._load_error: str | None = None

    @property
    def ready(self):
        return self._model is not None

    def load(self):
        if self._model is not None:
            return self
        if not self.weights.exists():
            raise ModelNotReady(f"未找到权重文件 {self.weights}，请先训练模型")

        checkpoint = torch.load(self.weights, map_location="cpu", weights_only=False)
        cfg = checkpoint["config"]
        self.img_size = cfg["data"]["img_size"]
        self.names_en = read_label_names()
        self.names_zh = read_names_zh()
        self.epoch = checkpoint.get("epoch")

        model = build_model(len(self.names_en), pretrained=False) #不加载ImageNet预训练权重
        model.load_state_dict(checkpoint["model"])
        self._model = model.to(self.device).eval()
        self._transform = build_transforms(self.img_size, train=False)
        return self

    def ensure_loaded(self):
        if self._model is not None:
            return self
        try:
            return self.load()
        except ModelNotReady:
            raise
        except Exception as exc:  # 权重损坏/结构不匹配等，不要让 Flask 只吐 500 堆栈
            self._load_error = str(exc)
            raise ModelNotReady(f"权重加载失败：{exc}") from exc

    def display_name(self, index):
        return self.names_zh.get(index) or self.names_en[index]

    def predict(self, image_bytes, topk=3):
        self.ensure_loaded()
        started = time.perf_counter()
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
        tensor = self._transform(image).unsqueeze(0).to(self.device)

        with self._lock, torch.inference_mode():
            probs = self._model(tensor).softmax(1)[0].float().cpu()

        order = probs.argsort(descending=True)
        ranked = [
            {"rank": rank, "id": int(index), "zh": self.display_name(int(index)),
             "en": self.names_en[int(index)], "prob": float(probs[index])}
            for rank, index in enumerate(order.tolist(), start=1)
        ]
        return {
            "topk": ranked[:topk],
            "all": ranked,
            "elapsed_ms": round((time.perf_counter() - started) * 1000, 1),
        }

    def status(self):
        return {
            "ready": self.ready,
            "weights": self.weights.relative_to(ROOT).as_posix() if self.weights.is_relative_to(ROOT) else str(self.weights),
            "epoch": self.epoch,
            "device": str(self.device),
            "img_size": self.img_size,
            "error": self._load_error,
        }
