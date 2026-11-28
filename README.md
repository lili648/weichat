# 中药饮片图像分类（cls-chinese-medicine）

20 类中药饮片图像的分类项目。类别从公开数据集「智慧岐黄：163 种中药材深度图像辨识库」中筛选而来，本仓库只包含**筛选后的数据清单、工程代码与一份 ResNet-18 权重**，图像数据不入库（原因见[获取数据](#获取数据)）。里程碑、分工与风险见 [PLAN.md](PLAN.md)。

一次完整流程：`uv sync` → 准备图像（[获取数据](#获取数据)）→ `check_data.py` 校验 → `src.train` 训练 → `src.evaluate` 出指标与图表 → `run_app.py` 打开演示界面。只想看识别效果的话，`uv sync` 之后直接 `uv run python run_app.py` 即可——仓库自带权重，不需要图像。

## 类别清单

筛选原则：**视觉区分度高 + 药用部位分散 + 剔除同源易混类**。标签 ID 即 `label.txt` 中的编号，训练时按此顺序输出。

| ID | 目录名 | 中文名 | 药用部位 |
| --- | --- | --- | --- |
| 0 | `jinyinhua` | 金银花 | 花 |
| 1 | `honghua` | 红花 | 花 |
| 2 | `xinyi` | 辛夷 | 花蕾 |
| 3 | `yejuhua` | 野菊花 | 花序 |
| 4 | `gouqizi` | 枸杞子 | 果实 |
| 5 | `shanzha` | 山楂 | 果实 |
| 6 | `lianzixin` | 莲子心 | 种子 |
| 7 | `lulutong` | 路路通 | 果实 |
| 8 | `yiyiren` | 薏苡仁 | 种子 |
| 9 | `suanzaoren` | 酸枣仁 | 种子 |
| 10 | `chenpi` | 陈皮 | 果皮 |
| 11 | `huangbo` | 黄柏 | 树皮 |
| 12 | `rougui` | 肉桂 | 树皮 |
| 13 | `jianghuang` | 姜黄 | 根茎 |
| 14 | `zicao` | 紫草 | 根 |
| 15 | `dangshen` | 党参 | 根 |
| 16 | `lingzhi` | 灵芝 | 菌类 |
| 17 | `chongcao` | 冬虫夏草 | 菌类 |
| 18 | `chishizhi` | 赤石脂 | 矿物 |
| 19 | `quanxie` | 全蝎 | 动物 |

原始数据集中的另外 143 类（如白芍/白术/山药等白色片状根茎、茯苓/石膏/龙骨等白色矿菌块，以及天麻块/天麻片这类同源切制形态）已从本项目数据中移出，避免类别间几乎不可分而拉低整体指标。

## 数据集概况

| 项目 | train | val |
| --- | --- | --- |
| 图像数量 | 31,441 | 1,211 |
| 类别数 | 20 | 20 |
| 图像格式 | jpg | jpg |
| 体积 | 约 648 MB | 约 26 MB |
| 单类样本数 | 最少 1,546 / 平均 1,572 / 最多 1,653 | 最少 35 / 平均 61 / 最多 75 |

划分比例约为 **train : val = 96.3 : 3.7**。单类训练样本相差不到 7%，无需重采样；val 中最少的类是 `yiyiren`（35 张），计算 per-class 指标时注意其置信区间较宽。

## 目录结构

```text
cls_chinese_medicine/
├── src/                      # 训练与评估代码
│   ├── dataset.py            # 读清单 + 按类别分层切 dev
│   ├── transforms.py         # 预处理与增强（统一 Resize，不假设原图尺寸）
│   ├── models.py             # ResNet-18 + ImageNet 预训练
│   ├── metrics.py            # macro-F1、OVR ROC/PR、逐类指标（纯 torch，不依赖 sklearn）
│   ├── train.py              # 训练入口：warmup + cosine、AMP、早停
│   └── evaluate.py           # 评估入口：指标、混淆矩阵、ROC/PR
├── configs/
│   └── resnet18.toml         # 超参唯一来源，train.py 只读配置
├── scripts/
│   ├── check_data.py         # 清单 ↔ 磁盘一致性校验
│   └── make_sample_grid.py   # 每类抽图拼网格，肉眼核标签
├── app/                      # Flask 演示界面
│   ├── __init__.py           # 应用工厂 + 8 MB 上传上限
│   ├── infer.py              # 权重解析、懒加载、单例推理（带锁）
│   ├── routes.py             # /  /api/predict  /metrics  /artifact/<png>
│   ├── report.py             # 汇总 runs/ 产物，服务端手写 SVG 曲线
│   ├── templates/            # base / index / metrics
│   └── static/               # style.css、app.js
├── run_app.py                # 界面入口
├── weights/
│   └── resnet18_best.pth     # 随仓库分发的权重（42.7 MB，epoch 5）
├── train/                    # 训练集图像（不入库）
│   ├── jinyinhua/
│   │   ├── jinyinhua_0001.jpg
│   │   └── ...
│   └── ...                   # 共 20 个类别目录
├── val/                      # 验证集图像（不入库）
│   └── ...                   # 同样 20 个类别目录
├── runs/                     # 训练/评估产物（不入库，见下）
├── train.txt                 # 训练集清单，31,441 行
├── val.txt                   # 验证集清单，1,211 行
├── label.txt                 # 类别映射：<标签 ID> <拼音>，20 行
├── label_zh.txt              # 类别映射：<标签 ID> <中文名>，仅界面展示用
├── pyproject.toml / uv.lock  # 依赖与锁文件
└── README.md / PLAN.md
```

`runs/` 下两类产物（都不入库）：

| 目录 | 内容 |
| --- | --- |
| `runs/resnet18/` | `config.toml`（本次配置快照）、`log.csv`（每 epoch 指标）、`best.pth` / `last.pth`、`summary.json`（best epoch + val 终评）、`dev_manifest.txt`（dev 划分留痕，2,515 行） |
| `runs/eval_val/` | `metrics.json`（含 AUC/AP）、`per_class.csv`、`confusion_matrix.csv` / `confusion_matrix.png`、`roc_curve.png`、`pr_curve.png` |

## 获取数据

图像总计约 674 MB / 3.3 万个文件。虽然体积已不算大，但仍不适合放进 git（二进制无法增量对比、会把仓库撑到数据体积的两倍以上），因此 `.gitignore` 排除 `train/` 与 `val/`。与数据相关的权威内容只有 `train.txt`、`val.txt`、`label.txt` 三份清单（`label_zh.txt` 仅界面显示用）——**只要清单一致，图像无论如何获取都不影响实验可复现性**。

图像原始来源为飞桨 AI Studio 的公开数据集「智慧岐黄：163 种中药材深度图像辨识库」（数据集 ID `246739`）：<https://aistudio.baidu.com/dataset/detail/246739/file>。下载需要 AI Studio 账号，获取步骤：

1. 登录 AI Studio，打开上述链接进入「数据集文件」页，全选下载（或使用页面提供的 BOS 下载方式）。
2. 按类别目录整理为 `train/` 与 `val/` 两个目录，放在本仓库根目录——当前的 `train.txt` / `val.txt` 就是这个结构下 20 类子集的记录。
3. **只保留本 README 类别清单里的 20 个目录**，其余 143 类删除或移到仓库外（不要放进本仓库，否则会被 `.gitignore` 之外的规则漏掉）。
4. 校验图像数量与清单行数是否一致（无需额外依赖）：

```bash
python -c "
import pathlib
for split, expect, manifest in (('train', 31441, 'train.txt'), ('val', 1211, 'val.txt')):
    n = sum(1 for _ in pathlib.Path(split).rglob('*.jpg'))
    lines = sum(1 for _ in open(manifest, encoding='utf-8'))
    classes = len(set(p.name for p in pathlib.Path(split).iterdir() if p.is_dir()))
    ok = 'OK' if n == expect == lines and classes == 20 else 'MISMATCH'
    print(f'{split}: {n} images, {lines} manifest lines, {classes} classes', ok)
"
```

5. 若数量不符，说明下载不完整或解压时多嵌套了一层目录，重新获取即可，不要改动清单文件。

## 清单文件格式

`train.txt` / `val.txt` 每行一条样本，用单个空格分隔：

```text
train/jinyinhua/jinyinhua_0001.jpg 0
```

即 `<相对路径> <标签ID>`，相对路径以仓库根目录为基准；标签 ID 与 `label.txt` 对应。

`label.txt` 每行一个类别（拼音，训练与评估的类别顺序以此为准）：

```text
0 jinyinhua
1 honghua
```

`label_zh.txt` 格式相同，但第二列是中文名，**只给界面显示用**，不参与训练与评估；两者按 ID 对应，缺行时界面退回显示拼音：

```text
0 金银花
1 红花
```

加载示例：

```python
from pathlib import Path

root = Path(__file__).parent
class_names = [line.split()[1] for line in open(root / "label.txt", encoding="utf-8")]
items = [line.split() for line in open(root / "train.txt", encoding="utf-8")]
paths = [root / p for p, _ in items]
labels = [int(y) for _, y in items]
```

## 数据特点与难点

- **图像尺寸基本统一**：抽样统计，绝大多数为 299×299，另有少量例外（150×150、750×690 等）。训练时的预处理需要显式 `Resize` + `CenterCrop`，不要假设所有输入同尺寸。
- **类别均衡**：单类训练样本 1,546~1,653，最大最小相差 7%，可以直接用 accuracy 作为主指标，无需类别加权。
- **验证集偏小**：val 仅占 3.7%，整体 1,211 张，单类 35~75 张。指标波动会比较大（单类 ±5% 都很正常），比较不同模型时建议固定随机种子、多次运行取均值，或做交叉验证。
- **剩余的主要混淆风险**（筛选后仍存在，分析时重点关注）：
  - 同为干燥花：金银花（黄白细长花蕾）、野菊花（黄色头状花序）、辛夷（密被绒毛的花蕾）
  - 同为树皮：黄柏（鲜黄色，断面纤维性）、肉桂（红棕色，卷筒状，内表面油润）
  - 同为红色果实：枸杞子（椭圆、干瘪、带果柄痕）、山楂（横切片、果肉厚）
  - 同为种子：酸枣仁（扁圆、红棕色、有光泽）、薏苡仁（白色、椭圆、一侧有深沟）
  - 同为块状药材：姜黄（橙黄、断面角质）、赤石脂（粉红、土状、手捻有滑腻感）

  建议结果分析中单独统计这些类对的混淆矩阵，并用 t-SNE / 混淆矩阵图说明模型学到的是形态与纹理而不是背景。

## 环境准备

项目要求 **Python >= 3.12,<3.15**（PyTorch 没有 cp315 的预编译包），使用 [uv](https://docs.astral.sh/uv/) 管理环境：

```bash
uv sync                          # 创建 .venv 并安装依赖
.venv\Scripts\Activate.ps1       # Windows PowerShell
source .venv/Scripts/activate    # Windows Git Bash
source .venv/bin/activate        # Linux / macOS
```

不激活也能用：`uv run <命令>` 会自动使用 `.venv`。

依赖已锁定在 `pyproject.toml` + `uv.lock`：torch 2.11.0+cu128、torchvision 0.26.0+cu128、timm 1.0.30、matplotlib 3.11.2、flask 3.1.3。torch 从 `pytorch-cu128` 索引拉取（`pyproject.toml` 里 `[tool.uv.sources]` 指定），首次 `uv sync` 要下载约 2.4 GB，慢的话用下载器下 whl 再 `uv pip install`。请勿各自在本地随意升级版本。

## 训练与评估

```bash
uv run python scripts/check_data.py                    # 数据校验：清单 ↔ 磁盘、标签是否错位（有问题时返回码非 0）
uv run python scripts/make_sample_grid.py              # 每类抽 1 张拼图 → runs/sample_grid.png，肉眼核验标签
uv run python -m src.train --config configs/resnet18.toml   # 训练
uv run python -m src.evaluate --weights runs/resnet18/best.pth  # 评估：指标 + 混淆矩阵 + ROC/PR
```

常用参数：

| 入口 | 参数 | 说明 |
| --- | --- | --- |
| `src.train` | `--output runs/xxx` | 覆盖配置里的输出目录 |
| | `--seed 123` | 覆盖配置里的种子（对比实验重复跑用） |
| `src.evaluate` | `--split-name dev` + `--manifest runs/resnet18/dev_manifest.txt` | 在 dev 上评估，输出目录随之变成 `runs/eval_dev/` |
| | `--img-size 224` / `--batch-size 64` | 覆盖输入尺寸与批大小（与训练配置 `img_size=224` 保持一致，改尺寸需重训） |
| | `--config configs/resnet18.toml` | 默认用权重里保存的配置快照，一般不用传 |

**划分口径**：`train.txt` 按类别分层切出 8% 作为 **dev**（`data.dev_ratio` / `data.dev_seed`，固定不随训练种子变化），实际得到 train 28,926 / dev 2,515；dev 用于选最优 epoch 与早停；`val.txt` 只在训练结束后评一次。这样报出的 val 指标没有参与调参。实际使用的 dev 清单会写进 `runs/<exp>/dev_manifest.txt`，`runs/<exp>/summary.json` 记录 best epoch 与 val 终评。

训练每个 epoch 都会刷新 `log.csv` 与 `last.pth`，dev macro-F1 创新高时才更新 `best.pth`；早停条件为连续 `early_stop_patience`（默认 8）个 epoch 提升不足 `early_stop_min_delta`（默认 0.001）。评估脚本把整体指标写进 `metrics.json`、逐类写进 `per_class.csv`，并在终端打印最低 F1 的 5 类，便于定位难例。

## baseline 结果（ResNet-18，seed 42）

`configs/resnet18.toml` 原样跑，第 13 轮触发早停，best 落在第 5 轮，13 轮共 689 秒（约 11.5 分钟，RTX 4060）。

| 指标 | dev（2,515 张，选模型用） | val（1,211 张，只评一次） |
| --- | --- | --- |
| accuracy | 99.92%（2,513/2,515） | **99.92%**（1,210/1,211） |
| macro-F1 | 0.9992 | **0.9993** |
| top-3 accuracy | 100% | 100% |
| macro AUC / AP | — | 1.0000 / 0.99998 |

val 只有 1 张判错。原始记录见 `runs/resnet18/log.csv`、`summary.json` 与 `runs/eval_val/metrics.json`（本地文件，不入库）。

**99.92% 是相邻帧泄漏造成的虚高，不代表泛化能力**：`train.txt` / `val.txt` 由同一批饮片连拍后按序号随机切分，val 样本能找到同类、序号距离为 1 的 train 样本的占比达 99.8%（中位数 1），等于把几乎相同的两帧分别放进训练与验证。已用 `scripts/check_leakage.py` 做 dHash 近重复量化，并给出按来源分组的 `split/`（train 26,232 / val 2,268 / test 2,226，相邻样本占比 0）。

同一份 `weights/resnet18_best.pth` 在 800 张网络来源的全新图片上实测：accuracy **78.50%**、macro-F1 **0.7685**、top-3 88.50%、macro AUC 0.9777、macro AP 0.8955（详见 `runs/eval_val_web/` 与 `output/网络数据集构建报告.md`），比原报告低 21.4 个百分点。对外汇报与答辩请使用这组数字，并说明这是无泄漏口径下的真实泛化表现。

另外 `val loss ≈ 0.62` 不是模型差：`label_smoothing=0.1` 在 20 类下的理论下限就是 0.60 左右，看 acc/F1 即可。

## 演示界面（Flask）

```bash
uv run python run_app.py                                       # http://127.0.0.1:5000
uv run python run_app.py --host 0.0.0.0 --port 8000            # 换地址/端口，方便同组其他机器访问
uv run python run_app.py --weights weights/resnet18_best.pth   # 指定权重（默认按 runs/ → weights/ 回退）
```

两个页面：

- **识别页**：拖拽/选择一张饮片照片 → 返回 top-3 类别与置信度，可展开看全部 20 类概率。中文名来自 `label_zh.txt`（`label.txt` 只有拼音，按 ID 对应）。上传上限 8 MB，支持 jpg / jpeg / png / webp / bmp。
- **指标看板**：读 `runs/resnet18/log.csv` 画训练曲线，读 `runs/eval_val/` 展示 val 指标、逐类 P/R/F1/AUC/AP、混淆矩阵与 ROC/PR 图。**先跑一次 `src.evaluate` 才有内容**。

看板默认读 `runs/resnet18`（训练产物）与 `runs/eval_val`（评估产物）。训练用 `--output` 换了目录、或评估用 `--split-name dev` 输出到 `runs/eval_dev` 时，用环境变量把看板指过去即可，不必改代码：

```bash
REPORT_TRAIN_DIR=runs/resnet18_webdata REPORT_EVAL_DIR=runs/eval_val_web uv run python run_app.py
```

Windows PowerShell：

```powershell
$env:REPORT_TRAIN_DIR="runs/resnet18_webdata"; $env:REPORT_EVAL_DIR="runs/eval_val_web"; uv run python run_app.py
```

模型在启动时加载一次（`use_reloader=False`，避免重复占显存）；权重缺失或损坏时只打印警告，页面仍可打开，识别接口返回可读的错误提示而不是 500 堆栈。

各文件职责见[目录结构](#目录结构)。`infer.py` 用懒加载单例 + 线程锁，`Predictor.predict(bytes)` 一次算出 20 类概率，返回 top-3 与全部排序；训练曲线由 `report.py` 在服务端手写 SVG，不引 CDN，断网也能显示。

注意：`infer.py` 里固定 `pretrained=False`。权重随后会被 state_dict 覆盖，设 `True` 会先联网下载 ImageNet 权重，答辩现场断网就卡死。

## 在另一台电脑上跑

```bash
git clone https://gitee.com/li-yizhang00/chinese_medical.git
cd chinese_medical
uv sync                       # 按 uv.lock 装依赖（含 cu128 版 torch）
uv run python run_app.py      # http://127.0.0.1:5000
```

- `weights/resnet18_best.pth`（42.7 MB，epoch 5）随仓库分发，**clone 下来不用训练就能打开识别页**。启动时按 `runs/resnet18/best.pth` → `weights/resnet18_best.pth` 的顺序找权重：本机训练过就用训练产物，没训练过就用仓库里这份。
- **图片不在仓库里**（`train/`、`val/` 被忽略）。新机器可以跑界面做单图识别，但要训练或批量评估，得先按上面《获取数据》准备好 `train/`、`val/`。
- **指标看板依赖 `runs/eval_val/`，它不进 git**。新机器点开会提示"还没有评估产物"，属于预期；要看图表就在新机器上跑一次 `src.evaluate`（需要 val 图片），或者把旧机器 `runs/eval_val/` 整个目录拷贝过来。
- 没有 GPU 也能跑：`infer.py` 自动回退 CPU，单图几十毫秒，答辩够用。

## 协作约定

- **不要提交图像、训练产物、日志**：`.gitignore` 已排除 `train/`、`val/`、`.venv/`、`.idea/`、`checkpoints/`、`runs/`、`*.pth` 等；唯一例外是 `weights/` 下那份分发权重（为了让别人 clone 即可运行）。其余大文件误加请在本轮提交前 `git reset` 掉，不要推到远端。
- **类别口径固定为 20 类**：`label.txt` 的编号是全组共用的输出通道顺序，改动会让已有权重与结果文件失效。确需增删类别时，先讨论并在提交信息中说明影响范围（重训、重新对齐旧指标）。
- **先同步再动手**：`git pull --rebase` 后再开始改动，减少冲突。
- **分支独立开发**：`main` 保持可运行；新功能用 `feature/<描述>`，修 bug 用 `fix/<描述>`，完成后合并回 `main`。
- **提交信息**：`<type>: <一句话说明>`，`type` 取 `feat` / `fix` / `docs` / `refactor` / `exp` 之一；实验性改动用 `exp:` 前缀并在正文写清对比对象。
- **实验记录**：超参、随机种子、指标结果写进提交信息或 `runs/` 下的本地记录（不入库），保证别人能复现到同一组数字。

## 数据来源与许可

- 原始数据集：[智慧岐黄：163 种中药材深度图像辨识库](https://aistudio.baidu.com/dataset/detail/246739/file)，飞桨 AI Studio 星河社区，数据集 ID `246739`；本项目使用其中 20 类子集。
- 本仓库的 `train.txt` / `val.txt` / `label.txt` 由该数据集整理筛选生成，图像文件不入库（见[获取数据](#获取数据)）。
- 许可与引用：以 AI Studio 数据集页面的说明为准。**TODO**：使用前请在数据集详情页确认授权范围与是否要求署名，并把页面上的许可类型、引用格式（含作者/发布方、发布时间）补充到这里；若页面未声明明确许可，则仅在组内使用，不要公开分发图像。
- 发表论文或报告时，请在致谢中注明数据来源（飞桨 AI Studio，数据集 ID 246739）并遵循原作者的引用要求。
