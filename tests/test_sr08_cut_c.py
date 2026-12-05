# -*- coding: utf-8 -*-
"""SR08 切口 · 丙路验收：同预挂键双升正的并发争用。

题目要求：
    争用失败测同预挂键双升正；双升正只一路。
    南浔切读并发双请求脚本。切读前后账实对账。

钉死不变量：
    1. 两个并发升正请求（服务级线程 + HTTP 级线程）针对同一预挂键：
       恰好一路成功，另一路被拒（DuplicatePromotion / HTTP 409）；
    2. 正式集合该键只有一行活正式签、账册只有一条、cut_read 审计只有一条；
    3. 串行重复升正同样被拒且不留第二条切读痕；
    4. 南浔并发双请求脚本（scripts/sr08_nanxun_concurrency.py）以子进程
       真实运行并自证 verified=true，禁止跳过。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from conftest import audit_rows, table_count
from services import cut_read, tags_svc

REPO_ROOT = Path(__file__).resolve().parents[1]
NANXUN_SCRIPT = REPO_ROOT / "scripts" / "sr08_nanxun_concurrency.py"

KEY_RACE = "SR08-C-RACE-01"
KEY_HTTP = "SR08-C-HTTP-01"
KEY_SEQ = "SR08-C-SEQ-01"


def _race_two_promotes(key: str, pre_id: int | None = None, via_http: bool = False):
    """并发发起两路升正，返回 [(kind, payload), ...]，顺序与提交一致。"""
    barrier = threading.Barrier(2)
    outcomes: list[tuple] = []
    lock = threading.Lock()

    def worker(idx: int):
        barrier.wait()
        try:
            if via_http:
                from http_core import handle
                from auth import login

                token = login("dispatcher", "silkreel")
                path = f"/api/tags/{pre_id}/promote"
                st, body, _ct, *_ = handle(
                    "POST", path, {}, {"silkreel_session": token}, {}
                )
                with lock:
                    outcomes.append(("http", st, json.loads(body.decode("utf-8"))))
            else:
                res = tags_svc.promote_to_formal(key, actor="dispatcher", mode="A")
                with lock:
                    outcomes.append(("ok", res))
        except Exception as e:  # 并发失败者必须是领域拒绝，不得是数据损坏
            with lock:
                outcomes.append(("err", type(e).__name__, str(e)))

    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(worker, i) for i in range(2)]
        for f in futs:
            f.result(timeout=60)
    return outcomes


def _assert_single_path(key: str):
    """双升正后“只一路”的库内铁证。"""
    assert table_count("qc_tag_formal", "pre_key=? AND shadow=0", [key]) == 1
    assert table_count("tag_promo_ledger", "pre_key=?", [key]) == 1
    cuts = [a for a in audit_rows(action="cut_read") if key in str(a.get("detail") or "")]
    assert len(cuts) == 1
    st = cut_read.cut_status()
    assert st["active_track"] == cut_read.TRACK_FORMAL
    assert st["cut_complete"] is True
    rec = cut_read.reconcile()
    assert rec["ok"] is True, rec["problems"]


# ---------------------------------------------------------------------------
# 1. 服务级并发：同预挂键双升正
# ---------------------------------------------------------------------------

def test_c01_concurrent_same_key_double_promote_only_one_path(hang_pre_tag):
    hang_pre_tag(tag_no=KEY_RACE, reel_no="SR08-REEL-C1")

    outcomes = _race_two_promotes(KEY_RACE)
    assert len(outcomes) == 2

    oks = [o for o in outcomes if o[0] == "ok"]
    errs = [o for o in outcomes if o[0] == "err"]
    assert len(oks) == 1, outcomes
    assert len(errs) == 1, outcomes
    assert errs[0][1] == "DuplicatePromotion"
    assert KEY_RACE in errs[0][2] or "已升正" in errs[0][2] or "只一路" in errs[0][2]

    _assert_single_path(KEY_RACE)


# ---------------------------------------------------------------------------
# 2. HTTP 级并发：两个双请求打 /api/tags/{id}/promote
# ---------------------------------------------------------------------------

def test_c02_http_dual_request_same_key_only_one_wins(hang_pre_tag):
    pre = hang_pre_tag(tag_no=KEY_HTTP, reel_no="SR08-REEL-C2")

    outcomes = _race_two_promotes(KEY_HTTP, pre_id=pre["id"], via_http=True)
    assert len(outcomes) == 2

    statuses = sorted(o[1] for o in outcomes if o[0] == "http")
    assert statuses == [200, 409], outcomes
    ok_resp = [o for o in outcomes if o[0] == "http" and o[1] == 200][0][2]
    assert ok_resp["result"]["ok"] is True
    refuse = [o for o in outcomes if o[0] == "http" and o[1] == 409][0][2]
    assert "已升正" in refuse["error"] or "只一路" in refuse["error"] or "重复" in refuse["error"]

    _assert_single_path(KEY_HTTP)


# ---------------------------------------------------------------------------
# 3. 串行重复升正同样只一路
# ---------------------------------------------------------------------------

def test_c03_sequential_duplicate_promote_refused(hang_pre_tag):
    hang_pre_tag(tag_no=KEY_SEQ, reel_no="SR08-REEL-C3")

    first = tags_svc.promote_to_formal(KEY_SEQ, actor="dispatcher", mode="A")
    assert first["ok"] is True

    with pytest.raises(cut_read.DuplicatePromotion):
        tags_svc.promote_to_formal(KEY_SEQ, actor="dispatcher", mode="A")

    # 乙路入口对已提交键也拒绝
    with pytest.raises(cut_read.DuplicatePromotion):
        tags_svc.open_shadow_intent(KEY_SEQ, actor="dispatcher")

    _assert_single_path(KEY_SEQ)


# ---------------------------------------------------------------------------
# 4. 南浔切读并发双请求脚本（真实子进程，含切读前后账实对账）
# ---------------------------------------------------------------------------

def test_c04_nanxun_concurrency_script_runs_and_self_verifies(tmp_path):
    assert NANXUN_SCRIPT.is_file(), f"缺少南浔并发脚本: {NANXUN_SCRIPT}"

    data_dir = tmp_path / "nanxun-data"
    data_dir.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env["SILKREEL_DATA"] = str(data_dir)
    env["PYTHONPATH"] = str(REPO_ROOT / "backend") + os.pathsep + env.get("PYTHONPATH", "")

    proc = subprocess.run(
        [sys.executable, str(NANXUN_SCRIPT), "--inproc",
         "--data-dir", str(data_dir), "--key", "SR08-NANXUN-RACE"],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, f"脚本失败:\nSTDOUT={proc.stdout}\nSTDERR={proc.stderr}"

    # 脚本最后一行输出 JSON 报告
    report_line = [ln for ln in proc.stdout.splitlines() if ln.strip().startswith("{")]
    assert report_line, proc.stdout
    report = json.loads(report_line[-1])
    assert report["verified"] is True, report
    assert report["key"] == "SR08-NANXUN-RACE"
    assert report["http_statuses"] == sorted([200, 409])
    assert report["formal_live_for_key"] == 1
    assert report["cut_read_audits_for_key"] == 1
    assert report["ledger_rows_for_key"] == 1
    assert report["reconcile_ok"] is True

    # 脚本运行后库内事实与报告一致（账实对账）
    env2 = dict(env)
    check = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r);"
         "from services import cut_read;"
         "s=cut_read.cut_status(); r=cut_read.reconcile();"
         "print(s['active_track'], r['ok'])" % str(REPO_ROOT / "backend")],
        env=env2, capture_output=True, text=True, timeout=60,
    )
    assert check.returncode == 0, check.stderr
    assert check.stdout.strip().endswith("True")
    assert check.stdout.strip().startswith("formal")
