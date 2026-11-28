"""三个页面的路由：首页（药材图鉴 + 搜索）、识别页、识别记录页。

识别推理本身仍在 app/routes.py（/recognize 与 /api/predict），本模块只负责：
- GET  /                         首页：类别卡片 + 搜索
- GET  /history                  识别记录页
- GET  /herb-image/<name>.jpg    类别示例图（服务端缩略图，带磁盘缓存）
- GET  /api/herbs                类别清单 JSON
- GET  /api/history              记录列表 JSON
- POST /api/history              新增一条记录（multipart：image + result）
- POST /api/history/clear        清空记录
- GET  /history/thumb/<name>     记录缩略图
"""

from __future__ import annotations

import io
import json
import uuid
from datetime import datetime
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    jsonify,
    render_template,
    request,
    send_file,
    url_for,
)

from app import db_herbs, db_records
from app.herb_profile import profile_for

ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = ROOT / "data" / "herb_web"
IMAGES_DIR = DATASET_DIR / "images"
LABEL_ZH = ROOT / "label_zh.txt"
LABEL_EN = ROOT / "label.txt"

STORE_DIR = ROOT / "data" / "app_data"
HISTORY_FILE = STORE_DIR / "history.json"
RECORD_THUMB_DIR = STORE_DIR / "record_thumbs"
HERB_THUMB_DIR = STORE_DIR / "herb_thumbs"

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
MAX_RECORDS = 120

pages = Blueprint("pages", __name__)


# --------------------------------------------------------------------------- #
# 类别元数据
# --------------------------------------------------------------------------- #
def _read_labels(path: Path) -> dict[int, str]:
    """label.txt / label_zh.txt 每行形如 `0 jinyinhua`，索引与名称用空格或制表符分隔。"""
    mapping: dict[int, str] = {}
    if not path.exists():
        return mapping
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 1)
        if len(parts) != 2 or not parts[0].isdigit():
            continue
        mapping[int(parts[0])] = parts[1].strip()
    return mapping


def _first_image(folder: Path) -> Path | None:
    if not folder.is_dir():
        return None
    for item in sorted(folder.iterdir()):
        if item.is_file() and item.suffix.lower() in IMAGE_SUFFIXES:
            return item
    return None


def herb_catalog() -> list[dict]:
    """返回 20 个类别的展示信息。

    库可用时类别、样本数与示例图全部来自 HerbCategory / HerbImage 表；
    库不可用时回退到 data/herb_web 目录扫描 + label.txt。
    """
    names_zh = _read_labels(LABEL_ZH)
    rows = db_herbs.catalog()
    if rows:
        return [
            {
                "index": row["index"],
                "zh": row["zh"] or names_zh.get(row["index"], row["pinyin"]),
                "pinyin": row["pinyin"],
                "en": row["pinyin"],
                "samples": row["samples"],
                "has_image": row["first_image"] is not None,
                "image_url": url_for("pages.herb_image", name=row["pinyin"]),
                "profile": profile_for(row["pinyin"]),
            }
            for row in rows
        ]

    names_en = _read_labels(LABEL_EN)
    items: list[dict] = []
    for index in sorted(names_en):
        pinyin = names_en[index]
        folder = IMAGES_DIR / pinyin
        sample_count = (
            sum(1 for p in folder.glob("*") if p.is_file() and p.suffix.lower() in IMAGE_SUFFIXES)
            if folder.is_dir()
            else 0
        )
        items.append(
            {
                "index": index,
                "zh": names_zh.get(index, pinyin),
                "pinyin": pinyin,
                "en": pinyin,
                "samples": sample_count,
                "has_image": _first_image(folder) is not None,
                "image_url": url_for("pages.herb_image", name=pinyin),
                "profile": profile_for(pinyin),
            }
        )
    return items


# --------------------------------------------------------------------------- #
# 缩略图工具
# --------------------------------------------------------------------------- #
def _write_thumbnail(source, target: Path, box: int = 480) -> bool:
    """用 Pillow 生成等比缩略图；失败（缺 Pillow / 图片损坏）返回 False。"""
    try:
        from PIL import Image
    except Exception:  # pragma: no cover - Pillow 缺失时降级为原图直出
        return False
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(source, (bytes, bytearray)):
            image = Image.open(io.BytesIO(source))
        else:
            image = Image.open(source)
        image = image.convert("RGB")
        image.thumbnail((box, box))
        image.save(target, "JPEG", quality=82, optimize=True)
        return True
    except Exception:
        return False


def _safe_name(name: str) -> bool:
    return bool(name) and "/" not in name and "\\" not in name and ".." not in name


# --------------------------------------------------------------------------- #
# 记录存储（数据库优先，JSON 兜底）
# --------------------------------------------------------------------------- #
# 记录优先落到 SQL Server 的 HerbRecognition.dbo.RecognitionRecord 表，
# 数据库不可用（未装驱动 / 实例未启动 / 无权限）时自动回退到 history.json，
# 两条路径返回的记录字典结构完全一致，前端无需感知。
def _load_records(source: str = db_records.SOURCE_WEB) -> list[dict]:
    rows = db_records.load_records(source, MAX_RECORDS)
    if not rows:  # 库不可用（None）或库内为空时，用 JSON 镜像兜底
        return _load_records_json()
    return rows


def _load_records_json() -> list[dict]:
    if not HISTORY_FILE.exists():
        return []
    try:
        data = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _save_records(records: list[dict], source: str = db_records.SOURCE_WEB) -> None:
    # 数据库是主存储；命中时仍同步一份 JSON 镜像，库故障回退时不会看到陈旧数据
    if db_records.save_records(source, records, RECORD_THUMB_DIR, MAX_RECORDS):
        try:
            _save_records_json(records)
        except OSError:
            pass
        return
    _save_records_json(records)


def _save_records_json(records: list[dict]) -> None:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    temp = HISTORY_FILE.with_suffix(".json.tmp")
    temp.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(HISTORY_FILE)


def _clean_topk(raw) -> list[dict]:
    cleaned: list[dict] = []
    if not isinstance(raw, list):
        return cleaned
    for item in raw[:5]:
        if not isinstance(item, dict):
            continue
        try:
            prob = float(item.get("prob") or 0)
        except (TypeError, ValueError):
            prob = 0.0
        cleaned.append(
            {
                "zh": str(item.get("zh") or item.get("name") or ""),
                "en": str(item.get("en") or ""),
                "prob": round(prob, 6),
            }
        )
    return cleaned


# --------------------------------------------------------------------------- #
# 页面
# --------------------------------------------------------------------------- #
@pages.get("/catalog")
def home():
    herbs = herb_catalog()
    return render_template(
        "home.html",
        herbs=herbs,
        total_classes=len(herbs),
        total_samples=sum(h["samples"] for h in herbs),
    )


@pages.get("/history")
def history():
    records = _load_records()
    return render_template("history.html", records=records, total=len(records))


# --------------------------------------------------------------------------- #
# 接口
# --------------------------------------------------------------------------- #
@pages.get("/ai")
def ai_chat():
    return render_template("ai.html")


@pages.get("/api/herbs")
def api_herbs():
    return jsonify(ok=True, herbs=herb_catalog())


@pages.get("/api/db/status")
def api_db_status():
    """存储自检：确认识别记录与药材图鉴当前走数据库还是回退到了本地文件。"""
    info = db_records.status()
    info["storage"] = "sqlserver" if info.get("available") else "json-fallback"
    info.pop("conn", None)
    herbs = db_herbs.status()
    info["catalog"] = herbs["storage"]
    info["herb_categories"] = herbs["categories"]
    info["herb_images"] = herbs["images"]
    return jsonify(ok=True, **info)


@pages.get("/herb-image/<name>.jpg")
def herb_image(name: str):
    """类别示例图：库内二进制优先（带磁盘缩略图缓存），库不可用时读本地文件。"""
    if not _safe_name(name):
        abort(404)
    image_id = db_herbs.first_image(name)
    if image_id is not None:
        cache = HERB_THUMB_DIR / f"{name}-{image_id}.jpg"
        if not cache.exists():
            data = db_herbs.image_bytes(image_id)
            if not data:
                abort(404)
            if not _write_thumbnail(data, cache, 480):
                return Response(data, mimetype="image/jpeg", max_age=3600)
        return send_file(cache, mimetype="image/jpeg", max_age=86400)
    source = _first_image(IMAGES_DIR / name)
    if source is None:
        abort(404)
    cache = HERB_THUMB_DIR / f"{name}.jpg"
    if not cache.exists() or cache.stat().st_mtime < source.stat().st_mtime:
        if not _write_thumbnail(source, cache, 480):
            return send_file(source, max_age=3600)
    return send_file(cache, mimetype="image/jpeg", max_age=86400)


@pages.get("/api/history")
def api_history():
    return jsonify(ok=True, records=_load_records())


@pages.post("/api/history")
def api_history_add():
    upload = request.files.get("image")
    if upload is None:
        return jsonify(ok=False, error="缺少图片文件"), 400
    raw = upload.read()
    if not raw:
        return jsonify(ok=False, error="图片内容为空"), 400

    try:
        payload = json.loads(request.form.get("result") or "{}")
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    topk = _clean_topk(payload.get("topk"))
    if not topk:
        return jsonify(ok=False, error="缺少识别结果"), 400

    record_id = uuid.uuid4().hex[:12]
    thumb_name = f"{record_id}.jpg"
    _write_thumbnail(raw, RECORD_THUMB_DIR / thumb_name, 520)

    record = {
        "id": record_id,
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "filename": (upload.filename or "未命名图片")[:80],
        "size_kb": round(len(raw) / 1024, 1),
        "top": topk[0],
        "topk": topk,
        "elapsed_ms": payload.get("elapsed_ms"),
        "thumb": thumb_name,
    }

    records = _load_records()
    records.insert(0, record)
    dropped = records[MAX_RECORDS:]
    records = records[:MAX_RECORDS]
    for item in dropped:
        thumb = item.get("thumb") if isinstance(item, dict) else None
        if thumb and _safe_name(thumb):
            stale = RECORD_THUMB_DIR / thumb
            if stale.exists():
                try:
                    stale.unlink()
                except OSError:
                    pass
    _save_records(records)
    return jsonify(ok=True, record=record, total=len(records))


@pages.post("/api/history/clear")
def api_history_clear():
    records = _load_records()
    for item in records:
        thumb = item.get("thumb") if isinstance(item, dict) else None
        if not thumb or not _safe_name(thumb):
            continue
        target = RECORD_THUMB_DIR / thumb
        if target.exists():
            try:
                target.unlink()
            except OSError:
                pass
    _save_records([])
    return jsonify(ok=True, cleared=len(records))


@pages.get("/history/thumb/<name>")
def history_thumb(name: str):
    if not _safe_name(name):
        abort(404)
    target = RECORD_THUMB_DIR / name
    if not target.exists():
        # 缩略图缓存丢失时从数据库 Thumb 列取回，跨机器/清缓存后仍能显示历史记录
        cached = None
        for source in (db_records.SOURCE_WEB, db_records.SOURCE_MP):
            cached = db_records.fetch_thumb(source, name)
            if cached:
                break
        if not cached:
            abort(404)
        try:
            RECORD_THUMB_DIR.mkdir(parents=True, exist_ok=True)
            target.write_bytes(cached)
        except OSError:
            return Response(cached, mimetype="image/jpeg", max_age=86400)
    return send_file(target, mimetype="image/jpeg", max_age=86400)


@pages.get("/history/record/<rid>")
def history_record(rid: str):
    """单条记录的独立打印视图：浏览器「另存为 PDF」即可导出本次识别报告。"""
    if not _safe_name(rid):
        abort(404)
    # 记录可能来自网页端（web）或小程序端（mp）：两个源都查，避免手机端导出 404
    record = None
    for source in (db_records.SOURCE_WEB, db_records.SOURCE_MP):
        record = next((item for item in _load_records(source) if item.get("id") == rid), None)
        if record is not None:
            break
    if record is None:
        abort(404)
    top = record.get("top") or {}
    profile = profile_for(top.get("en") or "")
    return render_template(
        "record_print.html",
        record=record,
        top=top,
        topk=(record.get("topk") or [])[:5],
        profile=profile,
        printed_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    )
