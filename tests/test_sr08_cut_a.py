# -*- coding: utf-8 -*-
"""SR08 切口 · 甲路验收：切读失败必须整笔回滚升正。

甲路语义（题目原文）：
    切读失败整笔回滚升正。正式挂签成功后必须切换读集合：
    正式签集合对外，预挂沉只读屉；切读失败则正式签零增。

本文件钉死的不变量：
    1. 夹具“挂签未切读”先存在：活读仍是预挂集合，cut_complete=False；
    2. 甲路成功：正式行与读轨切换在同一事务提交，读者立即改读正式集合，
       预挂集合整体沉为只读屉，审计留恰好一条 cut_read 切读痕，账实对账平；
    3. 失败测甲（注入切读故障，正式行已在事务内写入但切读未闭合）：
       整笔回滚 —— 正式签零增、读集合仍预挂、预挂未降只读、
       审计无 cut_read 痕、拒因持久化在标签详情；故障解除后重试可成功且只一路。
"""
from __future__ import annotations

import json

import pytest

from conftest import audit_rows, table_count
from services import cut_read, tags_svc


KEY_HAPPY = "SR08-A-HAPPY-01"
KEY_FAIL = "SR08-A-FAIL-01"
KEY_HTTP = "SR08-A-HTTP-01"
KEY_OBS = "SR08-A-OBS-01"


def _post_handle(path: str, body: dict | None = None, token: str | None = None,
                  cookies: dict | None = None):
    from http_core import handle

    ck = dict(cookies or {})
    hd = {}
    if token:
        hd["X-Silkreel-Token"] = token
    return handle("POST", path, body or {}, ck, hd)


def _get_handle(path: str, token: str | None = None, cookies: dict | None = None):
    from http_core import handle

    ck = dict(cookies or {})
    hd = {}
    if token:
        hd["X-Silkreel-Token"] = token
    return handle("GET", path, None, ck, hd)


def _login(username: str, password: str = "silkreel") -> str:
    from auth import login

    token = login(username, password)
    assert token, f"登录失败: {username}"
    return token


# ---------------------------------------------------------------------------
# 0. 红灯基线：夹具挂签未切读
# ---------------------------------------------------------------------------

def test_a01_fixture_hung_pre_tag_is_not_cut(hang_pre_tag):
    """挂签夹具成立但切读未完成：活读预挂、无切读痕、cut_complete 为假。"""
    pre = hang_pre_tag(tag_no=KEY_HAPPY, reel_no="SR08-REEL-A1")

    st = cut_read.cut_status()
    assert st["scope"] == "qc_tag"
    assert st["active_track"] == cut_read.TRACK_PRE
    assert st["cut_complete"] is False
    assert st["false_green"] is False  # 干净的未切读，不存在双轨

    # 公检标签页列表仍只见预挂签
    rows = tags_svc.list_items(200)
    keys = [r.get("tag_no") for r in rows]
    assert KEY_HAPPY in keys
    assert all("shadow" not in r for r in rows)

    # 小籰页联读同样只拿到预挂
    from services import reels_svc

    linked = reels_svc.linked_tags("SR08-REEL-A1")
    assert any(t["tag_no"] == KEY_HAPPY and t.get("track") == "pre" for t in linked)

    # 审计里没有切读痕
    assert audit_rows(action="cut_read") == []
    assert pre["id"] > 0


# ---------------------------------------------------------------------------
# 1. 甲路成功：原子升正 + 切读，读集合切换，预挂沉只读屉
# ---------------------------------------------------------------------------

def test_a02_promote_atomic_success_switches_read_track(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_HAPPY, reel_no="SR08-REEL-A2")

    result = tags_svc.promote_to_formal(KEY_HAPPY, actor="dispatcher", mode="A")

    assert result["ok"] is True
    assert result["mode"] == "A"
    cut_id = result["cut_id"]
    assert cut_id

    # 读轨已切到正式集合
    st = cut_read.cut_status()
    assert st["active_track"] == cut_read.TRACK_FORMAL
    assert st["phase"] == cut_read.PHASE_LIVE_FORMAL
    assert st["cut_complete"] is True
    assert st["cut_id"] == cut_id

    # 公检标签页 / 通用列表改读正式签集合
    rows = tags_svc.list_items(200)
    formal_rows = [r for r in rows if r.get("tag_no") == KEY_HAPPY]
    assert len(formal_rows) == 1
    formal_row = formal_rows[0]
    assert formal_row["status"] == "正式"
    assert formal_row.get("shadow") == 0
    assert formal_row.get("pre_key") == KEY_HAPPY

    # 标签详情（正式签）可读到切读溯源
    detail = tags_svc.get_tag_detail(formal_row["id"])
    assert detail["track"] == "formal"
    assert detail["cut"]["cut_complete"] is True

    # 预挂集合仍在，但已沉为只读屉：行保留、read_only=1
    pre_again = tags_svc.get_pre_by_key(KEY_HAPPY)
    assert pre_again is not None
    assert pre_again["id"] == pre["id"]
    assert int(pre_again["read_only"]) == 1
    drawer = tags_svc.list_pre_drawer(200)
    assert any(r["tag_no"] == KEY_HAPPY for r in drawer)

    # 小籰页联读改读正式集合
    from services import reels_svc

    linked = reels_svc.linked_tags("SR08-REEL-A2")
    assert len(linked) == 1
    assert linked[0]["tag_no"] == KEY_HAPPY
    assert linked[0]["track"] == "formal"

    readiness = reels_svc.reel_tag_readiness("SR08-REEL-A2")
    assert readiness["ready"] is True
    assert readiness["cut_complete"] is True
    assert readiness["false_green"] is False

    # 审计：恰好一条 cut_read 切读痕，且带 cut_id 与键
    cuts = audit_rows(action="cut_read")
    assert len(cuts) == 1
    assert cuts[0]["detail"].find(KEY_HAPPY) >= 0
    assert cuts[0]["detail"].find(cut_id) >= 0
    assert cuts[0]["actor"] == "dispatcher"

    # 账实对账平
    rec = cut_read.reconcile()
    assert rec["ok"] is True, rec["problems"]
    assert rec["counts"]["formal_live"] >= 1
    assert rec["counts"]["committed_ledger"] == 1


# ---------------------------------------------------------------------------
# 2. 失败测甲：切读故障 -> 整笔回滚，正式签零增
# ---------------------------------------------------------------------------

def test_a03_cut_failure_rolls_back_entire_promotion(hang_pre_tag, monkeypatch):
    pre = hang_pre_tag(tag_no=KEY_FAIL, reel_no="SR08-REEL-A3")
    pre_id = pre["id"]

    # 故障注入：正式行 INSERT 之后、读轨切换门闩处失败
    def _faulty_switch(conn, **kwargs):
        raise cut_read.CutSwitchFailed("南浔切读注入失败：读集合门闩未闭合")

    monkeypatch.setattr(cut_read, "perform_cut_switch", _faulty_switch)

    with pytest.raises(cut_read.PromoteRefused) as ei:
        tags_svc.promote_to_formal(KEY_FAIL, actor="dispatcher", mode="A")
    reason = str(ei.value)
    assert "切读" in reason

    # 正式签零增：qc_tag_formal 中该键一行都不能留（事务整笔回滚）
    assert table_count("qc_tag_formal", "pre_key=?", [KEY_FAIL]) == 0
    assert table_count("qc_tag_formal") == 0

    # 读集合仍预挂
    st = cut_read.cut_status()
    assert st["active_track"] == cut_read.TRACK_PRE
    assert st["cut_complete"] is False
    assert st["false_green"] is False

    rows = tags_svc.list_items(200)
    assert any(r["tag_no"] == KEY_FAIL and r["id"] == pre_id for r in rows)

    # 预挂未降只读
    pre_after = tags_svc.get_pre_by_key(KEY_FAIL)
    assert int(pre_after["read_only"]) == 0
    assert pre_after["status"] == "预挂"

    # 审计里无切读痕（cut_read 与 cut_id 都不得落库）
    assert audit_rows(action="cut_read") == []
    cut_audit_like = [
        r for r in audit_rows()
        if "cut_read" in str(r.get("action") or "") and KEY_FAIL in str(r.get("detail") or "")
    ]
    assert cut_audit_like == []

    # 拒因在标签详情（独立补偿事务持久化，不受回滚影响）
    detail = tags_svc.get_tag_detail(pre_id)
    assert detail["track"] == "pre"
    assert detail["refuse_reason"]
    assert "切读" in detail["refuse_reason"]
    pre_direct = tags_svc.get_pre_by_key(KEY_FAIL)
    assert pre_direct["refuse_reason"] and "切读" in pre_direct["refuse_reason"]

    # 旁路账册留下 refused/rolled_back 记录与拒因
    from db import connect

    with connect() as conn:
        led = conn.execute(
            "SELECT * FROM tag_promo_ledger WHERE pre_key=?", (KEY_FAIL,)
        ).fetchone()
    assert led is not None
    assert dict(led)["state"] in {"refused", "rolled_back"}
    assert dict(led)["reason"] and "切读" in dict(led)["reason"]

    # 故障解除后重试：成功且全库只一路
    monkeypatch.undo()
    result = tags_svc.promote_to_formal(KEY_FAIL, actor="dispatcher", mode="A")
    assert result["ok"] is True
    assert table_count("qc_tag_formal", "pre_key=?", [KEY_FAIL]) == 1
    assert len(audit_rows(action="cut_read")) == 1
    rec = cut_read.reconcile()
    assert rec["ok"] is True, rec["problems"]


# ---------------------------------------------------------------------------
# 3. HTTP 层：公检标签页点升正，失败拒因进标签详情接口
# ---------------------------------------------------------------------------

def test_a04_http_promote_failure_reason_in_tag_detail(hang_pre_tag, monkeypatch):
    pre = hang_pre_tag(tag_no=KEY_HTTP, reel_no="SR08-REEL-A4")
    token = _login("dispatcher")

    def _faulty_switch(conn, **kwargs):
        raise cut_read.CutSwitchFailed("南浔切读注入失败：HTTP 升正切读中断")

    monkeypatch.setattr(cut_read, "perform_cut_switch", _faulty_switch)

    st, body, ct, _sc, _dc, _redir = _post_handle(
        f"/api/tags/{pre['id']}/promote", {}, token=token
    )
    assert st in (400, 409), body
    payload = json.loads(body.decode("utf-8"))
    assert "切读" in payload["error"]

    # 标签详情接口携带拒因（前端标签详情/行内拒因可渲染）
    st2, body2, _ct2, *_ = _get_handle(f"/api/tags/{pre['id']}", token=token)
    assert st2 == 200, body2
    detail = json.loads(body2.decode("utf-8"))["item"]
    assert detail["refuse_reason"] and "切读" in detail["refuse_reason"]

    # 切读状态仍是预挂
    st3, body3, _ct3, *_ = _get_handle("/api/tags/cut-status", token=token)
    assert st3 == 200
    cut = json.loads(body3.decode("utf-8"))
    assert cut["active_track"] == "pre"
    assert cut["cut_complete"] is False

    # 正式签零增
    assert table_count("qc_tag_formal", "pre_key=?", [KEY_HTTP]) == 0


def test_a05_observer_role_cannot_promote(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_OBS, reel_no="SR08-REEL-A5")
    token = _login("observer")

    st, body, _ct, *_ = _post_handle(
        f"/api/tags/{pre['id']}/promote", {}, token=token
    )
    assert st == 403
    payload = json.loads(body.decode("utf-8"))
    assert "只读" in payload["error"]

    # 数据未被改动
    assert table_count("qc_tag_formal") == 0
    assert tags_svc.get_pre_by_key(KEY_OBS)["read_only"] == 0
