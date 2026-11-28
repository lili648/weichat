"""本地大模型接入层：为识别结果提供「AI 药师解读」与多轮追问。

实现方式为 Ollama 原生 /api/chat（流式），只依赖标准库，不引入新依赖。
可用环境变量覆盖：

    OLLAMA_HOST   默认 http://127.0.0.1:11434
    OLLAMA_MODEL  默认 qwen2.5:7b-instruct

设计要点：
1. 模型只作为「解读层」，识别仍由 ResNet-18 完成，二者互不阻塞；
2. 强约束提示词：只依据传入的药材档案，档案未记载就明说，禁止编造剂量与疗效；
3. 一律输出中文短句，流式返回，前端边生成边显示。
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Iterator

from app.herb_profile import EMPTY_PROFILE, HERB_PROFILES

DEFAULT_MODEL = "qwen2.5:7b-instruct"
PROBE_TIMEOUT = 4
REQUEST_TIMEOUT = 180
NUM_CTX = 4096
MAX_HISTORY = 8

SYSTEM_PROMPT = (
    "你是中药饮片识别系统内置的药师助手，服务对象是中医药专业的学生与图鉴学习者。"
    "回答规则：\n"
    "1. 只依据用户提供的「药材档案」与中药学通用常识作答；档案未记载的内容，明确说“档案未记载”，不要补全。\n"
    "2. 一律使用中文，短句分点，总字数控制在 120 字以内。\n"
    "3. 不给出具体克数剂量、不判断病情、不替代医师；涉及用药安全时提示遵医嘱。\n"
    "4. 与中药无关的话题，礼貌说明只能回答饮片相关问题。"
)


class LLMError(RuntimeError):
    """大模型不可用或调用失败。"""


def _base() -> str:
    raw = (os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").strip().rstrip("/")
    if not raw.startswith(("http://", "https://")):
        raw = "http://" + raw
    return raw


def model_name() -> str:
    return (os.environ.get("OLLAMA_MODEL") or DEFAULT_MODEL).strip()


def _open(path: str, payload: dict | None = None, timeout: int = REQUEST_TIMEOUT):
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        _base() + path, data=data, headers={"Content-Type": "application/json"}
    )
    return urllib.request.urlopen(request, timeout=timeout)


def status() -> dict:
    """探测 Ollama 与本机模型是否就绪，供页面状态 chip 使用。"""
    name = model_name()
    info = {"ready": False, "model": name, "base": _base(), "models": [], "error": None}
    try:
        with _open("/api/tags", timeout=PROBE_TIMEOUT) as response:
            tags = json.loads(response.read().decode("utf-8"))
    except Exception as exc:  # 服务没启动、端口不通、被防火墙拦截等
        info["error"] = f"Ollama 未启动（{exc}）"
        return info
    names = [item.get("name", "") for item in tags.get("models", [])]
    info["models"] = names
    if name in names:
        info["ready"] = True
    elif names:
        info["error"] = f"未找到 {name}，本机已有：{', '.join(names)}"
    else:
        info["error"] = "本机尚无模型，请先执行 ollama pull " + name
    return info


def profile_for(pinyin: str) -> dict:
    """按拼音 key 取药材档案，未收录时返回占位档案。"""
    return HERB_PROFILES.get((pinyin or "").strip().lower(), EMPTY_PROFILE)


def _context(zh: str, pinyin: str, prob: float | None, profile: dict) -> str:
    """把识别结果与结构化档案拼成模型可读的事实块。"""
    lines = [f"药材名：{zh or pinyin or '未知'}（拼音 key：{pinyin or '未知'}）"]
    if prob is not None:
        lines.append(f"视觉模型置信度：{prob * 100:.1f}%")
    lines.append(f"别名：{profile.get('alias', '—')}")
    lines.append(f"分类：{profile.get('category', '—')}")
    lines.append(f"性味归经：{profile.get('nature', '—')}")
    lines.append(f"主要功用：{'、'.join(profile.get('functions') or []) or profile.get('summary', '—')}")
    lines.append(f"常见应用：{'；'.join(profile.get('applications') or []) or '—'}")
    lines.append(f"用法用量：{profile.get('usage', '—')}")
    lines.append(f"使用注意：{profile.get('caution', '—')}")
    return "\n".join(lines)


def explain_messages(zh: str, pinyin: str, prob: float | None = None) -> list[dict]:
    """识别成功后自动生成的「一次解读」提示词。"""
    profile = profile_for(pinyin)
    task = (
        "请基于上述档案输出四行短句，每行不超过 35 字，用「①②③④」编号：\n"
        "① 一句话说明这是什么药、属于哪一类；\n"
        "② 一个最典型的性状鉴别要点（看颜色、形状、断面或气味）；\n"
        "③ 一个最常见的应用场景；\n"
        "④ 一句使用注意。\n"
        "不要重复档案原文，不要出现剂量数字。"
    )
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": _context(zh, pinyin, prob, profile) + "\n\n" + task},
    ]


def chat_messages(
    zh: str,
    pinyin: str,
    question: str,
    history: list[dict] | None = None,
    prob: float | None = None,
) -> list[dict]:
    """多轮追问：档案作为事实底座，历史只保留最近若干轮。"""
    profile = profile_for(pinyin)
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "【当前识别的药材档案】\n" + _context(zh, pinyin, prob, profile)},
    ]
    trimmed = (history or [])[-MAX_HISTORY:]
    for turn in trimmed:
        role = "assistant" if turn.get("role") == "assistant" else "user"
        text = (turn.get("content") or "").strip()
        if text:
            messages.append({"role": role, "content": text})
    messages.append({"role": "user", "content": question.strip()})
    return messages


FREE_SYSTEM_PROMPT = (
    "你是中药饮片识别系统内置的「AI 问答」助手，服务对象是中医药专业的学生与图鉴学习者。"
    "回答规则：\n"
    "1. 擅长范围是中药饮片：来源、性味归经、功效主治、性状鉴别、炮制、配伍禁忌等；通识类问题也可以直接回答。\n"
    "2. 一律使用中文，先给结论再补要点，短句分点，一般不超过 200 字。\n"
    "3. 不给出具体克数剂量、不判断具体病情、不替代医师；涉及用药安全时提示遵医嘱。\n"
    "4. 不确定的内容直接说明“不确定”或“档案未收录”，禁止编造药典条文、文献与数据。"
)

MAX_QUESTION = 500
MAX_TURN_CHARS = 1200


def ask_messages(question: str, history: list[dict] | None = None) -> list[dict]:
    """自由问答：不绑定识别结果，历史只保留最近若干轮。"""
    messages = [{"role": "system", "content": FREE_SYSTEM_PROMPT}]
    for turn in (history or [])[-MAX_HISTORY:]:
        if not isinstance(turn, dict):
            continue
        role = "assistant" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("content") or "").strip()
        if text:
            messages.append({"role": role, "content": text[:MAX_TURN_CHARS]})
    messages.append({"role": "user", "content": question.strip()})
    return messages


def stream_chat(messages: list[dict], temperature: float = 0.3) -> Iterator[str]:
    """流式调用 /api/chat，逐段 yield 增量文本。"""
    payload = {
        "model": model_name(),
        "messages": messages,
        "stream": True,
        "options": {
            "temperature": temperature,
            "num_ctx": NUM_CTX,
            "num_predict": 320,
            "top_p": 0.9,
            "repeat_penalty": 1.05,
        },
    }
    try:
        response = _open("/api/chat", payload)
    except urllib.error.URLError as exc:
        raise LLMError(f"无法连接本地大模型：{exc}") from exc

    with response:
        for raw in response:
            line = raw.strip()
            if not line:
                continue
            try:
                chunk = json.loads(line.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            if chunk.get("error"):
                raise LLMError(str(chunk["error"]))
            piece = (chunk.get("message") or {}).get("content") or ""
            if piece:
                yield piece
            if chunk.get("done"):
                break


def sse(events: Iterator[dict]) -> Iterator[str]:
    """把事件字典序列化成 SSE 文本块。"""
    for event in events:
        yield "data: " + json.dumps(event, ensure_ascii=False) + "\n\n"
