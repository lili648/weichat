"""识别记录的数据库持久化层（SQL Server / pyodbc）。

设计原则
--------
1. 库可用  -> 以 HerbRecognition.dbo.RecognitionRecord 表为唯一数据源；
2. 库不可用 -> 各函数返回 None / False，调用方回退到原来的
   data/app_data/history.json，保证换台机器没装 SQL Server 也能跑；
3. 识别记录写入后不再修改，save_records 只做「补插缺失 + 删多余」，不重写旧行；
4. Source 列区分来源：web（网页版）/ mp（小程序版），两套服务共用一张表但互不可见。

环境变量
--------
HERB_DB_ENABLE=0    关闭数据库访问，一律走 JSON 回退
HERB_DB_CONN=...    覆盖默认连接串
HERB_DB_TIMEOUT=3   连接与查询超时秒数
"""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

SOURCE_WEB = "web"
SOURCE_MP = "mp"

DEFAULT_CONN = (
    "DRIVER={ODBC Driver 18 for SQL Server};"
    r"SERVER=.\SQLEXPRESS;"
    "DATABASE=HerbRecognition;"
    "Trusted_Connection=yes;"
    "Encrypt=yes;"
    "TrustServerCertificate=yes;"
)

CONN_STR = os.environ.get("HERB_DB_CONN") or DEFAULT_CONN
ENABLED = str(os.environ.get("HERB_DB_ENABLE", "1")).strip().lower() not in {
    "0",
    "false",
    "no",
    "off",
}
try:
    TIMEOUT = max(1, int(os.environ.get("HERB_DB_TIMEOUT", "3")))
except ValueError:
    TIMEOUT = 3

# 不可用时不要每个请求都重连，缓存一次探测结果；间隔到点后再试
RETRY_SECONDS = 60.0
_TS_FMT = "%Y-%m-%d %H:%M:%S"

_state = {"checked": 0.0, "ok": False}
_lock = threading.Lock()


# --------------------------------------------------------------------------- #
# 连接与探活
# --------------------------------------------------------------------------- #
def _connect():
    import pyodbc  # 延迟导入：没装 pyodbc 的机器直接走 JSON 回退

    return pyodbc.connect(CONN_STR, timeout=TIMEOUT)


def reset_cache() -> None:
    """手动清掉探活缓存，下一次调用重新连库。"""
    with _lock:
        _state["checked"] = 0.0
        _state["ok"] = False


def available(force: bool = False) -> bool:
    """数据库是否可用。结果缓存 RETRY_SECONDS 秒，避免识别高峰期反复建连。"""
    if not ENABLED:
        return False
    now = time.monotonic()
    with _lock:
        if not force and _state["checked"] and now - _state["checked"] < RETRY_SECONDS:
            return bool(_state["ok"])
        ok = False
        try:
            conn = _connect()
            try:
                cur = conn.cursor()
                cur.execute("SELECT 1 FROM dbo.RecognitionRecord WHERE 1 = 0")
                cur.fetchall()
            finally:
                conn.close()
            ok = True
        except Exception:
            ok = False
        _state["checked"] = now
        _state["ok"] = ok
        return ok


# --------------------------------------------------------------------------- #
# 记录 <-> 数据行 映射
# --------------------------------------------------------------------------- #
def _parse_ts(value: str) -> datetime:
    try:
        return datetime.strptime(str(value), _TS_FMT)
    except (TypeError, ValueError):
        return datetime.now()


def _clip(text, size: int) -> str | None:
    if text is None:
        return None
    return str(text)[:size]


def _prob(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return round(min(max(number, 0.0), 1.0), 5)


def _thumb_bytes(record: dict, thumb_dir: Path | None) -> bytes | None:
    name = record.get("thumb")
    if not thumb_dir or not name or "/" in str(name) or "\\" in str(name) or ".." in str(name):
        return None
    target = Path(thumb_dir) / str(name)
    try:
        return target.read_bytes() if target.is_file() else None
    except OSError:
        return None


def _row_to_record(row) -> dict:
    rid, ts, filename, size_kb, top_zh, top_en, top_prob, topk_json, elapsed = row
    topk: list = []
    if topk_json:
        try:
            parsed = json.loads(topk_json)
            if isinstance(parsed, list):
                topk = parsed
        except (TypeError, ValueError):
            topk = []
    top = {"zh": top_zh, "en": top_en}
    if top_prob is not None:
        top["prob"] = float(top_prob)
    if not topk:
        topk = [top]
    return {
        "id": rid,
        "ts": ts.strftime(_TS_FMT) if isinstance(ts, datetime) else str(ts),
        "filename": filename or "未命名图片",
        "size_kb": float(size_kb) if size_kb is not None else None,
        "top": topk[0] if topk else top,
        "topk": topk,
        "elapsed_ms": elapsed,
        "thumb": f"{rid}.jpg",
    }


SELECT_SQL = """
SELECT TOP (?) RecordId, Ts, FileName, SizeKb, TopZh, TopEn, TopProb, TopKJson, ElapsedMs
FROM dbo.RecognitionRecord
WHERE Source = ?
ORDER BY Ts DESC, RecordId DESC
"""

INSERT_SQL = """
INSERT INTO dbo.RecognitionRecord
    (Source, RecordId, Ts, FileName, SizeKb, TopZh, TopEn, TopProb, TopKJson, ElapsedMs, Thumb)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""


# --------------------------------------------------------------------------- #
# 读
# --------------------------------------------------------------------------- #
def load_records(source: str, limit: int = 120) -> list[dict] | None:
    """读取某个来源的识别记录；数据库不可用时返回 None（调用方回退 JSON）。"""
    if not available():
        return None
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(SELECT_SQL, int(limit), source)
            return [_row_to_record(row) for row in cur.fetchall()]
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return None


def fetch_thumb(source: str, thumb_name: str) -> bytes | None:
    """按缩略图文件名取二进制；文件名即 RecordId.jpg。"""
    if not available():
        return None
    stem = str(thumb_name).rsplit(".", 1)[0]
    if not stem or "/" in stem or "\\" in stem or ".." in stem:
        return None
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(
                "SELECT Thumb FROM dbo.RecognitionRecord WHERE Source = ? AND RecordId = ?",
                source,
                stem,
            )
            row = cur.fetchone()
            return bytes(row[0]) if row and row[0] else None
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return None


# --------------------------------------------------------------------------- #
# 写
# --------------------------------------------------------------------------- #
def save_records(source: str, records: list[dict], thumb_dir=None, limit: int = 120) -> bool:
    """把整份记录列表落库：补插缺失行、删除列表里已不存在的行。

    返回 True 表示已写入数据库，调用方不必再写 JSON；False 表示库不可用，
    调用方应回退到原 JSON 逻辑。
    """
    if not available():
        return False

    thumb_path = Path(thumb_dir) if thumb_dir else None
    items = [item for item in (records or []) if isinstance(item, dict) and item.get("id")]
    items = items[: int(limit)]
    keep_ids = {str(item["id"]) for item in items}

    try:
        conn = _connect()
        try:
            conn.timeout = TIMEOUT
            cur = conn.cursor()
            cur.execute(
                "SELECT RecordId FROM dbo.RecognitionRecord WHERE Source = ?", source
            )
            existing = {str(row[0]) for row in cur.fetchall()}

            for item in items:
                rid = str(item["id"])
                if rid in existing:
                    continue
                top = item.get("top") or {}
                topk = item.get("topk") or ([top] if top else [])
                cur.execute(
                    INSERT_SQL,
                    source,
                    rid,
                    _parse_ts(item.get("ts")),
                    _clip(item.get("filename") or "未命名图片", 400),
                    round(float(item.get("size_kb") or 0), 1),
                    _clip(top.get("zh"), 64),
                    _clip(top.get("en"), 32),
                    _prob(top.get("prob")),
                    json.dumps(topk, ensure_ascii=False),
                    int(item["elapsed_ms"]) if item.get("elapsed_ms") is not None else None,
                    _thumb_bytes(item, thumb_path),
                )

            stale = existing - keep_ids
            if stale:
                marks = ",".join("?" for _ in stale)
                cur.execute(
                    f"DELETE FROM dbo.RecognitionRecord WHERE Source = ? AND RecordId IN ({marks})",
                    source,
                    *sorted(stale),
                )

            conn.commit()
            return True
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return False


def clear_records(source: str) -> int | None:
    """清空某个来源的全部记录，返回删除条数；库不可用返回 None。"""
    if not available():
        return None
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute("DELETE FROM dbo.RecognitionRecord WHERE Source = ?", source)
            removed = cur.rowcount or 0
            conn.commit()
            return max(0, int(removed))
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return None


# --------------------------------------------------------------------------- #
# 自检
# --------------------------------------------------------------------------- #
def status() -> dict:
    info = {
        "enabled": ENABLED,
        "available": available(force=True),
        "server": r".\SQLEXPRESS",
        "database": "HerbRecognition",
        "conn": CONN_STR,
    }
    if info["available"]:
        try:
            conn = _connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT Source, COUNT(*) FROM dbo.RecognitionRecord GROUP BY Source"
                )
                info["counts"] = {row[0]: int(row[1]) for row in cur.fetchall()}
            finally:
                conn.close()
        except Exception:
            info["counts"] = {}
    return info


if __name__ == "__main__":
    print(json.dumps(status(), ensure_ascii=False, indent=2))
