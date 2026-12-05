#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SR08 切读前后账实对账脚本。

用法：
    python scripts/sr08_reconcile.py --data-dir /tmp/sr08-run-data [--json]

对账口径（services.cut_read.reconcile）：
    账 = tag_promo_ledger 旁路账册；
    实 = qc_tag 预挂屉 / qc_tag_formal 正式集合 / tag_cut_registry 读轨指针；
    校验已提交账册必有唯一活正式行、读轨已切 formal、预挂源行只读；
    无账册的正式活行（半修/孤儿）、同键多活行、账册停在 cutting 均判不平。
退出码：0 账实相符；1 存在不平项；2 用法/环境错误。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="SR08 切读前后账实对账")
    ap.add_argument("--data-dir", default=os.environ.get("SILKREEL_DATA"),
                    help="SQLite 数据目录（默认取 SILKREEL_DATA）")
    ap.add_argument("--json", action="store_true", help="只输出 JSON 报告")
    args = ap.parse_args(argv)

    if not args.data_dir:
        print("错误：需要 --data-dir 或设置 SILKREEL_DATA", file=sys.stderr)
        return 2

    data_dir = Path(args.data_dir).resolve()
    os.environ["SILKREEL_DATA"] = str(data_dir)

    import db as db_mod

    db_mod.DATA = data_dir
    db_mod.DB_PATH = data_dir / "silkreel.sqlite3"

    from services import cut_read

    cut_read.ensure_schema()
    rec = cut_read.reconcile()
    st = rec["status"]

    if args.json:
        print(json.dumps(rec, ensure_ascii=False, indent=2))
    else:
        print("=" * 68)
        print("南浔 SR08 · 切读账实对账")
        print("=" * 68)
        print(f"数据目录      : {data_dir}")
        print(f"活跃读轨      : {st['active_track']}（phase={st['phase']}, "
              f"cut_complete={st['cut_complete']}）")
        print(f"预挂集合 qc_tag            : {st['pre_count']} 行"
              f"（只读 {st['pre_drawer_readonly_count']}）")
        print(f"正式集合 qc_tag_formal     : 活正式 {st['formal_live_count']} / "
              f"影子 {st['shadow_count']}")
        print(f"旁路账册 tag_promo_ledger  : 共 {rec['counts']['ledger_total']} "
              f"（已提交 {rec['counts']['committed_ledger']}）")
        print(f"双轨键        : {', '.join(st['dual_track_keys']) or '—'}")
        print(f"半切/假绿键   : {', '.join(st['half_cut_keys']) or '—'}")
        print(f"影子键        : {', '.join(st['shadow_keys']) or '—'}")
        print("-" * 68)
        if rec["warnings"]:
            print("警告：")
            for w in rec["warnings"]:
                print(f"  ⚠ {w}")
        if rec["problems"]:
            print("不平项：")
            for p in rec["problems"]:
                print(f"  ✗ {p}")
            print("=" * 68)
            print("对账结果：不平（账实不符）")
            return 1
        print("对账结果：平（账实相符，无双轨并写/半修孤儿）")
        print("=" * 68)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
