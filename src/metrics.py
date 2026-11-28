"""指标计算：只用 torch，避免为混淆矩阵引入 sklearn。"""

import torch


def macro_f1(confusion):
    tp = confusion.diag().double()
    fp = confusion.sum(0).double() - tp
    fn = confusion.sum(1).double() - tp
    f1 = 2 * tp / (2 * tp + fp + fn).clamp(min=1)
    return f1.mean().item()


def _curves(scores, targets):
    """单个二分类问题的 ROC / PR 点集。scores、targets 均为 double 一维张量。"""
    order = torch.argsort(scores, descending=True, stable=True)
    hit = targets[order]
    tp = torch.cumsum(hit, 0)
    fp = torch.cumsum(1.0 - hit, 0)
    positives = hit.sum().clamp(min=1.0)

    tpr = tp / positives
    fpr = fp / (len(hit) - positives).clamp(min=1.0)
    tpr = torch.cat([torch.zeros(1, dtype=fpr.dtype), tpr])
    fpr = torch.cat([torch.zeros(1, dtype=fpr.dtype), fpr])

    precision = tp / (tp + fp).clamp(min=1.0)
    recall = tp / positives
    # AP：按 recall 增量对 precision 做左端点和
    ap = ((recall - torch.cat([torch.zeros(1, dtype=recall.dtype), recall[:-1]])) * precision).sum().item()

    return {
        "fpr": fpr, "tpr": tpr, "auc": torch.trapezoid(tpr, fpr).item(),
        "recall": recall, "precision": precision, "ap": ap,
    }


def _interp(x, y, grid):
    """在单调递增的 x 上取 y 的分段常值插值（PR 的 precision 不单调，只按 recall 取点）。"""
    index = torch.searchsorted(x.contiguous(), grid).clamp(max=len(x) - 1)
    return y[index]


def ovr_curves(probs, targets, grid=101):
    """One-vs-Rest 的逐类 ROC/PR 与 macro/micro 汇总，纯 torch 实现（不依赖 sklearn）。

    macro：逐类计算后按类别平均（每类等权，与 macro-F1 口径一致）
    micro：把所有类的得分展平后合并计算，受样本多的类主导
    macro 曲线在固定网格上对各类曲线插值平均，供直接绘图。
    """
    probs = probs.double()
    targets = targets.long()
    num_classes = probs.shape[1]
    onehot = torch.zeros(len(targets), num_classes, dtype=torch.double)
    onehot[torch.arange(len(targets)), targets] = 1.0

    axis = torch.linspace(0.0, 1.0, grid, dtype=torch.double)
    per_class = [_curves(probs[:, index], onehot[:, index]) for index in range(num_classes)]
    micro = _curves(probs.reshape(-1), onehot.reshape(-1))

    return {
        "per_class": per_class,
        "macro": {
            "fpr": axis, "tpr": torch.stack([_interp(c["fpr"], c["tpr"], axis) for c in per_class]).mean(0),
            "recall": axis, "precision": torch.stack([_interp(c["recall"], c["precision"], axis) for c in per_class]).mean(0),
        },
        "micro": micro,
        "macro_auc": sum(c["auc"] for c in per_class) / num_classes,
        "macro_ap": sum(c["ap"] for c in per_class) / num_classes,
        "micro_auc": micro["auc"],
        "micro_ap": micro["ap"],
    }


def per_class_report(confusion, names):
    """返回 [(类名, 样本数, precision, recall, f1)]，按标签顺序。"""
    tp = confusion.diag().double()
    fp = confusion.sum(0).double() - tp
    fn = confusion.sum(1).double() - tp
    support = confusion.sum(1)

    rows = []
    for i, name in enumerate(names):
        precision = tp[i].item() / max((tp[i] + fp[i]).item(), 1)
        recall = tp[i].item() / max((tp[i] + fn[i]).item(), 1)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall > 0 else 0.0
        rows.append((name, int(support[i]), precision, recall, f1))
    return rows
