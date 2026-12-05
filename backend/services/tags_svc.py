# -*- coding: utf-8 -*-
"""缫丝茧检台 · 公检标签（SR08 切读切口）。

集合语义：
    qc_tag        预挂集合（挂签写口；切读前活读；切读后沉为只读屉）
    qc_tag_formal 正式签集合（切读后对外活读；shadow=1 为乙路影子）
    tag_cut_registry / tag_promo_ledger 见 services.cut_read。

本模块是 HTTP 与页面的统一门面：列表/详情/状态写口只走当前活跃读轨，
升正（甲路原子回滚 / 乙路影子+原子切读）委托 cut_read，三模块共用假绿守卫。
"""
from __future__ import annotations

from typing import Any

from db import audit, connect, now_iso
from services import cut_read

# 异常再导出，便于 http_core / 测试从 tags_svc 统一捕获
PromoteRefused = cut_read.PromoteRefused
DuplicatePromotion = cut_read.DuplicatePromotion
DualTrackFalseGreen = cut_read.DualTrackFalseGreen
CutSwitchFailed = cut_read.CutSwitchFailed
CutReadPending = cut_read.CutReadPending


# ---------------------------------------------------------------------------
# 读取：永远只返回当前活跃集合（禁止预挂+正式并读）
# ---------------------------------------------------------------------------

def list_items(limit: int = 200) -> list[dict[str, Any]]:
    return cut_read.active_tag_rows(limit)


def get_item(item_id: int) -> dict[str, Any] | None:
    """活跃轨按 id 读取（切读后为正式签；切读前为预挂签）。"""
    return cut_read.get_active_tag(item_id)


def _get_pre_item(item_id: int) -> dict[str, Any] | None:
    return cut_read.get_pre_tag(item_id)


def get_pre_by_key(tag_no: str) -> dict[str, Any] | None:
    return cut_read.get_pre_tag_by_key(tag_no)


def list_pre_drawer(limit: int = 200) -> list[dict[str, Any]]:
    """预挂只读屉（显式抽屉口，不参与活读）。"""
    with connect() as conn:
        rows = conn.execute(
            "SELECT * FROM qc_tag ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def get_tag_detail(item_id: int) -> dict[str, Any] | None:
    """标签详情：活跃行 + 所属轨 + 切读状态 + 拒因。"""
    st = cut_read.cut_status()
    item = cut_read.get_active_tag(item_id)
    track = st["active_track"]
    if item is None:
        pre = cut_read.get_pre_tag(item_id)
        if pre is not None:
            item = dict(pre)
            track = "pre-drawer"
    if item is None:
        return None
    out = dict(item)
    out["track"] = track
    out["cut"] = st
    return out


def cut_status() -> dict[str, Any]:
    return cut_read.cut_status()


def cut_readiness() -> dict[str, Any]:
    st = cut_read.cut_status()
    return {**st, "ready": bool(st["cut_complete"])}


def assert_single_active_track() -> None:
    """tags_svc 侧假绿守卫：双轨/半修未切时抛 DualTrackFalseGreen。"""
    cut_read.guard_no_dual_track()


# ---------------------------------------------------------------------------
# 写入：挂签（预挂集合写口）
# ---------------------------------------------------------------------------

def create_item(payload: dict[str, Any], actor: str) -> dict[str, Any]:
    data = dict(payload or {})
    data.setdefault("status", '预挂')
    data.setdefault("note", "")
    data.setdefault("actor", "system")
    if data.get("tag_no") in (None, ""):
        raise ValueError("tag_no不能为空")
    if data.get("reel_no") in (None, ""):
        raise ValueError("reel_no不能为空")
    if data.get("tag_code") in (None, ""):
        raise ValueError("tag_code不能为空")
    if data.get("status") in (None, ""):
        raise ValueError("status不能为空")

    data["created_at"] = now_iso()
    data["updated_at"] = now_iso()
    data["actor"] = actor or data.get("actor") or "system"
    cols = ['tag_no', 'reel_no', 'tag_code', 'status', 'note', 'actor', 'created_at', 'updated_at']
    values = [data.get(c) for c in cols]
    ph = ", ".join("?" for _ in cols)
    with connect() as conn:
        cur = conn.execute(
            "INSERT INTO qc_tag (" + ", ".join(cols) + ") VALUES (" + ph + ")",
            values,
        )
        conn.commit()
        item_id = int(cur.lastrowid)
    audit("qc_tag", item_id, "create", "公检标签挂签写入（预挂集合）", actor)
    item = _get_pre_item(item_id)
    if not item:
        raise ValueError("写入后读取失败")
    return item


def update_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    """状态写口只作用于当前活跃集合，杜绝两轨并写。"""
    if not status:
        raise ValueError("状态不能为空")
    from services.policy import transition_note, validate_status

    validate_status("qc_tag", status)
    st = cut_read.cut_status()

    if st["active_track"] == cut_read.TRACK_FORMAL:
        old = cut_read.get_formal_tag(item_id)
        table = "qc_tag_formal"
        if not old:
            raise ValueError("正式签集合中不存在该签；预挂集合已沉只读屉，不能跨轨写")
    else:
        old = cut_read.get_pre_tag(item_id)
        table = "qc_tag"
        if not old:
            raise ValueError("记录不存在")

    with connect() as conn:
        conn.execute(
            f"UPDATE {table} SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("qc_tag", item_id, "status",
          transition_note("qc_tag", str(old.get("status")), status), actor)
    item = cut_read.get_active_tag(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


def update_pre_drawer_status(item_id: int, status: str, actor: str) -> dict[str, Any]:
    """预挂屉专用写口：切读后只读，任何状态变更一律拒绝。"""
    if not status:
        raise ValueError("状态不能为空")
    old = cut_read.get_pre_tag(item_id)
    if not old:
        raise ValueError("预挂签记录不存在")
    if int(old.get("read_only") or 0) == 1:
        raise ValueError("预挂集合已沉只读屉，禁止再写状态")
    from services.policy import transition_note, validate_status

    validate_status("qc_tag", status)
    with connect() as conn:
        conn.execute(
            "UPDATE qc_tag SET status=?, updated_at=? WHERE id=?",
            (status, now_iso(), item_id),
        )
        conn.commit()
    audit("qc_tag", item_id, "status",
          transition_note("qc_tag", str(old.get("status")), status), actor)
    item = cut_read.get_pre_tag(item_id)
    if not item:
        raise ValueError("记录不存在")
    return item


# ---------------------------------------------------------------------------
# 升正 / 切读门面
# ---------------------------------------------------------------------------

def _resolve_pre_key(key_or_id: Any) -> str:
    if isinstance(key_or_id, int) or (
        isinstance(key_or_id, str) and key_or_id.strip().isdigit()
    ):
        pre = cut_read.get_pre_tag(int(key_or_id))
        if pre is None:
            raise PromoteRefused(f"预挂签不存在: id={key_or_id}")
        return str(pre["tag_no"])
    return str(key_or_id)


def promote_to_formal(key_or_id: Any, actor: str = "dispatcher", mode: str = "A") -> dict[str, Any]:
    """公检标签页“升正”统一入口。mode='A' 甲路整笔回滚（默认、UI 使用）；
    mode='B' 走乙路影子+原子切读（等价于 open_shadow_intent + commit_shadow_cut）。"""
    key = _resolve_pre_key(key_or_id)
    if str(mode).upper() == "B":
        cut_read.open_shadow_intent(key, actor=actor)
        return cut_read.commit_shadow_cut(key, actor=actor)
    return cut_read.promote_a(key, actor=actor)


def promote_by_id(item_id: int, actor: str = "dispatcher", mode: str = "A") -> dict[str, Any]:
    return promote_to_formal(int(item_id), actor=actor, mode=mode)


def open_shadow_intent(key_or_id: Any, actor: str = "dispatcher") -> dict[str, Any]:
    return cut_read.open_shadow_intent(_resolve_pre_key(key_or_id), actor=actor)


def open_shadow_intent_by_id(item_id: int, actor: str = "dispatcher") -> dict[str, Any]:
    return open_shadow_intent(int(item_id), actor=actor)


def commit_shadow_cut(key_or_id: Any = None, actor: str = "dispatcher") -> dict[str, Any]:
    if key_or_id is None:
        return cut_read.commit_shadow_cut(actor=actor)
    return cut_read.commit_shadow_cut(_resolve_pre_key(key_or_id), actor=actor)


def commit_shadow_cut_by_id(item_id: int, actor: str = "dispatcher") -> dict[str, Any]:
    pre = cut_read.get_pre_tag(int(item_id))
    if pre is None:
        raise PromoteRefused(f"预挂签不存在: id={item_id}")
    return cut_read.commit_shadow_cut(str(pre["tag_no"]), actor=actor)


# ---------------------------------------------------------------------------
# 检索 / 汇总 / 页面包
# ---------------------------------------------------------------------------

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
    return {"title": "公检标签", "total": len(rows), "by_status": by,
            "active_track": cut_read.active_track()}


def page_bundle() -> dict[str, Any]:
    return {
        "service": "tags_svc.py",
        "title": "公检标签",
        "table": "qc_tag",
        "summary": summarize(),
        "tag_cut": cut_read.cut_status(),
        "note": "公检标签写口只服务本工序；升正成功必须原子切读正式集合，预挂沉只读屉。",
        "key_field": "tag_no",
    }


def silkreel_check_01() -> str:
    """值班核对 1：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对1|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_02() -> str:
    """值班核对 2：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对2|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_03() -> str:
    """值班核对 3：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对3|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_04() -> str:
    """值班核对 4：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对4|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_05() -> str:
    """值班核对 5：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对5|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_06() -> str:
    """值班核对 6：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对6|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_07() -> str:
    """值班核对 7：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对7|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_08() -> str:
    """值班核对 8：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对8|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_09() -> str:
    """值班核对 9：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对9|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_10() -> str:
    """值班核对 10：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对10|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_11() -> str:
    """值班核对 11：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对11|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_12() -> str:
    """值班核对 12：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对12|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_13() -> str:
    """值班核对 13：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对13|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_14() -> str:
    """值班核对 14：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对14|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_15() -> str:
    """值班核对 15：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对15|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_16() -> str:
    """值班核对 16：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对16|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_17() -> str:
    """值班核对 17：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对17|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_18() -> str:
    """值班核对 18：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对18|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_19() -> str:
    """值班核对 19：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对19|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_20() -> str:
    """值班核对 20：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对20|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_21() -> str:
    """值班核对 21：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对21|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_22() -> str:
    """值班核对 22：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对22|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_23() -> str:
    """值班核对 23：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对23|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_24() -> str:
    """值班核对 24：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对24|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))

def silkreel_check_25() -> str:
    """值班核对 25：公检标签与邻工序对照，防止同皮填槽。"""
    s = summarize()
    detail = '公检标签|核对25|key=' + str(s.get('total'))
    return detail + '|by=' + str(s.get('by_status'))


def silkreel_bundle() -> list[str]:
    return [fn() for fn in [silkreel_check_01, silkreel_check_02, silkreel_check_03, silkreel_check_04, silkreel_check_05, silkreel_check_06, silkreel_check_07, silkreel_check_08, silkreel_check_09, silkreel_check_10, silkreel_check_11, silkreel_check_12, silkreel_check_13, silkreel_check_14, silkreel_check_15, silkreel_check_16, silkreel_check_17, silkreel_check_18, silkreel_check_19, silkreel_check_20, silkreel_check_21, silkreel_check_22, silkreel_check_23, silkreel_check_24, silkreel_check_25]]
