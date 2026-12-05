# -*- coding: utf-8 -*-
"""联读门闩 · 缫丝茧检台（SR08 切读切口）。

公检标签存在预挂 / 正式两套集合时，本门闩是“齐套”结论的唯一出口：
- pages.tags 永远取当前活跃读轨（cut_read.active_tag_rows），不做两轨并读；
- 额外给出 tag_cut 状态与 readiness.checks 中的 tags_cut 门闩；
- 双轨/半修未切（false_green）时，tags_cut 检查不通过，triage 列“切读假绿”。
"""
from __future__ import annotations
from typing import Any
from db import connect
from services import cut_read


def snapshot(ref: str = "") -> dict[str, Any]:
    with connect() as conn:
        packs = {
        "cocoons": conn.execute("SELECT * FROM cocoon_intake ORDER BY id DESC LIMIT 8").fetchall(),
        "cooks": conn.execute("SELECT * FROM cook_batch ORDER BY id DESC LIMIT 8").fetchall(),
        "brushings": conn.execute("SELECT * FROM brushing_desk ORDER BY id DESC LIMIT 8").fetchall(),
        "deniers": conn.execute("SELECT * FROM denier_test ORDER BY id DESC LIMIT 8").fetchall(),
        "drops": conn.execute("SELECT * FROM drop_end ORDER BY id DESC LIMIT 8").fetchall(),
        "splices": conn.execute("SELECT * FROM splice_desk ORDER BY id DESC LIMIT 8").fetchall(),
        "reels": conn.execute("SELECT * FROM small_reel ORDER BY id DESC LIMIT 8").fetchall(),
        }
    out = {k: [dict(r) for r in rows] for k, rows in packs.items()}
    # 标签包走切读活跃轨（预挂或正式），绝不 UNION 两轨
    out["tags"] = cut_read.active_tag_rows(8)
    tag_cut = cut_read.cut_status()

    checks = []
    for k, rows in out.items():
        ok = bool(rows)
        checks.append({
            "title": k,
            "ok": ok,
            "detail": ("已有记录" if ok else "尚无记录") + (f" · 引用={ref}" if ref else ""),
        })

    # SR08 切读门闩：tags_cut 独立判定，禁止把双轨并读当齐套
    if tag_cut["cut_complete"]:
        cut_ok = True
        cut_detail = f"读轨已切正式集合 · cut_id={tag_cut.get('cut_id') or ''}"
    elif tag_cut["false_green"]:
        keys = ",".join(tag_cut["half_cut_keys"] or tag_cut["shadow_keys"]) or "?"
        cut_ok = False
        cut_detail = (
            f"双轨并存但读轨仍为 {tag_cut['active_track']}（键: {keys}）；"
            "并读/影子/半修不得判定已切齐套"
        )
    else:
        cut_ok = False
        cut_detail = "活读预挂集合，公检升正切读未完成"

    checks.append({
        "title": "tags_cut",
        "ok": cut_ok,
        "detail": cut_detail + (f" · 引用={ref}" if ref else ""),
        "kind": "cut_read",
    })

    from services.rules import rules_bundle
    return {
        "ref": ref,
        "pages": out,
        "tag_cut": tag_cut,
        "rules": rules_bundle(),
        "readiness": {
            "summary_zh": "联读齐套概览（含 SR08 标签切读门闩）",
            "checks": checks,
        },
    }


def triage() -> dict[str, Any]:
    items = []
    snap = snapshot()
    for c in snap["readiness"]["checks"]:
        if not c["ok"]:
            items.append({"kind": "缺册", "ref": c["title"], "text": c["detail"]})

    # SR08 切读阻断/假绿队列
    st = snap["tag_cut"]
    if st.get("false_green"):
        keys = ",".join(st.get("dual_track_keys") or st.get("half_cut_keys")
                        or st.get("shadow_keys") or []) or "?"
        items.append({
            "kind": "切读假绿",
            "ref": "tags",
            "text": f"预挂与正式双轨并存而读轨未切（键: {keys}）；禁止并读当已切齐套",
        })
    elif not st.get("cut_complete") and st.get("pre_count", 0) > 0:
        items.append({
            "kind": "切读待办",
            "ref": "tags",
            "text": "公检标签仍活读预挂集合；升正成功后必须原子切读正式集合，预挂沉只读屉",
        })

    from services.rules import all_rule_entries
    for e in all_rule_entries():
        if e.get("status") in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配", "失败"}:
            items.append({"kind": "规则提示", "ref": e["slug"], "text": e["hint"]})
    return {"count": len(items), "items": items}


def board() -> dict[str, Any]:
    t = triage()
    from services.rules import rules_bundle
    return {"title": '缫丝茧检台', "triage": t, "chain": '鲜茧点收 → 煮茧锅次 → 索绪台 → 纤度检定 → 切断落绪 → 捻接台 → 小籰成绞 → 公检标签', "rules": rules_bundle()}
