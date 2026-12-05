# -*- coding: utf-8 -*-
"""缫丝茧检台 · 行业规则册（功能题切口预留）。"""
from __future__ import annotations
from typing import Any

CHAIN = '鲜茧点收 → 煮茧锅次 → 索绪台 → 纤度检定 → 切断落绪 → 捻接台 → 小籰成绞 → 公检标签'
FORBID = '轧染/色牢度/渥堆/F0/扣留匣/切向'
PRODUCT = 'cc-silkreel-lab'

def rule_cocoons_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """鲜茧点收入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    return {
        "step": 1,
        "slug": 'cocoons',
        "title": '鲜茧点收',
        "table": 'cocoon_intake',
        "status": status,
        "default_status": '草稿',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_cocoons_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """鲜茧点收阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_cocoons_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("鲜茧点收仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("鲜茧点收失败档禁止签发类写口")
    return out

def rule_cooks_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """煮茧锅次入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '试煮')
    return {
        "step": 2,
        "slug": 'cooks',
        "title": '煮茧锅次',
        "table": 'cook_batch',
        "status": status,
        "default_status": '试煮',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_cooks_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """煮茧锅次阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_cooks_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("煮茧锅次仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("煮茧锅次失败档禁止签发类写口")
    return out

def rule_brushings_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """索绪台入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待索')
    return {
        "step": 3,
        "slug": 'brushings',
        "title": '索绪台',
        "table": 'brushing_desk',
        "status": status,
        "default_status": '待索',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_brushings_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """索绪台阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_brushings_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("索绪台仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("索绪台失败档禁止签发类写口")
    return out

def rule_deniers_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """纤度检定入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未检')
    return {
        "step": 4,
        "slug": 'deniers',
        "title": '纤度检定',
        "table": 'denier_test',
        "status": status,
        "default_status": '未检',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_deniers_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """纤度检定阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_deniers_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("纤度检定仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("纤度检定失败档禁止签发类写口")
    return out

def rule_drops_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """切断落绪入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '未清')
    return {
        "step": 5,
        "slug": 'drops',
        "title": '切断落绪',
        "table": 'drop_end',
        "status": status,
        "default_status": '未清',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_drops_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """切断落绪阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_drops_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("切断落绪仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("切断落绪失败档禁止签发类写口")
    return out

def rule_splices_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """捻接台入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待捻')
    return {
        "step": 6,
        "slug": 'splices',
        "title": '捻接台',
        "table": 'splice_desk',
        "status": status,
        "default_status": '待捻',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_splices_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """捻接台阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_splices_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("捻接台仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("捻接台失败档禁止签发类写口")
    return out

def rule_reels_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """小籰成绞入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '待成')
    return {
        "step": 7,
        "slug": 'reels',
        "title": '小籰成绞',
        "table": 'small_reel',
        "status": status,
        "default_status": '待成',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_reels_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """小籰成绞阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_reels_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("小籰成绞仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("小籰成绞失败档禁止签发类写口")
    return out

def rule_tags_entry(row: dict[str, Any] | None = None) -> dict[str, Any]:
    """公检标签入口规则：状态与邻工序对照。"""
    row = row or {}
    status = str(row.get("status") or '草稿')
    return {
        "step": 8,
        "slug": 'tags',
        "title": '公检标签',
        "table": 'qc_tag',
        "status": status,
        "default_status": '草稿',
        "hint": f"本工序当前态={status}；主链={CHAIN}",
    }

def rule_tags_blockers(row: dict[str, Any] | None = None) -> list[str]:
    """公检标签阻断文案（基线占位，出题时钉死真门闩）。"""
    info = rule_tags_entry(row)
    out = []
    if info["status"] in {"草稿", "试焙", "试煮", "试凝", "试拆", "试配"}:
        out.append("公检标签仍为试/草稿档，下游正式写口应拒")
    if info["status"] in {"失败"}:
        out.append("公检标签失败档禁止签发类写口")
    return out

def all_rule_entries() -> list[dict[str, Any]]:
    return [
        rule_cocoons_entry(),
        rule_cooks_entry(),
        rule_brushings_entry(),
        rule_deniers_entry(),
        rule_drops_entry(),
        rule_splices_entry(),
        rule_reels_entry(),
        rule_tags_entry(),
    ]

def rules_bundle() -> dict[str, Any]:
    return {
        "product": PRODUCT,
        "chain": CHAIN,
        "forbid": FORBID,
        "entries": all_rule_entries(),
    }

