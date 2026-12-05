#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SR08 · 五页主链走查脚本（南浔现场验收）。

顺序（题目指定）：
    公检标签(tags) → 小籰成绞(reels) → 捻接台(splices)
    → 纤度检定(deniers) → 煮茧锅次(cooks)

脚本先经各工序 API 造一条带南浔键的完整链（鲜茧→煮茧→索绪→纤度→落绪→
捻接→小籰→公检标签），然后在公检标签页执行“升正”，校验切读前后账实对账，
再逐页打开 HTML 与数据接口，确认小籰页/联读门闩已改读正式集合、其余四页数据可见。

用法：
    python scripts/sr08_five_pages_flow.py --base-url http://127.0.0.1:14007 \
        [--report-out /tmp/sr08-five-pages-report.json]
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Client:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.token: str | None = None

    def request(self, method: str, path: str, body: dict | None = None,
                 raw: bool = False):
        url = self.base + path
        data = None
        headers = {"Accept": "application/json"}
        if self.token:
            headers["X-Silkreel-Token"] = self.token
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                text = resp.read().decode("utf-8", errors="replace")
                status = resp.status
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", errors="replace")
            status = e.code
        if raw:
            return status, text
        try:
            return status, json.loads(text) if text else {}
        except Exception:
            return status, {"_raw": text}

    def login(self) -> bool:
        st, resp = self.request("POST", "/api/login",
                                {"username": "dispatcher", "password": "silkreel"})
        if st == 200 and resp.get("token"):
            self.token = resp["token"]
            return True
        return False

    def must(self, step: str, cond: bool, detail: str = "") -> None:
        self.steps.append({"step": step, "ok": bool(cond), "detail": detail[:500]})
        mark = "PASS" if cond else "FAIL"
        print(f"  [{mark}] {step}" + (f" — {detail[:160]}" if detail and not cond else ""))
        if not cond:
            self.failed += 1

    def steps_init(self) -> None:
        self.steps: list[dict] = []
        self.failed = 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SR08 五页主链走查")
    ap.add_argument("--base-url", default=__import__("os").environ.get(
        "SR_BASE_URL", "http://127.0.0.1:14000"))
    ap.add_argument("--report-out", default=None)
    args = ap.parse_args(argv)

    run = str(int(time.time()))
    k = {
        "intake": f"INTA-NX-{run}",
        "cook": f"COOK-NX-{run}",
        "brush": f"BRUS-NX-{run}",
        "denier": f"DENI-NX-{run}",
        "drop": f"DROP-NX-{run}",
        "splice": f"SPLI-NX-{run}",
        "reel": f"REEL-NX-{run}",
        "tag": f"TAG-NX-{run}",
    }

    c = Client(args.base_url)
    c.steps_init()
    print(f"南浔五页流程 · base={args.base_url} · run={run}")

    if not c.login():
        print("登录失败（dispatcher/silkreel），服务是否已启动？")
        return 2
    c.must("登录 dispatcher", True)

    # ---- 0. 造完整主链数据（API 写口） ----
    chain = [
        ("cocoons", {"intake_no": k["intake"], "yard": "南浔茧场", "kg": 126.8, "status": "已完成", "note": "五页流程-鲜茧"}),
        ("cooks", {"cook_no": k["cook"], "intake_no": k["intake"], "pot_c": 92.5, "status": "已完成", "note": "五页流程-煮茧"}),
        ("brushings", {"brush_no": k["brush"], "cook_no": k["cook"], "ends_n": 8.0, "status": "已完成", "note": "五页流程-索绪"}),
        ("deniers", {"denier_no": k["denier"], "brush_no": k["brush"], "denier": 22.4, "status": "已完成", "note": "五页流程-纤度"}),
        ("drops", {"drop_no": k["drop"], "brush_no": k["brush"], "breaks_n": 2.0, "status": "已完成", "note": "五页流程-落绪"}),
        ("splices", {"splice_no": k["splice"], "brush_no": k["brush"], "joints": 3.0, "status": "已完成", "note": "五页流程-捻接"}),
        ("reels", {"reel_no": k["reel"], "brush_no": k["brush"], "hank_m": 178.6, "status": "已完成", "note": "五页流程-小籰"}),
        ("tags", {"tag_no": k["tag"], "reel_no": k["reel"], "tag_code": k["tag"], "status": "预挂", "note": "五页流程-南浔升正"}),
    ]
    for slug, payload in chain:
        st, resp = c.request("POST", f"/api/{slug}", payload)
        c.must(f"造链 {slug} {payload[list(payload)[0]]}", st == 200 and bool(resp.get("item")),
               f"HTTP {st} {resp.get('error', '')}")

    # ---- 切读前账实对账 ----
    st, before_rec = c.request("GET", "/api/tags/reconcile")
    c.must("切读前对账接口 200", st == 200, f"HTTP {st}")
    c.must("切读前账实相符", bool(before_rec.get("ok")), str(before_rec.get("problems")))
    st, before_cut = c.request("GET", "/api/tags/cut-status")
    c.must("切读前活读预挂", before_cut.get("active_track") == "pre"
           and before_cut.get("cut_complete") is False, json.dumps(before_cut, ensure_ascii=False)[:300])

    # ---- 第 1 页：公检标签 → 点升正 ----
    st, html = c.request("GET", "/tags.html", raw=True)
    c.must("公检标签页 HTML", st == 200 and "公检标签" in html and "升正" in html, f"HTTP {st}")

    st, tags_resp = c.request("GET", "/api/tags")
    pre_rows = tags_resp.get("items", [])
    pre_row = next((r for r in pre_rows if r.get("tag_no") == k["tag"]), None)
    c.must("公检标签列表见预挂签", pre_row is not None and "shadow" not in pre_row,
           f"键 {k['tag']} 未在活跃预挂集合")
    pre_id = pre_row["id"] if pre_row else None
    if pre_id is None:
        # 读轨是库级单指针：同一数据目录一旦完成切读就停在 formal，
        # 本脚本是“切读前→切读”的一次性走查，必须对全新数据目录运行。
        print("致命：活跃读集合中找不到本次预挂签。若该数据目录已完成过切读"
              "（cut-status.active_track=formal），请用全新 SILKREEL_DATA 重启服务后重跑本脚本。")
        report = {"script": "sr08_five_pages_flow", "five_pages_verified": False,
                  "fatal": "active track already formal; require fresh data dir",
                  "base_url": args.base_url, "run": run, "keys": k, "steps": c.steps}
        if args.report_out:
            Path(args.report_out).write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return 2

    st, promote = c.request("POST", f"/api/tags/{pre_id}/promote", {"mode": "A"})
    c.must("公检页点升正成功(甲路原子切读)", st == 200 and promote.get("ok") is True
           and promote.get("result", {}).get("cut_id"), f"HTTP {st} {promote.get('error','')}")

    st, after_cut = c.request("GET", "/api/tags/cut-status")
    c.must("升正后读轨切正式集合", after_cut.get("active_track") == "formal"
           and after_cut.get("cut_complete") is True and after_cut.get("false_green") is False,
           json.dumps(after_cut, ensure_ascii=False)[:300])

    st, after_rec = c.request("GET", "/api/tags/reconcile")
    c.must("切读后账实对账平", bool(after_rec.get("ok")), str(after_rec.get("problems")))

    st, tags_after = c.request("GET", "/api/tags")
    formal_row = next((r for r in tags_after.get("items", []) if r.get("tag_no") == k["tag"]), None)
    c.must("标签接口改读正式签(shadow=0)", formal_row is not None
           and int(formal_row.get("shadow", -1)) == 0 and formal_row.get("status") == "正式",
           json.dumps(formal_row, ensure_ascii=False)[:300])

    if formal_row:
        st, detail = c.request("GET", f"/api/tags/{formal_row['id']}")
        c.must("正式标签详情含切读状态", st == 200 and detail.get("item", {}).get("track") == "formal"
               and detail["item"]["cut"]["cut_complete"] is True, f"HTTP {st}")

    # 重复升正只一路（HTTP 双请求的串行等价检查）
    st, dup = c.request("POST", f"/api/tags/{pre_id}/promote", {"mode": "A"})
    c.must("重复升正被拒(409)且只一路", st == 409 and "已升正" in dup.get("error", ""),
           f"HTTP {st} {dup.get('error','')}")

    # ---- 第 2 页：小籰成绞 ----
    st, html = c.request("GET", "/reels.html", raw=True)
    c.must("小籰成绞页 HTML", st == 200 and "小籰成绞" in html and "cut-track" in html, f"HTTP {st}")
    st, reels = c.request("GET", "/api/reels")
    c.must("小籰页数据含本次籰号", any(r.get("reel_no") == k["reel"] for r in reels.get("items", [])),
           f"HTTP {st}")
    st, snap = c.request("GET", f"/api/gate/snapshot?ref={k['tag']}")
    c.must("联读快照 tag_cut 已切正式", snap.get("tag_cut", {}).get("cut_complete") is True
           and snap.get("tag_cut", {}).get("active_track") == "formal",
           json.dumps(snap.get("tag_cut"), ensure_ascii=False)[:300])
    tag_pack = snap.get("pages", {}).get("tags", [])
    pack_row = next((r for r in tag_pack if r.get("tag_no") == k["tag"]), None)
    c.must("小籰联读 tags 包改读正式集合", pack_row is not None and int(pack_row.get("shadow", -1)) == 0,
           "tags 包未含正式签")
    cut_check = next((c for c in snap.get("readiness", {}).get("checks", [])
                      if c.get("title") == "tags_cut"), None)
    c.must("门闩 tags_cut 检查转绿", cut_check is not None and cut_check.get("ok") is True,
           json.dumps(cut_check, ensure_ascii=False)[:200])
    st, rsum = c.request("GET", "/api/reels/summary")
    c.must("小籰汇总接口 200", st == 200 and "total" in rsum, f"HTTP {st}")

    # ---- 第 3 页：捻接台 ----
    st, html = c.request("GET", "/splices.html", raw=True)
    c.must("捻接台页 HTML", st == 200 and "捻接台" in html, f"HTTP {st}")
    st, splices = c.request("GET", "/api/splices")
    c.must("捻接台数据含本次捻接", any(r.get("splice_no") == k["splice"] for r in splices.get("items", [])),
           f"HTTP {st}")

    # ---- 第 4 页：纤度检定 ----
    st, html = c.request("GET", "/deniers.html", raw=True)
    c.must("纤度检定页 HTML", st == 200 and "纤度检定" in html, f"HTTP {st}")
    st, deniers = c.request("GET", "/api/deniers")
    c.must("纤度检定数据含本次纤度", any(r.get("denier_no") == k["denier"] for r in deniers.get("items", [])),
           f"HTTP {st}")

    # ---- 第 5 页：煮茧锅次 ----
    st, html = c.request("GET", "/cooks.html", raw=True)
    c.must("煮茧锅次页 HTML", st == 200 and "煮茧锅次" in html, f"HTTP {st}")
    st, cooks = c.request("GET", "/api/cooks")
    c.must("煮茧锅次数据含本次锅次", any(r.get("cook_no") == k["cook"] for r in cooks.get("items", [])),
           f"HTTP {st}")

    # 静态资源（页面脚本）可达
    st, js = c.request("GET", "/static/js/pages/tags.js", raw=True)
    c.must("tags.js 静态资源可达", st == 200 and "promote" in js, f"HTTP {st}")

    verified = c.failed == 0
    report = {
        "script": "sr08_five_pages_flow",
        "five_pages_verified": verified,
        "base_url": args.base_url,
        "run": run,
        "keys": k,
        "failed": c.failed,
        "steps": c.steps,
        "before_reconcile": before_rec,
        "after_reconcile": after_rec,
        "after_cut_status": after_cut,
    }
    if args.report_out:
        out = Path(args.report_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"报告已写入 {out}")
    print("-" * 68)
    print(json.dumps({"five_pages_verified": verified, "failed": c.failed, "run": run},
                     ensure_ascii=False))
    return 0 if verified else 1


if __name__ == "__main__":
    raise SystemExit(main())
