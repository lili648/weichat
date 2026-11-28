"""微信小程序专用接口层。

与网页端接口的差异：
- 只返回纯 JSON，不渲染 HTML，方便 wx.request / wx.uploadFile 直接消费；
- 识别接口一次返回「Top5 + 药材档案 + 记录 id」，小程序端无须多次请求；
- AI 解读与追问改为一次性返回全文（小程序没有 EventSource，无法消费 SSE）；
- 图片地址返回相对路径，由小程序 utils/api.js 拼接服务地址。

路由前缀统一为 /api/mp，网页端原有接口完全不受影响。
"""

from __future__ import annotations

import base64
import binascii
import uuid
from datetime import datetime

from flask import Blueprint, Response, current_app, jsonify, request, send_file

from app import db_herbs, db_records, llm
from app.herb_profile import profile_for
from app.infer import ModelNotReady
from app.pages import (
    HERB_THUMB_DIR,
    MAX_RECORDS,
    RECORD_THUMB_DIR,
    _clean_topk,
    _load_records,
    _safe_name,
    _save_records,
    _write_thumbnail,
    herb_catalog,
)

mp = Blueprint("mp", __name__, url_prefix="/api/mp")

ALLOWED_SUFFIX = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}


def predictor():
    return current_app.extensions["predictor"]


# ---------------------------------------------------------------- 工具函数
def _read_image():
    """兼容三种上传方式：multipart 文件 / JSON base64 / 原始二进制 body。

    返回 (bytes, filename)；没有可用图片时返回 (None, "")。
    """
    upload = request.files.get("image") or request.files.get("file")
    if upload is not None and upload.filename:
        return upload.read(), upload.filename

    payload = request.get_json(silent=True)
    if isinstance(payload, dict):
        raw_b64 = payload.get("image") or payload.get("base64") or ""
        if isinstance(raw_b64, str) and raw_b64:
            if "," in raw_b64[:64]:  # 允许 data:image/jpeg;base64,xxxx 形式
                raw_b64 = raw_b64.split(",", 1)[1]
            try:
                return base64.b64decode(raw_b64), str(payload.get("filename") or "wx.jpg")
            except (binascii.Error, ValueError):
                return None, ""
        return None, ""

    raw = request.get_data(cache=False)
    if raw:
        return raw, request.args.get("filename") or "wx.jpg"
    return None, ""


def _record_from(raw: bytes, filename: str, topk: list, elapsed_ms) -> dict:
    """把一次识别写入识别记录（与网页端 /api/history 完全同构）。"""
    record_id = uuid.uuid4().hex[:12]
    thumb_name = f"{record_id}.jpg"
    _write_thumbnail(raw, RECORD_THUMB_DIR / thumb_name, 520)

    record = {
        "id": record_id,
        "ts": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "filename": (filename or "未命名图片")[:80],
        "size_kb": round(len(raw) / 1024, 1),
        "top": topk[0],
        "topk": topk,
        "elapsed_ms": elapsed_ms,
        "thumb": thumb_name,
    }

    records = _load_records(db_records.SOURCE_MP)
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
    _save_records(records, db_records.SOURCE_MP)
    return record


def _payload() -> tuple[str, str, float | None]:
    data = request.get_json(silent=True) or {}
    zh = str(data.get("zh") or "").strip()
    pinyin = str(data.get("pinyin") or "").strip()
    try:
        prob = float(data["prob"]) if data.get("prob") is not None else None
    except (TypeError, ValueError):
        prob = None
    return zh, pinyin, prob


def _generate(messages) -> tuple[str, str]:
    """把流式片段拼成整段文本，返回 (text, error)。"""
    pieces: list[str] = []
    try:
        for piece in llm.stream_chat(messages):
            pieces.append(piece)
    except llm.LLMError as exc:
        return "".join(pieces), str(exc)
    except Exception as exc:  # 模型进程被杀、显存不足等
        current_app.logger.exception("mp llm failed")
        return "".join(pieces), f"生成中断：{exc}"
    return "".join(pieces), ""


# ---------------------------------------------------------------- 基础信息
@mp.get("/config")
def api_config():
    return jsonify(ok=True, model=predictor().status(), llm=llm.status())


@mp.get("/herbs")
def api_herbs():
    herbs = []
    for item in herb_catalog():
        herbs.append(
            {
                "index": item["index"],
                "zh": item["zh"],
                "pinyin": item["pinyin"],
                "samples": item["samples"],
                "has_image": item["has_image"],
                "image": f"/herb-image/{item['pinyin']}.jpg" if item["has_image"] else "",
                "profile": item["profile"],
            }
        )
    return jsonify(ok=True, total=len(herbs), herbs=herbs)


@mp.get("/herb")
def api_herb():
    """单个药材档案：?pinyin=rougui&zh=肉桂"""
    pinyin = (request.args.get("pinyin") or "").strip().lower()
    if not pinyin:
        return jsonify(ok=False, error="缺少 pinyin 参数"), 400
    match = next((item for item in herb_catalog() if item["pinyin"] == pinyin), None)
    if match is None:
        return jsonify(
            ok=True,
            zh=request.args.get("zh") or pinyin,
            pinyin=pinyin,
            image="",
            profile=profile_for(pinyin),
        )
    return jsonify(
        ok=True,
        zh=match["zh"],
        pinyin=match["pinyin"],
        samples=match["samples"],
        image=f"/herb-image/{match['pinyin']}.jpg" if match["has_image"] else "",
        profile=match["profile"],
    )


@mp.get("/herb-image/<name>")
def api_herb_image(name: str):
    """与网页端同名接口同源，便于小程序拼接绝对地址；库内二进制优先。"""
    if not _safe_name(name):
        return jsonify(ok=False, error="非法名称"), 400
    stem = name.rsplit(".", 1)[0] if "." in name else name
    image_id = db_herbs.first_image(stem)
    if image_id is not None:
        cache = HERB_THUMB_DIR / f"{stem}-{image_id}.jpg"
        if not cache.exists():
            data = db_herbs.image_bytes(image_id)
            if not data:
                return jsonify(ok=False, error="没有示例图"), 404
            if not _write_thumbnail(data, cache, 480):
                return Response(data, mimetype="image/jpeg", max_age=3600)
        return send_file(cache, mimetype="image/jpeg", max_age=86400)
    cache = HERB_THUMB_DIR / name
    if not cache.exists():
        from app.pages import _first_image, IMAGES_DIR

        source = _first_image(IMAGES_DIR / stem)
        if source is None:
            return jsonify(ok=False, error="没有示例图"), 404
        _write_thumbnail(source, cache, 480)
    return send_file(cache, mimetype="image/jpeg", max_age=86400)


# ---------------------------------------------------------------- 识别
@mp.post("/recognize")
def api_recognize():
    raw, filename = _read_image()
    if not raw:
        return jsonify(ok=False, error="没有收到图片，请用 multipart 字段 image 上传"), 400

    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ".jpg"
    if suffix not in ALLOWED_SUFFIX:
        suffix = ".jpg"

    try:
        result = predictor().predict(raw, topk=5)
    except ModelNotReady as exc:
        return jsonify(ok=False, error=str(exc)), 503
    except Exception as exc:
        current_app.logger.exception("mp predict failed")
        return jsonify(ok=False, error=f"识别失败：{exc}"), 500

    topk = _clean_topk(result.get("topk"))
    if not topk:
        return jsonify(ok=False, error="模型没有返回结果"), 500

    top = topk[0]
    save = str(request.args.get("save") or "1") not in {"0", "false", "False"}
    record = _record_from(raw, filename, topk, result.get("elapsed_ms")) if save else None

    return jsonify(
        ok=True,
        top=top,
        topk=topk,
        elapsed_ms=result.get("elapsed_ms"),
        profile=profile_for(top.get("en") or ""),
        record=record,
        thumb=(f"/history/thumb/{record['thumb']}" if record else ""),
    )


# ---------------------------------------------------------------- 识别记录
@mp.get("/history")
def api_history():
    records = _load_records(db_records.SOURCE_MP)
    for item in records:
        if isinstance(item, dict) and item.get("thumb"):
            item["thumb_url"] = f"/history/thumb/{item['thumb']}"
    return jsonify(ok=True, total=len(records), records=records)


@mp.post("/history/clear")
def api_history_clear():
    records = _load_records(db_records.SOURCE_MP)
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
    _save_records([], db_records.SOURCE_MP)
    return jsonify(ok=True, cleared=len(records))


# ---------------------------------------------------------------- AI 解读
@mp.post("/llm/explain")
def api_llm_explain():
    zh, pinyin, prob = _payload()
    if not zh and not pinyin:
        return jsonify(ok=False, error="缺少药材名称"), 400
    text, error = _generate(llm.explain_messages(zh, pinyin, prob))
    if error and not text:
        return jsonify(ok=False, error=error), 502
    return jsonify(ok=True, text=text, error=error)


@mp.post("/llm/chat")
def api_llm_chat():
    zh, pinyin, prob = _payload()
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify(ok=False, error="问题不能为空"), 400
    if len(question) > 300:
        return jsonify(ok=False, error="问题太长，请控制在 300 字内"), 400
    history = data.get("history") if isinstance(data.get("history"), list) else []
    text, error = _generate(llm.chat_messages(zh, pinyin, question, history, prob))
    if error and not text:
        return jsonify(ok=False, error=error), 502
    return jsonify(ok=True, text=text, error=error)

@mp.get("/llm/status")
def api_llm_status():
    return jsonify(ok=True, **llm.status())


@mp.post("/llm/ask")
def api_llm_ask():
    """自由问答页：不依赖识别结果，带最近若干轮上下文。"""
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify(ok=False, error="问题不能为空"), 400
    if len(question) > llm.MAX_QUESTION:
        return jsonify(ok=False, error=f"问题太长，请控制在 {llm.MAX_QUESTION} 字内"), 400
    history = data.get("history") if isinstance(data.get("history"), list) else []
    text, error = _generate(llm.ask_messages(question, history))
    if error and not text:
        return jsonify(ok=False, error=error), 502
    return jsonify(ok=True, text=text, error=error)
