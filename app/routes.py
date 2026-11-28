"""HTTP 路由：识别页、推理接口、大模型解读、指标看板、评估产物图片。"""

import json
from pathlib import Path

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
    send_from_directory,
)

from app import llm
from app.infer import ModelNotReady, Predictor
from app.report import ARTIFACT_TITLES, EVAL_DIR, collect

ALLOWED_SUFFIX = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}

web = Blueprint("web", __name__)


def predictor() -> Predictor:
    return current_app.extensions["predictor"]


@web.get("/recognize")
@web.get("/")
def recognize():
    return render_template("index.html", model=predictor().status(), llm=llm.status())


@web.post("/api/predict")
def api_predict():
    upload = request.files.get("image")
    if upload is None or not upload.filename:
        return jsonify(ok=False, error="没有收到图片文件"), 400
    if Path(upload.filename).suffix.lower() not in ALLOWED_SUFFIX:
        return jsonify(ok=False, error="只支持 jpg / jpeg / png / webp / bmp"), 400

    try:
        result = predictor().predict(upload.read())
    except ModelNotReady as exc:
        return jsonify(ok=False, error=str(exc)), 503
    except Exception as exc:  # 单张图片损坏等，返回可读提示而不是 500 堆栈
        current_app.logger.exception("predict failed")
        return jsonify(ok=False, error=f"识别失败：{exc}"), 500

    return jsonify(ok=True, **result, model=predictor().status())


@web.get("/metrics")
def metrics():
    return render_template("metrics.html", report=collect(), model=predictor().status())


@web.get("/artifact/<name>")
def artifact(name):
    if name not in ARTIFACT_TITLES:
        abort(404)
    return send_from_directory(EVAL_DIR, name, max_age=0)


# ---------------------------------------------------------------- 大模型解读
SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",  # 反向代理下禁用缓冲，保证逐字输出
}


def _event_stream(messages):
    """把模型的流式片段包装成 SSE 事件；出错时以 error 事件收尾而不是断流。"""

    def generate():
        try:
            for piece in llm.stream_chat(messages):
                yield "data: " + json.dumps({"delta": piece}, ensure_ascii=False) + "\n\n"
            yield "data: " + json.dumps({"done": True}, ensure_ascii=False) + "\n\n"
        except llm.LLMError as exc:
            yield "data: " + json.dumps({"error": str(exc)}, ensure_ascii=False) + "\n\n"
        except Exception as exc:  # 模型进程被杀、显存不足等
            current_app.logger.exception("llm stream failed")
            yield "data: " + json.dumps({"error": f"生成中断：{exc}"}, ensure_ascii=False) + "\n\n"

    return Response(generate(), mimetype="text/event-stream", headers=SSE_HEADERS)


def _payload():
    data = request.get_json(silent=True) or {}
    zh = str(data.get("zh") or "").strip()
    pinyin = str(data.get("pinyin") or "").strip()
    try:
        prob = float(data["prob"]) if data.get("prob") is not None else None
    except (TypeError, ValueError):
        prob = None
    return zh, pinyin, prob


@web.get("/api/llm/status")
def api_llm_status():
    return jsonify(ok=True, **llm.status())


@web.post("/api/llm/explain")
def api_llm_explain():
    """识别成功后的一次性解读，流式返回。"""
    zh, pinyin, prob = _payload()
    if not zh and not pinyin:
        return jsonify(ok=False, error="缺少药材名称"), 400
    return _event_stream(llm.explain_messages(zh, pinyin, prob))


@web.post("/api/llm/chat")
def api_llm_chat():
    """围绕当前识别结果的追问，带最近若干轮上下文。"""
    zh, pinyin, prob = _payload()
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify(ok=False, error="问题不能为空"), 400
    if len(question) > 300:
        return jsonify(ok=False, error="问题太长，请控制在 300 字内"), 400
    history = data.get("history") if isinstance(data.get("history"), list) else []
    return _event_stream(llm.chat_messages(zh, pinyin, question, history, prob))


@web.post("/api/llm/ask")
def api_llm_ask():
    data = request.get_json(silent=True) or {}
    question = str(data.get("question") or "").strip()
    if not question:
        return jsonify(ok=False, error="问题不能为空"), 400
    if len(question) > llm.MAX_QUESTION:
        return jsonify(ok=False, error="问题太长"), 400
    history = data.get("history") if isinstance(data.get("history"), list) else []
    return _event_stream(llm.ask_messages(question, history))
