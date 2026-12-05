# -*- coding: utf-8 -*-
"""SR08 切读门闩 · 预挂集合 → 正式签集合 的读轨切换核心。

两套集合（题面“双轨”）：
    qc_tag            预挂集合（公检台挂签屉；切读前是唯一活读轨；切读后沉只读屉）
    qc_tag_formal     正式签集合（切读后对外活读；shadow=1 表示乙路旁路影子）
    tag_cut_registry 读轨指针（scope='qc_tag' 单行：active_track/phase/cut_id）
    tag_promo_ledger  升正旁路账册（同预挂键唯一，争用仲裁锚点）

两条落地路线：
    甲路 promote_a：正式行插入 + 读轨切换 + 预挂只读 + 切读审计，全部在一个
                    ``BEGIN IMMEDIATE`` 事务内；任一步失败整笔回滚 → 正式签零增、
                    读轨仍预挂、审计无 cut_read 痕；拒因由独立补偿事务写到标签详情。
    乙路 open_shadow_intent + commit_shadow_cut：意图先进旁路账册并双写影子正式行，
                    活读始终留在预挂；原子切读时影子转正、拨读轨、沉预挂屉。

铁律：任何读者只经 ``active_tag_rows`` / ``cut_status`` 取当前活跃轨；
      检测到“正式行已存在但读轨未切”（半修/双轨）即 ``false_green``，
      三个消费方（tags_svc / reels_svc / reel_gate）据此拒绝报齐套。
"""
from __future__ import annotations

import os
import secrets
import sqlite3
from typing import Any

from db import now_iso

SCOPE = "qc_tag"

TRACK_PRE = "pre"
TRACK_FORMAL = "formal"

PHASE_LIVE_PRE = "live_pre"            # 干净的预挂活读
PHASE_SHADOW = "shadow_pending"        # 乙路影子已双写，活读仍预挂
PHASE_CUTTING = "cutting"              # 切读事务进行中（崩溃可 recovered）
PHASE_LIVE_FORMAL = "live_formal"      # 已切正式集合

LEDGER_INTENT = "intent"
LEDGER_SHADOW = "shadow"
LEDGER_CUTTING = "cutting"
LEDGER_COMMITTED = "committed"
LEDGER_REFUSED = "refused"
LEDGER_ROLLED_BACK = "rolled_back"

# ---------------------------------------------------------------------------
# 异常
# ---------------------------------------------------------------------------

class CutReadError(RuntimeError):
    """切读切口领域错误基类。"""


class CutSwitchFailed(CutReadError):
    """读轨切换门闩失败（故障注入 / 回读不一致）。"""


class CutReadPending(CutReadError):
    """干净的未切读状态：活读仍在预挂集合。"""


class PromoteRefused(CutReadError):
    """升正被拒（原因必须可在标签详情读到）。"""


class DuplicatePromotion(PromoteRefused):
    """同一预挂键重复升正：双升正只一路。"""


class DualTrackFalseGreen(CutReadError):
    """双轨/半修被误判为已切齐套的假绿守卫。"""


# ---------------------------------------------------------------------------
# Schema
# ---------------------------------------------------------------------------

DDL = """
CREATE TABLE IF NOT EXISTS qc_tag_formal(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  tag_no TEXT NOT NULL,
  reel_no TEXT NOT NULL,
  tag_code TEXT NOT NULL,
  status TEXT NOT NULL,
  note TEXT,
  actor TEXT,
  pre_id INTEGER,
  pre_key TEXT NOT NULL,
  ledger_id INTEGER,
  cut_id TEXT,
  shadow INTEGER NOT NULL DEFAULT 0,
  refuse_reason TEXT,
  created_at TEXT,
  updated_at TEXT,
  committed_at TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_qc_tag_formal_live_key
  ON qc_tag_formal(pre_key) WHERE shadow = 0;
CREATE INDEX IF NOT EXISTS ix_qc_tag_formal_prekey
  ON qc_tag_formal(pre_key);

CREATE TABLE IF NOT EXISTS tag_cut_registry(
  scope TEXT PRIMARY KEY,
  active_track TEXT NOT NULL,
  phase TEXT NOT NULL,
  cut_id TEXT,
  updated_at TEXT,
  detail TEXT
);

CREATE TABLE IF NOT EXISTS tag_promo_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  cut_id TEXT NOT NULL,
  pre_id INTEGER NOT NULL DEFAULT 0,
  pre_key TEXT NOT NULL UNIQUE,
  mode TEXT NOT NULL DEFAULT 'A',
  state TEXT NOT NULL,
  formal_id INTEGER,
  reason TEXT,
  actor TEXT,
  attempts INTEGER NOT NULL DEFAULT 1,
  created_at TEXT,
  updated_at TEXT,
  committed_at TEXT
);
"""

_QC_TAG_EXTRA_COLUMNS = (
    ("read_only", "INTEGER NOT NULL DEFAULT 0"),
    ("refuse_reason", "TEXT"),
    ("promote_state", "TEXT"),
)


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def ensure_schema() -> None:
    """创建 SR08 切读表并为旧 qc_tag 补列（幂等）。"""
    from db import connect

    with connect() as conn:
        conn.executescript(DDL)
        cols = _columns(conn, "qc_tag")
        for name, decl in _QC_TAG_EXTRA_COLUMNS:
            if name not in cols:
                conn.execute(f"ALTER TABLE qc_tag ADD COLUMN {name} {decl}")
        ts = now_iso()
        conn.execute(
            "INSERT OR IGNORE INTO tag_cut_registry(scope,active_track,phase,cut_id,"
            "updated_at,detail) VALUES (?,?,?,?,?,?)",
            (SCOPE, TRACK_PRE, PHASE_LIVE_PRE, None, ts, "初始活读预挂集合"),
        )
        conn.commit()


def _connect() -> sqlite3.Connection:
    """切读专用连接：显式事务、30s 忙等、行工厂。"""
    import db

    conn = sqlite3.connect(str(db.DB_PATH), timeout=30.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    if os.environ.get("SILKREEL_SQLITE_FAST") == "1":
        conn.execute("PRAGMA synchronous=OFF")
    return conn


def _new_cut_id(mode: str) -> str:
    stamp = now_iso().replace("-", "").replace(":", "").replace("+", "+")
    return f"SR08-{mode}-{stamp}-{secrets.token_hex(3)}"


def _audit_conn(conn: sqlite3.Connection, table: str, row_id: int,
                action: str, detail: str, actor: str) -> None:
    """在调用方事务内写审计（随事务一起提交/回滚）。"""
    conn.execute(
        "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at)"
        " VALUES (?,?,?,?,?,?)",
        (table, row_id, action, detail, actor or "system", now_iso()),
    )


# ---------------------------------------------------------------------------
# 读轨状态 / 对账
# ---------------------------------------------------------------------------

def active_track() -> str:
    with _connect() as conn:
        row = conn.execute(
            "SELECT active_track FROM tag_cut_registry WHERE scope=?", (SCOPE,)
        ).fetchone()
    return str(row["active_track"]) if row else TRACK_PRE


def cut_status() -> dict[str, Any]:
    """切读全景状态。false_green = 正式侧已有行但读轨仍指预挂（假绿态势）。"""
    with _connect() as conn:
        reg = conn.execute(
            "SELECT * FROM tag_cut_registry WHERE scope=?", (SCOPE,)
        ).fetchone()
        pre_count = int(conn.execute("SELECT COUNT(*) AS c FROM qc_tag").fetchone()["c"])
        formal_live = int(
            conn.execute("SELECT COUNT(*) AS c FROM qc_tag_formal WHERE shadow=0").fetchone()["c"]
        )
        shadow_count = int(
            conn.execute("SELECT COUNT(*) AS c FROM qc_tag_formal WHERE shadow=1").fetchone()["c"]
        )
        readonly_count = int(
            conn.execute("SELECT COUNT(*) AS c FROM qc_tag WHERE read_only=1").fetchone()["c"]
        )
        pre_keys = {r["tag_no"] for r in conn.execute("SELECT tag_no FROM qc_tag")}
        formal_rows = conn.execute(
            "SELECT pre_key, shadow FROM qc_tag_formal"
        ).fetchall()

    formal_keys = {r["pre_key"] for r in formal_rows}
    shadow_keys = sorted({r["pre_key"] for r in formal_rows if int(r["shadow"]) == 1})
    live_keys = sorted({r["pre_key"] for r in formal_rows if int(r["shadow"]) == 0})
    dual_keys = sorted(pre_keys & formal_keys)

    track = str(reg["active_track"]) if reg else TRACK_PRE
    phase = str(reg["phase"]) if reg else PHASE_LIVE_PRE
    cut_id = reg["cut_id"] if reg else None

    cut_complete = track == TRACK_FORMAL and phase == PHASE_LIVE_FORMAL
    # 关键判据：正式集合（含影子/半修行）已落数据，而活读轨没有切过去。
    false_green = (formal_live + shadow_count) > 0 and track != TRACK_FORMAL
    half_cut_keys = sorted(k for k in formal_keys if track != TRACK_FORMAL)

    return {
        "scope": SCOPE,
        "active_track": track,
        "phase": phase,
        "cut_id": cut_id,
        "cut_complete": cut_complete,
        "false_green": false_green,
        "pre_count": pre_count,
        "formal_live_count": formal_live,
        "shadow_count": shadow_count,
        "formal_total": formal_live + shadow_count,
        "pre_drawer_readonly_count": readonly_count,
        "dual_track_keys": dual_keys,
        "shadow_keys": shadow_keys,
        "live_formal_keys": live_keys,
        "half_cut_keys": half_cut_keys,
        "read_sources": {
            "active": "qc_tag_formal(shadow=0)" if track == TRACK_FORMAL else "qc_tag",
            "drawer": "qc_tag(read_only=1)" if track == TRACK_FORMAL else None,
        },
    }


def guard_no_dual_track() -> None:
    """三模块共用的假绿守卫：双轨/半修未切时禁止报“已齐套”。"""
    st = cut_status()
    if st["false_green"]:
        keys = ",".join(st["half_cut_keys"] or st["shadow_keys"]) or "?"
        raise DualTrackFalseGreen(
            f"预挂与正式双轨并存但读轨仍为 {st['active_track']}（键: {keys}）；"
            "禁止把并读/影子/半修当成已切齐套"
        )


def reconcile() -> dict[str, Any]:
    """切读前后账实对账：旁路账册 ↔ 预挂屉 ↔ 正式集合 ↔ 读轨指针。"""
    st = cut_status()
    problems: list[str] = []
    warnings: list[str] = []

    with _connect() as conn:
        ledgers = [dict(r) for r in conn.execute("SELECT * FROM tag_promo_ledger")]
        formal = [dict(r) for r in conn.execute("SELECT * FROM qc_tag_formal")]
        pre_by_key = {
            r["tag_no"]: dict(r) for r in conn.execute("SELECT * FROM qc_tag")
        }

    live_by_key: dict[str, dict] = {}
    shadow_by_key: dict[str, list[dict]] = {}
    for f in formal:
        key = f["pre_key"]
        if int(f["shadow"]) == 0:
            if key in live_by_key:
                problems.append(f"活正式签同键多行（双升正未拦住）: {key}")
            live_by_key[key] = f
        else:
            shadow_by_key.setdefault(key, []).append(f)

    committed_keys: set[str] = set()
    for led in ledgers:
        key = led["pre_key"]
        state = led["state"]
        if state == LEDGER_COMMITTED:
            committed_keys.add(key)
            if key not in live_by_key:
                problems.append(f"账册已提交但正式集合缺活行: {key}")
            if st["active_track"] != TRACK_FORMAL:
                problems.append(f"账册已提交但读轨未切正式: {key}")
            pre = pre_by_key.get(key)
            if pre is None:
                problems.append(f"已升正键的预挂源行缺失: {key}")
            elif int(pre.get("read_only") or 0) != 1:
                problems.append(f"已升正键的预挂行未沉只读屉: {key}")
        elif state in (LEDGER_INTENT, LEDGER_SHADOW):
            if key not in shadow_by_key:
                warnings.append(f"乙路意图账存在但无影子正式行: {key}")
        elif state == LEDGER_CUTTING:
            problems.append(f"账册停在 cutting（切读事务中断）: {key}")
        elif state in (LEDGER_REFUSED, LEDGER_ROLLED_BACK):
            if key in live_by_key:
                problems.append(f"账册已拒绝/回滚但正式集合仍有活行: {key}")

    for key in live_by_key:
        if key not in committed_keys:
            problems.append(f"正式活行无已提交账册（半修/孤儿双轨）: {key}")

    counts = {
        "pre": st["pre_count"],
        "formal_live": st["formal_live_count"],
        "shadow": st["shadow_count"],
        "ledger_total": len(ledgers),
        "committed_ledger": len(committed_keys),
    }
    return {
        "ok": not problems,
        "problems": problems,
        "warnings": warnings,
        "counts": counts,
        "status": st,
    }


# ---------------------------------------------------------------------------
# 读取（永远只走活跃轨）
# ---------------------------------------------------------------------------

def active_tag_rows(limit: int = 200) -> list[dict[str, Any]]:
    track = active_track()
    with _connect() as conn:
        if track == TRACK_FORMAL:
            rows = conn.execute(
                "SELECT * FROM qc_tag_formal WHERE shadow=0 ORDER BY id DESC LIMIT ?",
                (int(limit),),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM qc_tag ORDER BY id DESC LIMIT ?", (int(limit),)
            ).fetchall()
    return [dict(r) for r in rows]


def get_active_tag(item_id: int) -> dict[str, Any] | None:
    track = active_track()
    table = "qc_tag_formal" if track == TRACK_FORMAL else "qc_tag"
    extra = " AND shadow=0" if table == "qc_tag_formal" else ""
    with _connect() as conn:
        r = conn.execute(
            f"SELECT * FROM {table} WHERE id=?{extra}", (int(item_id),)
        ).fetchone()
    return dict(r) if r else None


def get_pre_tag(pre_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        r = conn.execute("SELECT * FROM qc_tag WHERE id=?", (int(pre_id),)).fetchone()
    return dict(r) if r else None


def get_pre_tag_by_key(pre_key: str) -> dict[str, Any] | None:
    with _connect() as conn:
        r = conn.execute("SELECT * FROM qc_tag WHERE tag_no=?", (str(pre_key),)).fetchone()
    return dict(r) if r else None


def get_formal_tag(formal_id: int) -> dict[str, Any] | None:
    with _connect() as conn:
        r = conn.execute("SELECT * FROM qc_tag_formal WHERE id=?", (int(formal_id),)).fetchone()
    return dict(r) if r else None


# ---------------------------------------------------------------------------
# 切读门闩（故障注入缝：测试 monkeypatch 本函数即可模拟“正式已写、切读失败”）
# ---------------------------------------------------------------------------

def perform_cut_switch(
    conn: sqlite3.Connection,
    *,
    pre_id: int | None,
    pre_key: str,
    cut_id: str,
    actor: str,
    target: str = TRACK_FORMAL,
) -> dict[str, Any]:
    """在调用方事务内拨动读轨指针、沉预挂屉、写切读审计并回读校验。

    注意：本函数不提交事务；任何异常都由调用方回滚整笔升正。
    """
    ts = now_iso()
    phase = PHASE_LIVE_FORMAL if target == TRACK_FORMAL else PHASE_LIVE_PRE

    reg = conn.execute(
        "SELECT scope FROM tag_cut_registry WHERE scope=?", (SCOPE,)
    ).fetchone()
    if reg is None:
        conn.execute(
            "INSERT INTO tag_cut_registry(scope,active_track,phase,cut_id,"
            "updated_at,detail) VALUES (?,?,?,?,?,?)",
            (SCOPE, target, phase, cut_id, ts, f"切读 {TRACK_PRE}->{target} key={pre_key}"),
        )
    else:
        conn.execute(
            "UPDATE tag_cut_registry SET active_track=?, phase=?, cut_id=?, "
            "updated_at=?, detail=? WHERE scope=?",
            (target, phase, cut_id, ts,
             f"切读 {TRACK_PRE}->{target} key={pre_key}", SCOPE),
        )

    if pre_id is not None:
        conn.execute(
            "UPDATE qc_tag SET read_only=1, promote_state='cut', updated_at=? WHERE id=?",
            (ts, int(pre_id)),
        )

    _audit_conn(
        conn, "tag_cut_registry", 0, "cut_read",
        f"切读读集合 {TRACK_PRE}->{target} pre_key={pre_key} cut_id={cut_id}",
        actor,
    )
    _audit_conn(
        conn, "qc_tag", int(pre_id or 0), "promote_formal",
        f"预挂 {pre_key} 升正成功并切换读集合至正式签 cut_id={cut_id}",
        actor,
    )

    check = conn.execute(
        "SELECT active_track, phase, cut_id FROM tag_cut_registry WHERE scope=?",
        (SCOPE,),
    ).fetchone()
    if not check or check["active_track"] != target or check["cut_id"] != cut_id:
        raise CutSwitchFailed("切读指针回读校验失败：读集合未闭合")

    return {"cut_id": cut_id, "active_track": target, "phase": check["phase"]}


# ---------------------------------------------------------------------------
# 拒因 / 重复尝试的补偿落痕（独立事务，不随升正回滚）
# ---------------------------------------------------------------------------

def record_refusal(
    pre_id: int | None,
    reason: str,
    actor: str = "system",
    *,
    pre_key: str | None = None,
    cut_id: str | None = None,
    mode: str = "A",
) -> None:
    reason = str(reason or "升正被拒")[:500]
    ts = now_iso()
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if pre_id is not None:
            conn.execute(
                "UPDATE qc_tag SET refuse_reason=?, updated_at=? WHERE id=?",
                (reason, ts, int(pre_id)),
            )
        if pre_key is not None:
            led = conn.execute(
                "SELECT id FROM tag_promo_ledger WHERE pre_key=?", (str(pre_key),)
            ).fetchone()
            if led is None:
                conn.execute(
                    "INSERT INTO tag_promo_ledger(cut_id,pre_id,pre_key,mode,state,"
                    "reason,actor,attempts,created_at,updated_at) "
                    "VALUES (?,?,?,?,?,?,?,1,?,?)",
                    (cut_id or _new_cut_id(mode), int(pre_id or 0), str(pre_key),
                     mode, LEDGER_REFUSED, reason, actor or "system", ts, ts),
                )
            else:
                conn.execute(
                    "UPDATE tag_promo_ledger SET state=?, reason=?, actor=?, "
                    "updated_at=? WHERE pre_key=?",
                    (LEDGER_REFUSED, reason, actor or "system", ts, str(pre_key)),
                )
        _audit_conn(
            conn, "qc_tag", int(pre_id or 0), "promote_refused",
            f"升正被拒（{mode}路）: {reason} key={pre_key or ''}", actor,
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def record_duplicate(pre_key: str, actor: str = "dispatcher") -> None:
    try:
        from db import audit

        audit(
            "tag_promo_ledger", 0, "promote_duplicate_refused",
            f"同预挂键 {pre_key} 重复升正被拒：双升正只一路", actor or "system",
        )
    except Exception:
        pass


# ---------------------------------------------------------------------------
# 甲路：整笔事务升正 + 切读（失败全回滚）
# ---------------------------------------------------------------------------

def promote_a(pre_key: str, actor: str = "dispatcher") -> dict[str, Any]:
    key = str(pre_key)
    cut_id = _new_cut_id("A")
    ts = now_iso()
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        pre_row = conn.execute("SELECT * FROM qc_tag WHERE tag_no=?", (key,)).fetchone()
        if pre_row is None:
            raise PromoteRefused(f"预挂签不存在: {key}")
        pre = dict(pre_row)

        led_row = conn.execute(
            "SELECT * FROM tag_promo_ledger WHERE pre_key=?", (key,)
        ).fetchone()
        if led_row is not None and dict(led_row)["state"] == LEDGER_COMMITTED:
            raise DuplicatePromotion(
                f"预挂键 {key} 已升正且切读完成；同预挂键双升正只允许一路"
            )

        # 甲路：正式行与切读在同一事务内落库（故障时随事务回滚，正式签零增）
        cur = conn.execute(
            "INSERT INTO qc_tag_formal(tag_no,reel_no,tag_code,status,note,actor,"
            "pre_id,pre_key,ledger_id,cut_id,shadow,refuse_reason,"
            "created_at,updated_at,committed_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,0,NULL,?,?,?)",
            (pre["tag_no"], pre["reel_no"], pre["tag_code"], "正式",
             f"{pre.get('note') or ''} | 甲路原子升正".strip(" |"), actor,
             pre["id"], key, None, cut_id, ts, ts, ts),
        )
        formal_id = int(cur.lastrowid)

        if led_row is None:
            conn.execute(
                "INSERT INTO tag_promo_ledger(cut_id,pre_id,pre_key,mode,state,"
                "formal_id,reason,actor,attempts,created_at,updated_at,committed_at) "
                "VALUES (?,?,?,?,?,?,?,?,1,?,?,?)",
                (cut_id, pre["id"], key, "A", LEDGER_CUTTING, formal_id, None,
                 actor, ts, ts, ts),
            )
        else:
            conn.execute(
                "UPDATE tag_promo_ledger SET cut_id=?, pre_id=?, mode='A', "
                "state=?, formal_id=?, reason=NULL, actor=?, attempts=attempts+1, "
                "updated_at=? WHERE pre_key=?",
                (cut_id, pre["id"], LEDGER_CUTTING, formal_id, actor, ts, key),
            )
        ledger_id = int(conn.execute(
            "SELECT id FROM tag_promo_ledger WHERE pre_key=?", (key,)
        ).fetchone()["id"])
        conn.execute(
            "UPDATE qc_tag_formal SET ledger_id=? WHERE id=?", (ledger_id, formal_id)
        )

        switch = perform_cut_switch(
            conn, pre_id=pre["id"], pre_key=key, cut_id=cut_id, actor=actor
        )

        conn.execute(
            "UPDATE tag_promo_ledger SET state=?, committed_at=?, updated_at=? "
            "WHERE pre_key=?",
            (LEDGER_COMMITTED, ts, ts, key),
        )
        conn.execute(
            "UPDATE qc_tag SET promote_state='cut', refuse_reason=NULL, updated_at=? "
            "WHERE id=?",
            (ts, pre["id"]),
        )
        conn.commit()

        return {
            "ok": True, "mode": "A", "cut_id": cut_id, "track": TRACK_FORMAL,
            "phase": PHASE_LIVE_FORMAL, "pre": pre,
            "formal": get_formal_tag(formal_id),
            "ledger": {"id": ledger_id, "pre_key": key, "state": LEDGER_COMMITTED},
            "switch": switch,
        }
    except DuplicatePromotion:
        conn.rollback()
        record_duplicate(key, actor)
        raise
    except Exception as e:  # 切读失败 / 任何写入失败：整笔回滚 + 补偿拒因
        conn.rollback()
        reason = str(e) if isinstance(e, CutReadError) else f"{type(e).__name__}: {e}"
        pre_row = get_pre_tag_by_key(key)
        try:
            record_refusal(
                pre_row["id"] if pre_row else None, reason, actor,
                pre_key=key, cut_id=cut_id, mode="A",
            )
        except Exception:
            pass
        raise PromoteRefused(f"甲路升正失败，已整笔回滚（正式签零增）：{reason}") from e
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# 乙路：旁路账册 + 影子双写（活读仍预挂），随后原子切读
# ---------------------------------------------------------------------------

def open_shadow_intent(pre_key: str, actor: str = "dispatcher") -> dict[str, Any]:
    key = str(pre_key)
    cut_id = _new_cut_id("B")
    ts = now_iso()
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        pre_row = conn.execute("SELECT * FROM qc_tag WHERE tag_no=?", (key,)).fetchone()
        if pre_row is None:
            raise PromoteRefused(f"预挂签不存在: {key}")
        pre = dict(pre_row)

        led_row = conn.execute(
            "SELECT * FROM tag_promo_ledger WHERE pre_key=?", (key,)
        ).fetchone()
        if led_row is not None and dict(led_row)["state"] == LEDGER_COMMITTED:
            raise DuplicatePromotion(
                f"预挂键 {key} 已原子升正并切读；乙路意图不可重复登记"
            )

        if led_row is not None and dict(led_row)["state"] in (
            LEDGER_INTENT, LEDGER_SHADOW, LEDGER_REFUSED, LEDGER_CUTTING,
        ):
            shadow = conn.execute(
                "SELECT * FROM qc_tag_formal WHERE pre_key=? AND shadow=1 "
                "ORDER BY id DESC LIMIT 1",
                (key,),
            ).fetchone()
            conn.commit()
            return {
                "ok": True, "mode": "B", "idempotent": True, "cut_id": dict(led_row)["cut_id"],
                "track": TRACK_PRE, "phase": PHASE_SHADOW, "pre": pre,
                "shadow": dict(shadow) if shadow else None, "ledger": dict(led_row),
            }

        cur = conn.execute(
            "INSERT INTO tag_promo_ledger(cut_id,pre_id,pre_key,mode,state,"
            "formal_id,reason,actor,attempts,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,1,?,?)",
            (cut_id, pre["id"], key, "B", LEDGER_SHADOW, None, None, actor, ts, ts),
        )
        ledger_id = int(cur.lastrowid)

        scur = conn.execute(
            "INSERT INTO qc_tag_formal(tag_no,reel_no,tag_code,status,note,actor,"
            "pre_id,pre_key,ledger_id,cut_id,shadow,refuse_reason,"
            "created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,1,NULL,?,?)",
            (pre["tag_no"], pre["reel_no"], pre["tag_code"], "正式",
             f"乙路旁路双写影子正式签（活读仍预挂）| {pre.get('note') or ''}".strip(" |"),
             actor, pre["id"], key, ledger_id, cut_id, ts, ts),
        )
        shadow_id = int(scur.lastrowid)
        conn.execute(
            "UPDATE tag_promo_ledger SET formal_id=?, updated_at=? WHERE id=?",
            (shadow_id, ts, ledger_id),
        )
        conn.execute(
            "UPDATE tag_cut_registry SET phase=?, updated_at=? WHERE scope=?",
            (PHASE_SHADOW, ts, SCOPE),
        )
        _audit_conn(
            conn, "tag_promo_ledger", ledger_id, "promote_intent_shadow",
            f"乙路升正意图进旁路账册，双写影子正式签 key={key} cut_id={cut_id}；"
            "活读仍预挂集合",
            actor,
        )
        conn.commit()

        return {
            "ok": True, "mode": "B", "cut_id": cut_id, "track": TRACK_PRE,
            "phase": PHASE_SHADOW, "pre": pre, "shadow": get_formal_tag(shadow_id),
            "ledger": {
                "id": ledger_id, "pre_key": key, "mode": "B", "state": LEDGER_SHADOW,
                "formal_id": shadow_id,
            },
        }
    except DuplicatePromotion:
        conn.rollback()
        record_duplicate(key, actor)
        raise
    except Exception as e:
        conn.rollback()
        raise PromoteRefused(f"乙路升正意图登记失败：{e}") from e
    finally:
        conn.close()


def commit_shadow_cut(
    pre_key: str | None = None,
    ledger_id: int | None = None,
    actor: str = "dispatcher",
) -> dict[str, Any]:
    key: str | None = None
    cut_id: str | None = None
    conn = _connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
        if ledger_id is not None:
            led_row = conn.execute(
                "SELECT * FROM tag_promo_ledger WHERE id=?", (int(ledger_id),)
            ).fetchone()
        elif pre_key is not None:
            key = str(pre_key)
            led_row = conn.execute(
                "SELECT * FROM tag_promo_ledger WHERE pre_key=?", (key,)
            ).fetchone()
        else:
            raise PromoteRefused("原子切读需要 pre_key 或 ledger_id")

        if led_row is None:
            raise PromoteRefused("旁路账册中无升正意图，不能执行原子切读")
        led = dict(led_row)
        key = led["pre_key"]
        cut_id = led["cut_id"]
        ts = now_iso()

        if led["state"] == LEDGER_COMMITTED:
            live = conn.execute(
                "SELECT * FROM qc_tag_formal WHERE pre_key=? AND shadow=0 "
                "ORDER BY id DESC LIMIT 1",
                (key,),
            ).fetchone()
            conn.commit()
            return {
                "ok": True, "mode": "B", "idempotent": True, "cut_id": cut_id,
                "track": TRACK_FORMAL, "phase": PHASE_LIVE_FORMAL,
                "formal": dict(live) if live else None, "ledger": led,
            }

        if led["state"] not in (
            LEDGER_INTENT, LEDGER_SHADOW, LEDGER_REFUSED, LEDGER_CUTTING,
        ):
            raise PromoteRefused(f"账册状态 {led['state']} 不允许原子切读")

        shadow = None
        if led.get("formal_id"):
            shadow = conn.execute(
                "SELECT * FROM qc_tag_formal WHERE id=?", (int(led["formal_id"]),)
            ).fetchone()
        if shadow is None:
            shadow = conn.execute(
                "SELECT * FROM qc_tag_formal WHERE pre_key=? AND shadow=1 "
                "ORDER BY id DESC LIMIT 1",
                (key,),
            ).fetchone()
        if shadow is None:
            raise PromoteRefused(f"乙路影子正式签缺失，无法原子切读: {key}")
        shadow_id = int(dict(shadow)["id"])
        pre_id = int(led.get("pre_id") or 0)

        conn.execute(
            "UPDATE tag_promo_ledger SET state=?, attempts=attempts+1, "
            "updated_at=? WHERE id=?",
            (LEDGER_CUTTING, ts, led["id"]),
        )
        # 影子转正与读轨切换同事务：切读失败则影子仍是影子、活读仍预挂
        conn.execute(
            "UPDATE qc_tag_formal SET shadow=0, status='正式', committed_at=?, "
            "updated_at=? WHERE id=?",
            (ts, ts, shadow_id),
        )
        perform_cut_switch(
            conn, pre_id=pre_id, pre_key=key, cut_id=cut_id, actor=actor
        )
        conn.execute(
            "UPDATE tag_promo_ledger SET state=?, reason=NULL, committed_at=?, "
            "updated_at=? WHERE id=?",
            (LEDGER_COMMITTED, ts, ts, led["id"]),
        )
        conn.execute(
            "UPDATE qc_tag SET promote_state='cut', refuse_reason=NULL, updated_at=? "
            "WHERE id=?",
            (ts, pre_id),
        )
        conn.commit()

        return {
            "ok": True, "mode": "B", "cut_id": cut_id, "track": TRACK_FORMAL,
            "phase": PHASE_LIVE_FORMAL, "formal": get_formal_tag(shadow_id),
            "ledger": {**led, "state": LEDGER_COMMITTED},
        }
    except DuplicatePromotion:
        conn.rollback()
        raise
    except Exception as e:
        conn.rollback()
        reason = str(e) if isinstance(e, CutReadError) else f"{type(e).__name__}: {e}"
        pre_row = get_pre_tag_by_key(key) if key else None
        try:
            record_refusal(
                pre_row["id"] if pre_row else None, reason, actor,
                pre_key=key, cut_id=cut_id, mode="B",
            )
        except Exception:
            pass
        raise PromoteRefused(f"乙路原子切读失败，活读保持预挂：{reason}") from e
    finally:
        conn.close()
