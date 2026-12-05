# -*- coding: utf-8 -*-
"""SR08 切读切口测试公共夹具。

约定：
- 每个用例使用独立临时数据目录，绝不触碰 /data 或真实库；
- backend/ 加入 sys.path，使 ``from db import ...`` 在任意启动目录下可用；
- 不使用 skip/xfail：断言必须全部真实执行。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
FRONTEND_DIR = Path(__file__).resolve().parents[1] / "frontend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# 收集阶段若有模块提前导入 db，也给一个无害的默认数据目录；
# 每个用例的 sr_db 夹具会把 SILKREEL_DATA 指到自己的 tmp_path。
os.environ.setdefault("SILKREEL_DATA", "/tmp/sr08-pytest-collect")
# 本环境文件系统 fsync 延迟高；测试库均为 tmp 一次性库，关闭同步刷盘以压缩耗时。
os.environ.setdefault("SILKREEL_SQLITE_FAST", "1")


@pytest.fixture()
def sr_db(tmp_path, monkeypatch):
    """隔离的 SQLite 环境：返回临时数据目录。"""
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("SILKREEL_DATA", str(data_dir))
    monkeypatch.setenv("LAB_FRONTEND", str(FRONTEND_DIR))

    import db  #  noqa: E402

    # db 模块的路径常量在调用时读取；双保险直接改写。
    db.DATA = data_dir
    db.DB_PATH = data_dir / "silkreel.sqlite3"
    db.ensure_db()

    from auth import ensure_users  # noqa: E402

    ensure_users()

    from services import cut_read  # noqa: E402

    cut_read.ensure_schema()
    return data_dir


@pytest.fixture()
def hang_pre_tag(sr_db):
    """挂一张预挂签（公检台挂签，尚未切读），返回 tags_svc 创建的行。"""

    def _hang(tag_no: str = "SR08-PRE-001", reel_no: str = "SR08-REEL-001",
              status: str = "预挂", note: str = "南浔挂签未切读",
              actor: str = "dispatcher") -> dict:
        from services import tags_svc

        return tags_svc.create_item(
            {
                "tag_no": tag_no,
                "reel_no": reel_no,
                "tag_code": tag_no,
                "status": status,
                "note": note,
            },
            actor=actor,
        )

    return _hang


def audit_rows(table_name: str | None = None, action: str | None = None) -> list[dict]:
    """直接读 audit_log，供断言切读痕。"""
    from db import connect

    sql = "SELECT * FROM audit_log WHERE 1=1"
    args: list = []
    if table_name:
        sql += " AND table_name=?"
        args.append(table_name)
    if action:
        sql += " AND action=?"
        args.append(action)
    sql += " ORDER BY id ASC"
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]


def table_count(table: str, where: str = "", args: list | None = None) -> int:
    from db import connect

    sql = f"SELECT COUNT(*) AS c FROM {table}"
    if where:
        sql += f" WHERE {where}"
    with connect() as conn:
        return int(conn.execute(sql, args or []).fetchone()["c"])
