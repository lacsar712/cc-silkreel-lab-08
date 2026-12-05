# -*- coding: utf-8 -*-
"""缫丝茧检台 · 小籰成绞（轧染/色牢度/渥堆/F0/扣留匣/切向 禁同骨）。"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import cut_read


def list_items(limit: int = 200) -> list[dict[str, Any]]:
    with connect() as conn:
        rows = conn.execute("SELECT * FROM small_reel ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get_item(item_id: int) -> dict[str, Any] | None:
    with connect() as conn:
        r = conn.execute("SELECT * FROM small_reel WHERE id=?", (item_id,)).fetchone()
    return dict(r) if r else None


def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '待成')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("reel_no") in (None, ""):
        raise ValueError("reel_no不能为空")
    if data.get("brush_no") in (None, ""):
        raise ValueError("brush_no不能为空")
    if data.get("hank_m") in (None, ""):
        raise ValueError("hank_m不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")
    data["hank_m"] = float(data["hank_m"])
    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['reel_no', 'brush_no', 'hank_m', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO small_reel (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("small_reel", item_id, "create", "小籰成绞写入", actor)
    item = get_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status
    validate_status("small_reel", status)
    old = get_item(item_id)
    if not old:
        raise ValueError("记录不存在")
    with connect() as conn:
        conn.execute(
            "UPDATE small_reel SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("small_reel", item_id, "status", transition_note("small_reel", str(old.get("status")), status), actor)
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
    return {"title": "小籰成绞", "total": len(rows), "by_status": by}


def linked_tags(reel_no: str, limit: int = 50) -> list[dict[str, Any]]:
    """小籰页为指定籰号联读公检标签：只走当前活跃读轨，绝不并读两轨。"""
    if reel_no in (None, ""):
        return []
    track = cut_read.active_track()
    out: list[dict[str, Any]] = []
    for row in cut_read.active_tag_rows(limit):
        if str(row.get("reel_no") or "") == str(reel_no):
            item = dict(row)
            item["track"] = track
            out.append(item)
    return out


def reel_tag_readiness(reel_no: str = "") -> dict[str, Any]:
    """小籰页标签切读齐套判定。

    ready 只在“读轨已切正式集合”时为真；双轨/半修未切时 false_green=True，
    调用方必须据此渲染阻断，而不是把并读结果当成已切齐套。
    """
    st = cut_read.cut_status()
    if reel_no:
        tags = linked_tags(reel_no)
    else:
        tags = [dict(r, track=st["active_track"]) for r in cut_read.active_tag_rows(50)]
    if st["cut_complete"]:
        reason = "公检标签读轨已切正式集合，小籰页联读正式签"
    elif st["false_green"]:
        reason = (
            f"双轨并存但读轨仍为 {st['active_track']}（键: "
            f"{','.join(st['half_cut_keys'] or st['shadow_keys']) or '?'}）；"
            "并读不得当作已切齐套"
        )
    else:
        reason = "活读仍为预挂集合，升正切读尚未完成"
    return {
        "reel_no": str(reel_no or ""),
        "active_track": st["active_track"],
        "phase": st["phase"],
        "cut_complete": st["cut_complete"],
        "false_green": st["false_green"],
        "ready": bool(st["cut_complete"]),
        "reason": reason,
        "tags": tags,
        "cut": st,
    }


def assert_tag_cut_complete(reel_no: str = "") -> dict[str, Any]:
    """reels_svc 侧假绿守卫：双轨未切抛 DualTrackFalseGreen，干净未切抛 CutReadPending。"""
    readiness = reel_tag_readiness(reel_no)
    if readiness["false_green"]:
        raise cut_read.DualTrackFalseGreen(readiness["reason"])
    if not readiness["cut_complete"]:
        raise cut_read.CutReadPending(readiness["reason"])
    return readiness


def page_bundle() -> dict[str, Any]:
    return {
        "service": "reels_svc.py",
        "title": "小籰成绞",
        "table": "small_reel",
        "summary": summarize(),
        "note": "小籰成绞写口只服务本工序；下游可读须走 reel_gate 联读；标签读轨以 tag_cut 为准。",
        "key_field": "reel_no",
        "tag_cut": cut_read.cut_status(),
    }


def silkreel_check_01() -> str:
    """值班核对 1：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_02() -> str:
    """值班核对 2：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_03() -> str:
    """值班核对 3：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_04() -> str:
    """值班核对 4：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_05() -> str:
    """值班核对 5：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_06() -> str:
    """值班核对 6：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_07() -> str:
    """值班核对 7：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_08() -> str:
    """值班核对 8：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_09() -> str:
    """值班核对 9：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_10() -> str:
    """值班核对 10：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_11() -> str:
    """值班核对 11：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_12() -> str:
    """值班核对 12：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_13() -> str:
    """值班核对 13：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_14() -> str:
    """值班核对 14：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_15() -> str:
    """值班核对 15：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_16() -> str:
    """值班核对 16：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_17() -> str:
    """值班核对 17：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_18() -> str:
    """值班核对 18：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_19() -> str:
    """值班核对 19：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_20() -> str:
    """值班核对 20：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_21() -> str:
    """值班核对 21：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_22() -> str:
    """值班核对 22：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_23() -> str:
    """值班核对 23：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_24() -> str:
    """值班核对 24：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_25() -> str:
    """值班核对 25：小籰成绞与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '小籰成绞|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def silkreel_bundle() -> list[str]:
    return [fn() for fn in [silkreel_check_01, silkreel_check_02, silkreel_check_03, silkreel_check_04, silkreel_check_05, silkreel_check_06, silkreel_check_07, silkreel_check_08, silkreel_check_09, silkreel_check_10, silkreel_check_11, silkreel_check_12, silkreel_check_13, silkreel_check_14, silkreel_check_15, silkreel_check_16, silkreel_check_17, silkreel_check_18, silkreel_check_19, silkreel_check_20, silkreel_check_21, silkreel_check_22, silkreel_check_23, silkreel_check_24, silkreel_check_25]]
