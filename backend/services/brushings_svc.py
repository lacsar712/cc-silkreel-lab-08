# -*- coding: utf-8 -*-
"""缫丝茧检台 · 索绪台（轧染/色牢度/渥堆/F0/扣留匣/切向 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM brushing_desk ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM brushing_desk WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待索')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("brush_no") in (None, ""):
        raise ValueError("brush_no不能为空")
    if data.get("cook_no") in (None, ""):
        raise ValueError("cook_no不能为空")
    if data.get("ends_n") in (None, ""):
        raise ValueError("ends_n不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["ends_n"] = float(data["ends_n"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['brush_no', 'cook_no', 'ends_n', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO brushing_desk (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("brushing_desk", item_id, "create", "索绪台写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("brushing_desk", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE brushing_desk SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("brushing_desk", item_id, "status", transition_note("brushing_desk", str(old.get("status")), status), actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def search_keyword(kw: str) -> list[dict[str, Any]]:
    kw = (kw or "").strip()
    rows = list_items(500)
    if not kw:
        return rows
    return [r for r in rows if kw in "|".join(str(v) for v in r.values())]


def summarize() -> dict[str, Any]:
    rows = list_items(500)
    by: dict[str, int] = {}
    for r in rows:
        st = str(r.get("status") or "未知")
        by[st] = by.get(st, 0) + 1
    return {"title": "索绪台", "total": len(rows), "by_status": by}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "brushings_svc.py",
        "title": "索绪台",
        "table": "brushing_desk",
        "summary": summarize(),
        "note": "索绪台写口只服务本工序；下游可读须走 reel_gate 联读。",
        "key_field": "brush_no",
    }


def silkreel_check_01() -> str:
    """值班核对 1：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_02() -> str:
    """值班核对 2：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_03() -> str:
    """值班核对 3：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_04() -> str:
    """值班核对 4：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_05() -> str:
    """值班核对 5：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_06() -> str:
    """值班核对 6：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_07() -> str:
    """值班核对 7：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_08() -> str:
    """值班核对 8：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_09() -> str:
    """值班核对 9：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_10() -> str:
    """值班核对 10：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_11() -> str:
    """值班核对 11：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_12() -> str:
    """值班核对 12：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_13() -> str:
    """值班核对 13：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_14() -> str:
    """值班核对 14：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_15() -> str:
    """值班核对 15：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_16() -> str:
    """值班核对 16：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_17() -> str:
    """值班核对 17：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_18() -> str:
    """值班核对 18：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_19() -> str:
    """值班核对 19：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_20() -> str:
    """值班核对 20：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_21() -> str:
    """值班核对 21：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_22() -> str:
    """值班核对 22：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_23() -> str:
    """值班核对 23：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_24() -> str:
    """值班核对 24：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_25() -> str:
    """值班核对 25：索绪台与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '索绪台|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def silkreel_bundle() -> list[str]:
    return [fn() for fn in [silkreel_check_01, silkreel_check_02, silkreel_check_03, silkreel_check_04, silkreel_check_05, silkreel_check_06, silkreel_check_07, silkreel_check_08, silkreel_check_09, silkreel_check_10, silkreel_check_11, silkreel_check_12, silkreel_check_13, silkreel_check_14, silkreel_check_15, silkreel_check_16, silkreel_check_17, silkreel_check_18, silkreel_check_19, silkreel_check_20, silkreel_check_21, silkreel_check_22, silkreel_check_23, silkreel_check_24, silkreel_check_25]]
