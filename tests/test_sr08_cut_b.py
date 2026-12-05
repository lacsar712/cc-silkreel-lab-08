# -*- coding: utf-8 -*-
"""SR08 切口 · 乙路验收：旁路账册双写影子正式签，原子切读后改读正式集合。

乙路语义（题目原文）：
    升正意图进旁路账册双写两轨影子正式签，活读仍预挂，原子升正后改读正式集合。
    禁止预挂与正式并读可写。

失败测乙（题目点名）：
    reels 页把双轨并读当成已切齐套假绿。假绿守卫分属 tags_svc、reels_svc、
    reel_gate 三处；“半修只插正式行不改读轨”时本文件必须仍然红。

本文件钉死：
    1. 影子阶段：旁路账册 + qc_tag_formal(shadow=1) 双写成立，但活读仍只认预挂；
    2. 三个模块各自都能识别双轨/半修并拒绝“已切齐”的假绿结论；
    3. 半修形态（裸插正式行、不动读轨）被三处守卫同时捕获，账实对账判不平；
    4. 原子切读成功后影子转正、读轨切换、预挂只读、审计留痕、账实平；
    5. 切读故障时乙路不切换活读，影子留在旁路账册，拒因入详情，重试可成；
    6. 不存在“预挂+正式并读”的可写路径：写口只作用于当前活跃集合。
"""
from __future__ import annotations

import json

import pytest

from conftest import audit_rows, table_count
from services import cut_read, reel_gate, reels_svc, tags_svc

KEY_SHADOW = "SR08-B-SHADOW-01"
KEY_HALF = "SR08-B-HALF-01"
KEY_CUT = "SR08-B-CUT-01"
KEY_FAIL = "SR08-B-FAIL-01"
KEY_WRITE = "SR08-B-WRITE-01"


# ---------------------------------------------------------------------------
# 1. 乙路影子双写：意图入旁路账册，活读仍预挂
# ---------------------------------------------------------------------------

def test_b01_shadow_intent_dual_writes_but_live_read_stays_pre(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_SHADOW, reel_no="SR08-REEL-B1")

    r = tags_svc.open_shadow_intent(KEY_SHADOW, actor="dispatcher")
    assert r["ok"] is True
    assert r["mode"] == "B"
    assert r["track"] == "pre"  # 活读仍是预挂

    # 旁路账册：一条 intent/shadow 账
    from db import connect

    with connect() as conn:
        led = conn.execute(
            "SELECT * FROM tag_promo_ledger WHERE pre_key=?", (KEY_SHADOW,)
        ).fetchone()
        shadow = conn.execute(
            "SELECT * FROM qc_tag_formal WHERE pre_key=?", (KEY_SHADOW,)
        ).fetchone()
    assert led is not None
    assert dict(led)["mode"] == "B"
    assert dict(led)["state"] in {"intent", "shadow"}
    assert shadow is not None
    assert int(dict(shadow)["shadow"]) == 1  # 影子正式签
    assert dict(shadow)["ledger_id"] == dict(led)["id"]

    # 切读状态：未完成且识别出双轨假绿态势
    st = cut_read.cut_status()
    assert st["active_track"] == "pre"
    assert st["cut_complete"] is False
    assert KEY_SHADOW in st["shadow_keys"]
    assert KEY_SHADOW in st["dual_track_keys"]
    assert st["false_green"] is True

    # tags_svc 活读：只返回预挂集合，键只出现一次，绝不并读
    rows = tags_svc.list_items(500)
    same = [x for x in rows if x.get("tag_no") == KEY_SHADOW]
    assert len(same) == 1
    assert same[0]["id"] == pre["id"]
    assert "shadow" not in same[0]

    # 审计只有意图/影子痕，没有 cut_read 切读痕
    assert audit_rows(action="cut_read") == []
    intent_audits = [a for a in audit_rows() if "shadow" in str(a.get("action") or "")
                     or "intent" in str(a.get("action") or "")]
    assert intent_audits, "乙路升正意图必须留审计痕"


# ---------------------------------------------------------------------------
# 2. tags_svc 不得把双轨并读当成已切
# ---------------------------------------------------------------------------

def test_b02_tags_svc_guard_rejects_dual_track_false_green(hang_pre_tag):
    hang_pre_tag(tag_no=KEY_SHADOW, reel_no="SR08-REEL-B2")
    tags_svc.open_shadow_intent(KEY_SHADOW, actor="dispatcher")

    readiness = tags_svc.cut_readiness()
    assert readiness["cut_complete"] is False
    assert readiness["false_green"] is True
    assert readiness["ready"] is False

    with pytest.raises(cut_read.DualTrackFalseGreen):
        tags_svc.assert_single_active_track()

    # 显式并读守卫同样报错，且错误信息带键
    with pytest.raises(cut_read.DualTrackFalseGreen, match=KEY_SHADOW):
        cut_read.guard_no_dual_track()


# ---------------------------------------------------------------------------
# 3. reels_svc 假绿守卫（题目点名：reels 页不得把双轨并读当齐套）
# ---------------------------------------------------------------------------

def test_b03_reels_svc_does_not_fake_green_on_dual_track(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_SHADOW, reel_no="SR08-REEL-B3")
    tags_svc.open_shadow_intent(KEY_SHADOW, actor="dispatcher")

    # 小籰页为该籰联读标签：活读拿到的是预挂签，不是影子
    linked = reels_svc.linked_tags("SR08-REEL-B3")
    assert len(linked) == 1
    assert linked[0]["tag_no"] == KEY_SHADOW
    assert linked[0]["track"] == "pre"
    assert linked[0]["id"] == pre["id"]

    readiness = reels_svc.reel_tag_readiness("SR08-REEL-B3")
    assert readiness["ready"] is False
    assert readiness["cut_complete"] is False
    assert readiness["false_green"] is True
    assert readiness["active_track"] == "pre"

    with pytest.raises(cut_read.DualTrackFalseGreen):
        reels_svc.assert_tag_cut_complete("SR08-REEL-B3")

    bundle = reels_svc.page_bundle()
    assert bundle["tag_cut"]["cut_complete"] is False
    assert bundle["tag_cut"]["false_green"] is True


# ---------------------------------------------------------------------------
# 4. reel_gate 联读门闩：快照 tags 包走活轨，tags_cut 检查不得假绿，triage 列阻断
# ---------------------------------------------------------------------------

def test_b04_reel_gate_snapshot_and_triage_flag_dual_track(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_SHADOW, reel_no="SR08-REEL-B4")
    tags_svc.open_shadow_intent(KEY_SHADOW, actor="dispatcher")

    snap = reel_gate.snapshot()
    # 快照自带切读状态
    assert snap["tag_cut"]["active_track"] == "pre"
    assert snap["tag_cut"]["cut_complete"] is False
    assert snap["tag_cut"]["false_green"] is True

    # tags 包是活读预挂，不含影子正式行 id
    tag_pack = snap["pages"]["tags"]
    pack_keys = [r.get("tag_no") for r in tag_pack]
    assert KEY_SHADOW in pack_keys
    pack_row = [r for r in tag_pack if r.get("tag_no") == KEY_SHADOW][0]
    assert pack_row["id"] == pre["id"]
    assert "shadow" not in pack_row

    # 齐套检查里必须有独立的 tags_cut 门闩且为不通过
    cut_checks = [c for c in snap["readiness"]["checks"] if c.get("title") == "tags_cut"]
    assert len(cut_checks) == 1
    assert cut_checks[0]["ok"] is False
    assert ("双轨" in cut_checks[0]["detail"] or "未切" in cut_checks[0]["detail"])

    # 阻断队列必须出现切读假绿条目
    tri = reel_gate.triage()
    cut_items = [i for i in tri["items"] if i.get("kind") in {"切读假绿", "切读双轨"}]
    assert cut_items, tri["items"]
    assert any(KEY_SHADOW in str(i.get("text") or "") for i in cut_items)

    # 原子切读后：门闩转绿，tags 包改读正式
    done = tags_svc.commit_shadow_cut(KEY_SHADOW, actor="dispatcher")
    assert done["ok"] is True

    snap2 = reel_gate.snapshot()
    assert snap2["tag_cut"]["cut_complete"] is True
    assert snap2["tag_cut"]["false_green"] is False
    cut_checks2 = [c for c in snap2["readiness"]["checks"] if c.get("title") == "tags_cut"][0]
    assert cut_checks2["ok"] is True
    pack2 = snap2["pages"]["tags"]
    row2 = [r for r in pack2 if r.get("tag_no") == KEY_SHADOW][0]
    assert int(row2["shadow"]) == 0
    assert row2["pre_key"] == KEY_SHADOW

    tri2 = reel_gate.triage()
    assert not [i for i in tri2["items"] if i.get("kind") in {"切读假绿", "切读双轨"}]


# ---------------------------------------------------------------------------
# 5. 半修变异牙：只插正式行、不改读轨 —— 三模块必须仍红
# ---------------------------------------------------------------------------

def test_b05_half_fix_insert_formal_without_track_switch_is_still_red(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_HALF, reel_no="SR08-REEL-B5")

    # 模拟半修实现：直接往正式集合插一行（shadow=0 的“正式签”），
    # 但读轨注册表仍停在 pre，账册也没有对应升正记录。
    from db import connect, now_iso

    with connect() as conn:
        conn.execute(
            "INSERT INTO qc_tag_formal(tag_no,reel_no,tag_code,status,note,actor,"
            "pre_id,pre_key,shadow,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (KEY_HALF, "SR08-REEL-B5", KEY_HALF, "正式", "半修只插正式行",
             "half-fix", pre["id"], KEY_HALF, 0, now_iso(), now_iso()),
        )
        conn.commit()

    # --- cut_read / tags_svc：状态识别为半切假绿，活读不被污染 ---
    st = cut_read.cut_status()
    assert st["active_track"] == "pre"
    assert st["cut_complete"] is False
    assert KEY_HALF in st["half_cut_keys"]
    assert KEY_HALF in st["dual_track_keys"]
    assert st["false_green"] is True

    rows = tags_svc.list_items(500)
    half_live = [r for r in rows if r.get("tag_no") == KEY_HALF]
    assert len(half_live) == 1
    assert half_live[0]["id"] == pre["id"]  # 仍读预挂行
    assert "shadow" not in half_live[0]

    readiness = tags_svc.cut_readiness()
    assert readiness["ready"] is False
    with pytest.raises(cut_read.DualTrackFalseGreen):
        tags_svc.assert_single_active_track()

    # --- reels_svc：不得报齐套 ---
    rr = reels_svc.reel_tag_readiness("SR08-REEL-B5")
    assert rr["ready"] is False
    assert rr["false_green"] is True
    with pytest.raises(cut_read.DualTrackFalseGreen):
        reels_svc.assert_tag_cut_complete("SR08-REEL-B5")

    # --- reel_gate：快照门闩红、triage 列半修/双轨 ---
    snap = reel_gate.snapshot()
    cut_check = [c for c in snap["readiness"]["checks"] if c.get("title") == "tags_cut"][0]
    assert cut_check["ok"] is False
    tri = reel_gate.triage()
    assert [i for i in tri["items"] if "半修" in str(i.get("text") or "")
            or i.get("kind") in {"切读假绿", "切读双轨"}]

    # --- 账实对账判不平：正式行无账册/无切读 ---
    rec = cut_read.reconcile()
    assert rec["ok"] is False
    assert any(KEY_HALF in p for p in rec["problems"])


# ---------------------------------------------------------------------------
# 6. 乙路原子切读成功：影子转正、只读沉屉、审计与对账
# ---------------------------------------------------------------------------

def test_b06_shadow_atomic_cut_happy_path_reconciles(hang_pre_tag):
    hang_pre_tag(tag_no=KEY_CUT, reel_no="SR08-REEL-B6")
    intent = tags_svc.open_shadow_intent(KEY_CUT, actor="dispatcher")
    shadow_id = intent["shadow"]["id"]

    done = tags_svc.commit_shadow_cut(KEY_CUT, actor="dispatcher")
    assert done["ok"] is True
    assert done["formal"]["id"] == shadow_id  # 同一影子行原子转正，不新插
    assert int(done["formal"]["shadow"]) == 0

    st = cut_read.cut_status()
    assert st["active_track"] == "formal"
    assert st["cut_complete"] is True
    assert st["shadow_count"] == 0

    pre = tags_svc.get_pre_by_key(KEY_CUT)
    assert int(pre["read_only"]) == 1

    cuts = audit_rows(action="cut_read")
    assert len(cuts) == 1
    assert KEY_CUT in cuts[0]["detail"]

    rec = cut_read.reconcile()
    assert rec["ok"] is True, rec["problems"]
    assert rec["counts"]["committed_ledger"] == 1
    assert table_count("qc_tag_formal", "pre_key=? AND shadow=0", [KEY_CUT]) == 1

    # 重复提交切读幂等：只一路
    again = tags_svc.commit_shadow_cut(KEY_CUT, actor="dispatcher")
    assert again["ok"] is True
    assert len(audit_rows(action="cut_read")) == 1


# ---------------------------------------------------------------------------
# 7. 乙路切读故障：活读不切换，影子保留，拒因入详情，重试成功
# ---------------------------------------------------------------------------

def test_b07_shadow_cut_failure_keeps_live_pre_and_records_reason(hang_pre_tag, monkeypatch):
    pre = hang_pre_tag(tag_no=KEY_FAIL, reel_no="SR08-REEL-B7")
    tags_svc.open_shadow_intent(KEY_FAIL, actor="dispatcher")

    def _faulty_switch(conn, **kwargs):
        raise cut_read.CutSwitchFailed("南浔乙路原子切读注入失败")

    monkeypatch.setattr(cut_read, "perform_cut_switch", _faulty_switch)
    with pytest.raises(cut_read.PromoteRefused, match="切读"):
        tags_svc.commit_shadow_cut(KEY_FAIL, actor="dispatcher")

    # 活读仍预挂；影子行仍在（shadow=1），未被转正
    st = cut_read.cut_status()
    assert st["active_track"] == "pre"
    assert st["cut_complete"] is False
    assert table_count("qc_tag_formal", "pre_key=? AND shadow=1", [KEY_FAIL]) == 1
    assert table_count("qc_tag_formal", "pre_key=? AND shadow=0", [KEY_FAIL]) == 0
    assert int(tags_svc.get_pre_by_key(KEY_FAIL)["read_only"]) == 0
    assert audit_rows(action="cut_read") == []

    detail = tags_svc.get_tag_detail(pre["id"])
    assert detail["refuse_reason"] and "切读" in detail["refuse_reason"]

    monkeypatch.undo()
    done = tags_svc.commit_shadow_cut(KEY_FAIL, actor="dispatcher")
    assert done["ok"] is True
    assert table_count("qc_tag_formal", "pre_key=? AND shadow=0", [KEY_FAIL]) == 1
    assert cut_read.reconcile()["ok"] is True


# ---------------------------------------------------------------------------
# 8. 禁止预挂与正式并读可写：写口只作用于活跃集合
# ---------------------------------------------------------------------------

def test_b08_writes_route_to_active_track_only(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_WRITE, reel_no="SR08-REEL-B8")

    # 预挂轨活跃时：状态写落在 qc_tag
    updated = tags_svc.update_status(pre["id"], "已完成", actor="dispatcher")
    assert updated["status"] == "已完成"
    assert tags_svc.get_pre_by_key(KEY_WRITE)["status"] == "已完成"

    # 甲路切读成功后，活跃集合为正式
    res = tags_svc.promote_to_formal(KEY_WRITE, actor="dispatcher", mode="A")
    formal_id = res["formal"]["id"]

    # 对正式签写状态 -> 落在 qc_tag_formal
    u2 = tags_svc.update_status(formal_id, "已封", actor="dispatcher")
    assert u2["status"] == "已封"
    from db import connect

    with connect() as conn:
        frow = conn.execute("SELECT status FROM qc_tag_formal WHERE id=?", (formal_id,)).fetchone()
        prow = conn.execute("SELECT status FROM qc_tag WHERE id=?", (pre["id"],)).fetchone()
    assert frow["status"] == "已封"
    # 预挂屉不被这个写口改动（仍是切读前的 已完成，且只读）
    assert prow["status"] == "已完成"
    assert int(tags_svc.get_pre_by_key(KEY_WRITE)["read_only"]) == 1

    # 预挂屉专用写口面对只读屉 -> 明确拒绝，绝不跨轨并写
    with pytest.raises(ValueError, match="只读"):
        tags_svc.update_pre_drawer_status(pre["id"], "已签发", actor="dispatcher")

    # 预挂行状态在切读后保持切读前的值（没有被活跃写口顺带改写）
    assert tags_svc.get_pre_by_key(KEY_WRITE)["status"] == "已完成"

    # HTTP 列表永远只有活跃集合，不返回两轨合并
    from http_core import handle
    from auth import login

    token = login("dispatcher", "silkreel")
    st, body, *_ = handle("GET", "/api/tags", None, {"silkreel_session": token}, {})
    assert st == 200
    items = json.loads(body.decode("utf-8"))["items"]
    assert all("shadow" not in r or r.get("shadow") == 0 for r in items)
    assert sum(1 for r in items if r.get("tag_no") == KEY_WRITE) == 1
