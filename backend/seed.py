# -*- coding: utf-8 -*-
from __future__ import annotations
from db import connect, ensure_db, now_iso
from auth import ensure_users


def seed_data() -> None:
    ensure_users()
    ensure_db()
    with connect() as conn:
        # 任取第一业务表判断是否已有种子
        first = 'cocoon_intake'
        n = conn.execute(f"SELECT COUNT(*) AS c FROM {first}").fetchone()["c"]
        if n:
            return
        conn.execute("INSERT INTO cocoon_intake(intake_no, yard, kg, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['INTA-01', 'YARD-01', 11.0, '草稿', 'seed-cocoons', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO cook_batch(cook_no, intake_no, pot_c, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['COOK-02', 'INTA-02', 12.0, '试煮', 'seed-cooks', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO brushing_desk(brush_no, cook_no, ends_n, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['BRUS-03', 'COOK-03', 13.0, '待索', 'seed-brushings', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO denier_test(denier_no, brush_no, denier, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['DENI-04', 'BRUS-04', 14.0, '未检', 'seed-deniers', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO drop_end(drop_no, brush_no, breaks_n, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['DROP-05', 'BRUS-05', 15.0, '未清', 'seed-drops', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO splice_desk(splice_no, brush_no, joints, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['SPLI-06', 'BRUS-06', 16.0, '待捻', 'seed-splices', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO small_reel(reel_no, brush_no, hank_m, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['REEL-07', 'BRUS-07', 17.0, '待成', 'seed-reels', 'seeder', now_iso(), now_iso()])
        conn.execute("INSERT INTO qc_tag(tag_no, reel_no, tag_code, status, note, actor, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)", ['TAG_-08', 'REEL-08', 'TAG_-08', '草稿', 'seed-tags', 'seeder', now_iso(), now_iso()])
        conn.commit()
