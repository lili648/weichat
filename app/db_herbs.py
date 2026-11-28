"""药材图鉴的数据库读取层（SQL Server / pyodbc）。

设计原则
--------
1. 库可用   -> 图鉴的类别清单、样本数与示例图全部来自
   HerbRecognition.dbo.HerbCategory / dbo.HerbImage，不再扫描磁盘目录；
2. 库不可用 -> 各函数返回 None / 空列表，调用方回退到原来的
   data/herb_web 目录扫描 + label.txt，保证换台机器没装 SQL Server 也能跑；
3. 示例图按 ImageId 升序取第一张，二进制直接取自 ImageData 列；
4. 类别清单做 CATALOG_TTL 秒进程内缓存，避免首页高频重复聚合查询。

环境变量与 db_records 保持一致
-----------------------------
HERB_DB_ENABLE=0    关闭数据库访问，一律走磁盘回退
HERB_DB_CONN=...    覆盖默认连接串
HERB_DB_TIMEOUT=3   连接与查询超时秒数
"""

from __future__ import annotations

import threading
import time

from app import db_records

# 类别清单缓存时长（秒）：库内图鉴数据基本不变，60 秒足够挡住首页连点
CATALOG_TTL = 60.0

RETRY_SECONDS = 60.0

_state = {"checked": 0.0, "ok": False}
_catalog_cache = {"at": 0.0, "rows": None}
_lock = threading.Lock()


# --------------------------------------------------------------------------- #
# 连接与探活
# --------------------------------------------------------------------------- #
def _connect():
    import pyodbc  # 延迟导入：没装 pyodbc 的机器直接走磁盘回退

    return pyodbc.connect(db_records.CONN_STR, timeout=db_records.TIMEOUT)


def reset_cache() -> None:
    """手动清掉探活与类别缓存，下一次调用重新连库。"""
    with _lock:
        _state["checked"] = 0.0
        _state["ok"] = False
        _catalog_cache["at"] = 0.0
        _catalog_cache["rows"] = None


def available(force: bool = False) -> bool:
    """数据库是否可用（含图鉴两张表）。结果缓存 RETRY_SECONDS 秒。"""
    if not db_records.ENABLED:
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
                cur.execute("SELECT 1 FROM dbo.HerbCategory WHERE 1 = 0")
                cur.fetchall()
                cur.execute("SELECT 1 FROM dbo.HerbImage WHERE 1 = 0")
                cur.fetchall()
            finally:
                conn.close()
            ok = True
        except Exception:
            ok = False
        _state["checked"] = now
        _state["ok"] = ok
        if not ok:
            _catalog_cache["at"] = 0.0
            _catalog_cache["rows"] = None
        return ok


# --------------------------------------------------------------------------- #
# 类别清单
# --------------------------------------------------------------------------- #
CATALOG_SQL = """
SELECT c.CategoryId,
       c.Pinyin,
       c.ZhName,
       c.DrugCategory,
       COUNT_BIG(h.ImageId) AS Samples,
       MIN(CASE WHEN h.ImageData IS NOT NULL THEN h.ImageId END) AS FirstImage
FROM dbo.HerbCategory AS c
LEFT JOIN dbo.HerbImage AS h ON h.CategoryId = c.CategoryId
GROUP BY c.CategoryId, c.Pinyin, c.ZhName, c.DrugCategory
ORDER BY c.CategoryId
"""


def catalog(force: bool = False) -> list[dict] | None:
    """返回库内类别清单；库不可用或无数据返回 None（调用方回退磁盘）。"""
    if not available():
        return None
    now = time.monotonic()
    with _lock:
        if not force and _catalog_cache["rows"] is not None and now - _catalog_cache["at"] < CATALOG_TTL:
            return list(_catalog_cache["rows"])
    rows: list[dict] = []
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(CATALOG_SQL)
            for r in cur.fetchall():
                pinyin = (r[1] or "").strip()
                if not pinyin:
                    continue
                rows.append(
                    {
                        "index": int(r[0]),
                        "pinyin": pinyin,
                        "zh": (r[2] or "").strip(),
                        "drug_category": (r[3] or "").strip(),
                        "samples": int(r[4] or 0),
                        "first_image": int(r[5]) if r[5] is not None else None,
                    }
                )
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return None
    rows.sort(key=lambda item: item["index"])
    with _lock:
        _catalog_cache["at"] = now
        _catalog_cache["rows"] = list(rows)
    return rows


# --------------------------------------------------------------------------- #
# 示例图
# --------------------------------------------------------------------------- #
def first_image(pinyin: str) -> int | None:
    """某个拼音类别按 ImageId 升序的第一张图；类别不存在或库不可用返回 None。"""
    if not pinyin or not available():
        return None
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute(
                """
                SELECT MIN(h.ImageId)
                FROM dbo.HerbImage AS h
                JOIN dbo.HerbCategory AS c ON c.CategoryId = h.CategoryId
                WHERE c.Pinyin = ? AND h.ImageData IS NOT NULL
                """,
                pinyin,
            )
            row = cur.fetchone()
            return int(row[0]) if row and row[0] is not None else None
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return None


def image_bytes(image_id: int) -> bytes | None:
    """按 ImageId 取图片原始二进制；不存在或库不可用返回 None。"""
    if image_id is None or not available():
        return None
    try:
        conn = _connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT ImageData FROM dbo.HerbImage WHERE ImageId = ?", int(image_id))
            row = cur.fetchone()
            if not row or row[0] is None:
                return None
            return bytes(row[0])
        finally:
            conn.close()
    except Exception:
        reset_cache()
        return None


# --------------------------------------------------------------------------- #
# 自检
# --------------------------------------------------------------------------- #
def status() -> dict:
    """给 /api/db/status 用的图鉴数据源自检信息。"""
    info = {
        "enabled": bool(db_records.ENABLED),
        "available": available(),
        "storage": "sqlserver",
        "categories": 0,
        "images": 0,
    }
    rows = catalog()
    if not rows:
        info["storage"] = "disk-fallback"
        return info
    info["categories"] = len(rows)
    info["images"] = sum(r["samples"] for r in rows)
    return info
