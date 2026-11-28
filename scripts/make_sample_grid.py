"""每类抽 1 张训练图拼成网格，用于肉眼核验"图与类名是否对得上"。

用法：
    uv run python scripts/make_sample_grid.py
    uv run python scripts/make_sample_grid.py --per-class 3 --out runs/sample_grid_3.png
"""

import argparse
import random
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent


def load_samples(split, per_class, seed):
    rng = random.Random(seed)
    samples = []
    for line in (ROOT / "label.txt").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        index, name = line.split()
        files = sorted((ROOT / split / name).glob("*.jpg"))
        for path in rng.sample(files, min(per_class, len(files))):
            samples.append((path, f"{index} {name}"))
    return samples


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", default="train")
    parser.add_argument("--per-class", type=int, default=1)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", default="runs/sample_grid.png")
    args = parser.parse_args()

    samples = load_samples(args.split, args.per_class, args.seed)
    columns = 4 if args.per_class == 1 else 5
    rows = (len(samples) + columns - 1) // columns

    figure, axes = plt.subplots(rows, columns, figsize=(columns * 2.6, rows * 2.9))
    for ax in axes.flat:
        ax.axis("off")
    for ax, (path, caption) in zip(axes.flat, samples):
        ax.imshow(Image.open(path).convert("RGB"))
        ax.set_title(caption, fontsize=8)
        ax.axis("off")

    figure.suptitle(f"{args.split}: {len(samples)} samples ({args.per_class} per class)", fontsize=11)
    figure.tight_layout()

    out_path = ROOT / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(out_path, dpi=180)
    plt.close(figure)
    print(f"saved {out_path} ({len(samples)} images, {rows}x{columns})")


if __name__ == "__main__":
    main()
