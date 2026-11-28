"""数据集读取：manifest 文件（`<相对路径> <标签ID>`）→ (image, label)。

划分口径：
- train.txt 全量，按类别分层切出 `dev_ratio` 比例的 dev 集（dev_seed 固定，所有实验共用同一份 dev）
- dev 用来选最优 epoch 与早停；val 只在训练结束后评一次，避免"用报告用的划分调参"
"""

import random
from collections import defaultdict
from pathlib import Path

from PIL import Image
from torch.utils.data import Dataset, Subset

ROOT = Path(__file__).resolve().parent.parent #把路径指向根目录cls_chinese_medicine


def read_label_names(path=ROOT / "label.txt"):
    return [line.split()[1] for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def read_manifest(path):
    rows = [line.split() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return [p for p, _ in rows], [int(y) for _, y in rows]


class ManifestDataset(Dataset):
    def __init__(self, manifest, transform, root=ROOT):
        self.root = Path(root)
        self.paths, self.labels = read_manifest(manifest)
        self.transform = transform

    def __len__(self):
        return len(self.paths)

    def __getitem__(self, index):
        image = Image.open(self.root / self.paths[index]).convert("RGB") # 读取图片，并转换为RGB格式，ResNet只接收三通道
        return self.transform(image), self.labels[index]


def stratified_split(labels, dev_ratio, seed):
    """按类别分层切分索引，保证 dev 覆盖全部类别且比例与训练集一致。

    dev_ratio <= 0 时不切分，返回 (全部索引, [])。
    """
    if dev_ratio <= 0:
        return list(range(len(labels))), []

    rng = random.Random(seed) #新建一个随机数发生器
    # 按类别分层，同类样本的下标攒到一起。结果形如 {0: [12, 55, 91, ...], 1: [...]}。
    by_class = defaultdict(list)
    for index, label in enumerate(labels):
        by_class[label].append(index)

    train_indices, dev_indices = [], []
    for label in sorted(by_class):
        indices = by_class[label][:]
        rng.shuffle(indices)
        n_dev = min(max(1, round(len(indices) * dev_ratio)), len(indices) - 1) # 至少留一个样本给 dev，最多不超过样本总数 - 1
        dev_indices.extend(indices[:n_dev])
        train_indices.extend(indices[n_dev:])

    return sorted(train_indices), sorted(dev_indices)


def build_datasets(cfg, root=ROOT):
    """返回 (train, dev, val)；dev_ratio=0 时 dev 为 None。

    train 与 dev 各持有一个独立的 ManifestDataset 实例，transform 互不影响
    （Subset 共享同一 Dataset 对象时改 transform 会互相覆盖，这里刻意避开）。
    """
    #延迟导入，避免循环依赖
    from src.transforms import build_transforms

    data = cfg["data"]
    img_size = data["img_size"]
    train_manifest = data["train_manifest"]
    dev_ratio = data.get("dev_ratio", 0.0)
    dev_seed = data.get("dev_seed", 0)

    train_source = ManifestDataset(train_manifest, build_transforms(img_size, train=True), root)
    train_indices, dev_indices = stratified_split(train_source.labels, dev_ratio, dev_seed)

    train = Subset(train_source, train_indices)
    dev = None
    if dev_indices:
        # transform会互相覆盖，所以dev_source与train_source使用不同的transform
        dev_source = ManifestDataset(train_manifest, build_transforms(img_size, train=False), root)
        dev = Subset(dev_source, dev_indices)

    val = ManifestDataset(data["val_manifest"], build_transforms(img_size, train=False), root)
    return train, dev, val


def subset_paths(subset):
    """取出 Subset 对应的清单路径，便于把划分落盘留痕。"""
    return [subset.dataset.paths[i] for i in subset.indices]
