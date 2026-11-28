# 项目计划（20 类中药饮片图像分类）

本文件是组内执行计划与进度看板：每个里程碑都有明确产出与验收标准，完成一项勾一项。数据与格式说明见 [README.md](README.md)。

## 1. 目标

在 20 类中药饮片数据集（train 31,441 / val 1,211，多为 299×299）上完成图像分类，最终交付：

1. 可复现的训练与评估代码（固定随机种子，一条命令跑完）。
2. 基线到改进的完整实验记录（超参、种子、指标、混淆矩阵）。
3. 一份课程报告：方法、对比实验、误差分析（重点分析 5 组易混类对）、结论。

**非目标**：不做多标签、不做检测/分割、不追求 SOTA；先保证"跑通 + 可复现 + 有分析"，再谈精度。

## 2. 当前状态

- [x] 数据从 163 类收敛为 20 类，`label.txt` / `train.txt` / `val.txt` 重写并通过一致性校验（清单↔磁盘 0 处不一致）
- [x] `README.md` 完成（类别清单、获取数据、格式、协作约定）
- [x] 20 类数据与 README 已推送到 `origin/main`（commit `22e83b7`）
- [x] 环境配置修正：`requires-python` 由 `>=3.15` 改为 `>=3.12,<3.15`，加入 torch/torchvision/timm/matplotlib，指定 cu128 索引并生成 `uv.lock`
- [x] `uv sync` 完成，`torch 2.11.0+cu128` / `torchvision 0.26.0+cu128` / `timm 1.0.30` 已装，`cuda.is_available()` 为 True
- [x] 数据管线、训练、评估代码就绪（`src/` + `scripts/`），小样本冒烟跑通；尚未开始正式训练

**必须知道的前提**：PyTorch 没有 cp315 的预编译包（最新 2.14.1 只到 cp314），所以本项目锁 Python 3.12。谁把解释器换回 3.15，环境就会装不上。

## 3. 里程碑

### M0 · 环境可用（0.5 天）

- [ ] `uv sync --python 3.12` 成功；`uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available())"` 输出 `2.11.0+cu128 True`
- [ ] 每人本机都能跑通同一条命令（各自准备图像，见 README「获取数据」）
- [ ] `uv.lock` 入库，保证版本一致

**验收**：新同学 clone 后照 README 走，10 分钟内能跑到 `cuda.is_available() == True`。

### M1 · 数据管线 + 肉眼核验（1 天）

- [ ] `src/dataset.py`：读 `train.txt` / `val.txt`，返回 `(image_tensor, label)`；相对路径以仓库根解析
- [ ] `src/transforms.py`：train 用 `RandomResizedCrop(224, scale=(0.7, 1.0))` + `RandomHorizontalFlip` + `RandomRotation(10)` + 轻度 `ColorJitter` + ImageNet 归一化；val 用 `Resize(256)` + `CenterCrop(224)` + 同一归一化
- [ ] `scripts/make_sample_grid.py`：每类随机 1 张拼成 4×5 网格，标注类别名与标签 ID，输出到 `runs/sample_grid.png`
- [ ] **肉眼核验**：确认网格里"图与类名对得上"、没有错标、没有整类跑偏

**验收**：`sample_grid.png` 无错配；`DataLoader` 单批次形状为 `[B, 3, 224, 224]`，标签范围 `0..19`。

> 这一步不许跳。清单是脚本批量改的，先花 10 分钟看 20 张图，比训练 3 小时后发现标签错位划算。

### M2 · 基线跑通（1~2 天）

- [ ] `src/train.py`：ResNet18（ImageNet 预训练）+ CrossEntropy(label_smoothing=0.1)、优化器与学习率见 `configs/resnet18.toml`（当前 SGD lr 0.01, wd 1e-4）、cosine 退火 + 3 epoch warmup、bs 64、30 epoch
- [ ] **从 `train.txt` 按类别分层切出 dev 集**（`dev_ratio` = 0.08，`dev_seed` 固定）：dev 用来选最优 epoch 与早停，`val` 只在训练结束后评一次，避免用报告用的划分调参
- [ ] 早停：dev macro-F1 连续 `early_stop_patience` 个 epoch 提升不足 `early_stop_min_delta` 即停止
- [ ] 固定种子（`torch.manual_seed` / `numpy` / `random` + `cudnn.deterministic`），记录到日志与权重文件名
- [ ] 每个 epoch 打印 train loss / dev acc / dev macro-F1；保存 best 权重到 `runs/<exp>/best.pth`（local，不入库）
- [ ] `configs/resnet18.toml` 承载超参，`train.py` 只读配置，不在代码里写死
- [ ] 训练日志、指标曲线（loss/acc）、`summary.json`（best epoch + val 终评）、`dev_manifest.txt`（划分留痕）落盘

**验收**：一条命令 `uv run python -m src.train --config configs/resnet18.toml` 能从零跑到结束，产出一份完整日志、weight 与 `summary.json`；训练期间显存占用 < 8 GB。

### M3 · 对比实验与提升（3~5 天）

- [ ] 同类同配置换 backbone 对比：`resnet18` / `resnet50` / `convnext_tiny`（timm）
- [ ] 输入尺寸对比：224 vs 299（原图尺寸）
- [ ] 增强消融：无增强 / 基础增强 / +RandAugment
- [ ] 输入迁移对比：ImageNet 预训练 vs 从零训练（说明预训练的必要性）
- [ ] 每组至少 3 个种子取均值±标准差，结果汇总成一张表（csv + markdown）

**验收**：有 ≥4 组可比实验，每组 3 个种子，表格里能看出"哪个改动真的有用"。避免只留最好看的单次结果。

### M4 · 误差分析与报告（2~3 天）

- [ ] `src/evaluate.py`：best 权重在 val 上输出 accuracy、macro-F1、per-class precision/recall/F1
- [ ] 混淆矩阵（`runs/confusion_matrix.png`），并**单独统计 5 组易混类对**的混淆情况：金银花/野菊花/辛夷、黄柏/肉桂、枸杞子/山楂、酸枣仁/薏苡仁、姜黄/赤石脂
- [ ] 错例可视化：每类挑 3~5 张判错样本，人工看是否为标注错误/形态极端/背景干扰
- [ ] ROC / PR 曲线（One-vs-Rest）：逐类 AUC/AP 写入 `per_class.csv`，图只保留 macro 与 micro 汇总线（20 类全画会糊）
- [ ] t-SNE 或 embedding 可视化（可选，报告加分）
- [ ] Flask 演示界面：识别页（上传 → top-3 置信度）+ 指标看板（训练曲线、逐类指标、混淆矩阵与 ROC/PR）
- [ ] 报告：数据与方法、对比实验表、误差分析、结论与改进方向

**验收**：报告里每条结论都有对应实验或图支撑；不出现"提高显著"这类无数字表述。

## 4. 技术选型与理由

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| Python | 3.12 | torch 无 cp315 wheel；3.12 生态最稳，已装 cp314/313 也有 wheel 但三方库覆盖不如 3.12 |
| 包管理 | uv + `uv.lock` | 安装快、锁文件保证全组版本一致 |
| torch | 2.11.0+cu128 | 本机 RTX 4060 8 GB，cu128 是 Windows 有预编译包的最新 CUDA 线 |
| 数据读法 | 清单文件（`train.txt`）而非 `ImageFolder` | 划分显式可复现，不依赖目录扫描顺序；多人对齐口径容易 |
| 输入尺寸 | 224（默认），299 做对比 | 299 是原图，224 与预训练权重尺度一致、更快 |
| 模型 | ResNet18 起步 | 20 类、3 万图，小模型足够；先建立可信基线再上更强 backbone |
| 指标 | accuracy + macro-F1 | 20 类基本均衡，accuracy 可信；macro-F1 兜底每类表现 |
| 不采用 | 混合精度以外的大改动（如蒸馏、半监督） | 数据集规模不大，收益不确定，先做扎实的对比实验 |

## 5. 目录与命令约定

```text
cls_chinese_medicine/
├── src/
│   ├── dataset.py        # 数据读取
│   ├── transforms.py     # 预处理与增强
│   ├── models.py         # backbone 构建
│   ├── train.py          # 训练入口
│   └── evaluate.py       # 评估与指标
├── configs/
│   └── resnet18.toml     # 超参配置（train / evaluate 共用）
├── scripts/
│   ├── check_data.py     # 数据完整性校验
│   └── make_sample_grid.py
├── app/                  # Flask 识别页 + 指标看板（report.py 汇总 runs/ 产物）
├── weights/              # 随仓库分发的权重（clone 即可运行）
├── runs/                 # 日志、权重、图（.gitignore，不入库）
├── train/ val/           # 图像（.gitignore，不入库）
├── train.txt val.txt label.txt
└── README.md / PLAN.md / pyproject.toml / uv.lock
```

常用命令：

```bash
uv run python scripts/check_data.py
uv run python scripts/make_sample_grid.py
uv run python -m src.train --config configs/resnet18.toml
uv run python -m src.evaluate --weights runs/resnet18/best.pth
```

## 6. 分工（待认领）

| 模块 | 内容 | 负责人 |
| --- | --- | --- |
| 数据 | 数据获取与校验、`dataset.py`、`transforms.py`、样本网格核验 | 待定 |
| 训练 | `train.py`、配置管理、种子与日志、baseline 跑通 | 待定 |
| 实验 | backbone/尺寸/增强对比，结果汇总表 | 待定 |
| 评估与报告 | `evaluate.py`、混淆矩阵、错例分析、报告撰写 | 待定 |

约定：每人只动自己模块的文件，改公共文件（`label.txt`、`train.txt`、`val.txt`、`pyproject.toml`）前先在群里说一声。

## 7. 风险与对策

| 风险 | 影响 | 对策 |
| --- | --- | --- |
| torch 2.4 GB 包下载慢/中断 | 阻塞所有人的 M0 | 用下载器+断点续传装 whl（README 外的方法：`curl -C -` 或 IDM），装好后 `uv pip install <whl>`；完成前先用 CPU 版验证代码 |
| 有人用 Python 3.15 | `uv sync` 直接失败 | `requires-python` 已锁 `>=3.12,<3.15`；报错时先看 `uv run python -V` |
| 图像不在仓库 | 新同学跑不起来 | 各自按 README 从 AI Studio 下载；用 `scripts/check_data.py` 校验数量与清单 |
| val 仅 1,211 张，单类 35~75 | 指标波动大，容易误判"提升" | 固定种子；每个配置跑 3 个种子报均值±标准差；不拿单次结果下结论 |
| 预训练权重下载失败（HuggingFace/timm） | 训练卡住或退回随机初始化 | 提前下好权重缓存到本地；或用 torchvision 自带 resnet 权重（走 pytorch CDN） |
| 8 GB 显存不够大 batch | OOM | bs 从 64 起，OOM 就降到 32；必要时开 AMP（`torch.amp`） |
| 效果不及预期 | 报告难写 | 误差分析本身是产出：混淆矩阵 + 错例 + 易混类对分析同样能支撑结论 |

## 8. 进度安排（按周，弹性）

| 周 | 目标 | 里程碑 |
| --- | --- | --- |
| W1 | 环境统一 + 数据管线 + 肉眼核验 | M0, M1 |
| W2 | 基线跑通 + 第一份实验记录 | M2 |
| W3 | 对比实验与消融 | M3 |
| W4 | 误差分析 + 报告 + 代码整理 | M4 |

每周固定一次同步：各自报"完成了什么 / 卡在哪 / 下周做什么"，并把当周结果写进本文件下面对应里程碑的勾选。

## 9. 完成定义（DoD）

- 代码：`uv sync` 后一条命令可复现主实验，随机种子固定，结果与报告一致
- 数据：`scripts/check_data.py` 通过；`label.txt` 编号未变
- 实验：每个结论对应"配置 + 种子 + 指标"，原始日志可查
- 仓库：`runs/`、权重、图像不入库；提交信息能看出改了哪个模块、为什么改
