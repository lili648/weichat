"""数据完整性校验：清单行数、磁盘图像数、类别数、标签一致性。

用法：
    uv run python scripts/check_data.py
"""

import argparse
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_labels(path):
    return [line.split() for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def check_split(split, manifest, label_ids, root):
    rows = [line.split() for line in (root / manifest).read_text(encoding="utf-8").splitlines() if line.strip()]
    paths = [p for p, _ in rows]
    labels = [int(y) for _, y in rows]

    missing = [p for p in paths if not (root / p).is_file()]
    on_disk = {p.relative_to(root).as_posix() for p in (root / split).rglob("*.jpg")}
    unlisted = sorted(on_disk - set(paths))
    bad_labels = [p for p, y in rows if int(y) != label_ids.get(p.split("/")[1], -1)]

    counts = Counter(p.split("/")[1] for p in paths)
    print(f"[{split}] manifest={len(rows)} disk={len(on_disk)} classes={len(counts)}")
    print(f"  缺失文件={len(missing)} 未登记文件={len(unlisted)} 标签错位={len(bad_labels)}")
    print(f"  单类样本量 min={min(counts.values())} max={max(counts.values())}")

    for title, items in (("missing", missing), ("unlisted", unlisted), ("bad_labels", bad_labels)):
        if items:
            print(f"  样例 {title}: {items[:5]}")

    return len(rows), len(on_disk), len(missing) + len(unlisted) + len(bad_labels)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--train-manifest", default="train.txt")
    parser.add_argument("--val-manifest", default="val.txt")
    args = parser.parse_args()

    root = Path(args.root)
    labels = load_labels(root / "label.txt")
    label_ids = {name: int(idx) for idx, name in labels}
    print(f"label.txt: {len(labels)} 类, id 范围 {min(label_ids.values())}..{max(label_ids.values())}")

    split_counts = []
    problems = 0
    for split, manifest in (("train", args.train_manifest), ("val", args.val_manifest)):
        manifest_count, disk_count, bad = check_split(split, manifest, label_ids, root)
        split_counts.append((split, manifest_count, disk_count))
        problems += bad

    on_disk_classes = {p.name for p in (root / "train").iterdir() if p.is_dir()}
    extra_classes = sorted(on_disk_classes - set(label_ids))
    if extra_classes:
        print(f"train/ 下存在 label.txt 之外的类别目录: {extra_classes}")
        problems += len(extra_classes)

    print("\n" + ("校验通过" if problems == 0 else f"发现 {problems} 处问题"))
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
