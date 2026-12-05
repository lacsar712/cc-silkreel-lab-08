#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""南浔切读并发双请求脚本（SR08 · 同预挂键双升正争用）。

两种运行方式：

1) 进程内双请求（CI / pytest 子进程自验，无需起服务）：
   python scripts/sr08_nanxun_concurrency.py --inproc \
       --data-dir /tmp/sr08-nanxun-data --key SR08-NANXUN-RACE

2) 真实 HTTP 双请求（对已启动的缫丝茧检台服务）：
   python scripts/sr08_nanxun_concurrency.py --base-url http://127.0.0.1:14007 \
       --data-dir /tmp/sr08-run-data --key SR08-NANXUN-$(date +%s)

验收事实（脚本末尾输出一行 JSON，verified=true 表示“双升正只一路”）：
   - 两个并发请求状态码恰为 [200, 409]；
   - 同预挂键正式活行 = 1、账册行 = 1、cut_read 切读审计 = 1；
   - cut_read.reconcile() 账实对账 ok=true。
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))


def _json_request(method: str, url: str, token: str | None = None,
                  body: dict | None = None, timeout: float = 30.0):
    data = None
    headers = {"Content-Type": "application/json; charset=utf-8"}
    if token:
        headers["X-Silkreel-Token"] = token
    if body is not None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8")
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"error": raw}
        return e.code, payload


def _db_facts(data_dir: Path, key: str) -> dict:
    db_path = data_dir / "silkreel.sqlite3"
    if not db_path.is_file():
        return {"formal_live_for_key": None, "ledger_rows_for_key": None,
                "cut_read_audits_for_key": None, "reconcile_ok": None}
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        formal = conn.execute(
            "SELECT COUNT(*) AS c FROM qc_tag_formal WHERE pre_key=? AND shadow=0",
            (key,),
        ).fetchone()["c"]
        ledger = conn.execute(
            "SELECT COUNT(*) AS c FROM tag_promo_ledger WHERE pre_key=?", (key,)
        ).fetchone()["c"]
        cuts = conn.execute(
            "SELECT COUNT(*) AS c FROM audit_log WHERE action='cut_read' "
            "AND detail LIKE ?", (f"%{key}%",)
        ).fetchone()["c"]
        track = conn.execute(
            "SELECT active_track FROM tag_cut_registry WHERE scope='qc_tag'"
        ).fetchone()
    finally:
        conn.close()

    # 账实对账走后端模块（与测试同一实现）
    os.environ["SILKREEL_DATA"] = str(data_dir)
    import db as _db

    _db.DATA = data_dir
    _db.DB_PATH = db_path
    from services import cut_read

    rec = cut_read.reconcile()
    return {
        "formal_live_for_key": int(formal),
        "ledger_rows_for_key": int(ledger),
        "cut_read_audits_for_key": int(cuts),
        "active_track": track["active_track"] if track else "pre",
        "reconcile_ok": bool(rec["ok"]),
        "reconcile_problems": rec["problems"],
    }


def _verify_report(key: str, statuses: list[int], facts: dict,
                   extra: dict | None = None) -> dict:
    expected_statuses = sorted([200, 409])
    verified = (
        sorted(statuses) == expected_statuses
        and facts.get("formal_live_for_key") == 1
        and facts.get("ledger_rows_for_key") == 1
        and facts.get("cut_read_audits_for_key") == 1
        and facts.get("reconcile_ok") is True
    )
    report = {
        "script": "sr08_nanxun_concurrency",
        "title": "南浔切读并发双请求",
        "key": key,
        "http_statuses": sorted(statuses),
        "verified": bool(verified),
        **facts,
    }
    if extra:
        report.update(extra)
    return report


# ---------------------------------------------------------------------------
# 模式一：进程内双请求（直接走 http_core.handle，等价于两个 HTTP 请求）
# ---------------------------------------------------------------------------

def run_inproc(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir).resolve()
    data_dir.mkdir(parents=True, exist_ok=True)
    os.environ["SILKREEL_DATA"] = str(data_dir)
    os.environ.setdefault("LAB_FRONTEND", str(ROOT / "frontend"))

    import db as db_mod

    db_mod.DATA = data_dir
    db_mod.DB_PATH = data_dir / "silkreel.sqlite3"

    import http_core  # noqa: E402

    http_core.boot()

    from auth import login  # noqa: E402
    from services import tags_svc  # noqa: E402

    key = args.key
    reel_no = args.reel_no or f"SR08-NANXUN-REEL-{int(time.time()) % 100000}"
    pre = tags_svc.create_item(
        {
            "tag_no": key,
            "reel_no": reel_no,
            "tag_code": key,
            "status": "预挂",
            "note": "南浔切读并发双请求夹具（挂签未切读）",
        },
        actor="nanxun",
    )
    token = login("dispatcher", "silkreel")
    if not token:
        print(json.dumps({"verified": False, "error": "dispatcher 登录失败"},
                         ensure_ascii=False))
        return 2

    barrier = threading.Barrier(2)
    outcomes: list[dict] = []
    lock = threading.Lock()

    def call(idx: int) -> None:
        barrier.wait()  # 两路尽量同一刻发出
        t0 = time.time()
        st, body, _ct, _sc, _dc, _redir = http_core.handle(
            "POST", f"/api/tags/{pre['id']}/promote",
            {"mode": "A"}, {"silkreel_session": token}, {},
        )
        ms = round((time.time() - t0) * 1000, 1)
        try:
            payload = json.loads(body.decode("utf-8")) if body else {}
        except Exception:
            payload = {"raw": body.decode("utf-8", errors="replace") if body else ""}
        with lock:
            outcomes.append({"idx": idx, "status": st, "ms": ms, "body": payload})

    threads = [threading.Thread(target=call, args=(i,), name=f"nanxun-req-{i}")
               for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)

    statuses = [o["status"] for o in outcomes]
    facts = _db_facts(data_dir, key)
    report = _verify_report(key, statuses, facts, {
        "mode": "inproc",
        "requests": outcomes,
        "pre_id": pre["id"],
    })
    print("南浔切读并发双请求结果：")
    for o in outcomes:
        print(f"  请求{o['idx']}: HTTP {o['status']}  {o['ms']}ms  "
              f"{o['body'].get('error') or o['body'].get('ok') or ''}")
    print(f"  对账: 正式活行={facts['formal_live_for_key']} "
          f"账册={facts['ledger_rows_for_key']} "
          f"cut_read审计={facts['cut_read_audits_for_key']} "
          f"对账ok={facts['reconcile_ok']}")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["verified"] else 1


# ---------------------------------------------------------------------------
# 模式二：真实 HTTP 双请求（urllib + 线程）
# ---------------------------------------------------------------------------

def run_http(args: argparse.Namespace) -> int:
    base = args.base_url.rstrip("/")
    key = args.key or f"SR08-NANXUN-HTTP-{int(time.time())}"
    reel_no = args.reel_no or f"SR08-NANXUN-REEL-HTTP-{int(time.time()) % 100000}"

    st, login_resp = _json_request(
        "POST", f"{base}/api/login",
        body={"username": "dispatcher", "password": "silkreel"},
    )
    if st != 200 or not login_resp.get("token"):
        print(json.dumps({"verified": False, "error": f"登录失败 HTTP {st}",
                          "resp": login_resp}, ensure_ascii=False))
        return 2
    token = login_resp["token"]

    st, created = _json_request(
        "POST", f"{base}/api/tags", token=token,
        body={"tag_no": key, "reel_no": reel_no, "tag_code": key,
              "status": "预挂", "note": "南浔真实HTTP并发双请求"},
    )
    if st not in (200, 201) or not created.get("item"):
        print(json.dumps({"verified": False, "error": f"挂签失败 HTTP {st}",
                          "resp": created}, ensure_ascii=False))
        return 2
    pre_id = created["item"]["id"]

    barrier = threading.Barrier(2)
    outcomes: list[dict] = []
    lock = threading.Lock()

    def call(idx: int) -> None:
        barrier.wait()
        t0 = time.time()
        st_code, payload = _json_request(
            "POST", f"{base}/api/tags/{pre_id}/promote", token=token,
            body={"mode": "A"},
        )
        ms = round((time.time() - t0) * 1000, 1)
        with lock:
            outcomes.append({"idx": idx, "status": st_code, "ms": ms, "body": payload})

    threads = [threading.Thread(target=call, args=(i,), name=f"nanxun-http-{i}")
               for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=120)

    statuses = [o["status"] for o in outcomes]

    # HTTP 侧切读状态与对账接口
    cut_st, cut = _json_request("GET", f"{base}/api/tags/cut-status", token=token)
    rec_st, rec = _json_request("GET", f"{base}/api/tags/reconcile", token=token)

    facts: dict = {}
    if args.data_dir:
        facts = _db_facts(Path(args.data_dir).resolve(), key)
    else:
        facts = {
            "formal_live_for_key": None,
            "ledger_rows_for_key": None,
            "cut_read_audits_for_key": None,
            "reconcile_ok": bool(rec.get("ok")),
            "reconcile_problems": rec.get("problems"),
            "active_track": cut.get("active_track"),
        }

    report = _verify_report(key, statuses, facts, {
        "mode": "http", "base_url": base, "pre_id": pre_id,
        "http_cut_status": cut if cut_st == 200 else None,
        "http_reconcile": rec if rec_st == 200 else None,
        "requests": outcomes,
    })
    # HTTP 模式下若没有直连库，状态码 + 接口对账已足够自证
    if not args.data_dir:
        report["verified"] = (
            sorted(statuses) == sorted([200, 409]) and bool(rec.get("ok"))
            and cut.get("cut_complete") is True
        )

    print("南浔切读并发双请求（HTTP）结果：")
    for o in outcomes:
        print(f"  请求{o['idx']}: HTTP {o['status']}  {o['ms']}ms  "
              f"{o['body'].get('error') or o['body'].get('ok') or ''}")
    print(f"  切读状态: track={cut.get('active_track')} "
          f"complete={cut.get('cut_complete')} false_green={cut.get('false_green')}")
    print(f"  对账接口 ok={rec.get('ok')} problems={rec.get('problems')}")
    print(json.dumps(report, ensure_ascii=False))
    return 0 if report["verified"] else 1


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="南浔切读并发双请求脚本（SR08）")
    ap.add_argument("--inproc", action="store_true", help="进程内直接走 http_core")
    ap.add_argument("--base-url", default=None, help="真实服务地址，如 http://127.0.0.1:14007")
    ap.add_argument("--data-dir", default=None, help="数据目录（inproc 必填；HTTP 可选，用于库内对账）")
    ap.add_argument("--key", default=None, help="同预挂键（争用键）")
    ap.add_argument("--reel-no", default=None, help="籰号")
    args = ap.parse_args(argv)

    if args.inproc:
        if not args.data_dir:
            ap.error("--inproc 必须提供 --data-dir")
        args.key = args.key or "SR08-NANXUN-RACE"
        return run_inproc(args)
    if args.base_url:
        args.key = args.key or f"SR08-NANXUN-HTTP-{int(time.time())}"
        return run_http(args)
    ap.error("请指定 --inproc --data-dir ... 或 --base-url http://...")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
