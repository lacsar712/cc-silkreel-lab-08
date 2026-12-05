# SR08 · 南浔切读切口 验收说明

场景：缫丝茧检台（`cc-silkreel-lab` / silkreel-08 / 南浔）。公检台把预挂签升正为正式签后，
小籰页与出厂列表不得再读预挂集合——**升正成功必须切换读集合：正式签集合对外，预挂沉只读屉；
切读失败则正式签零增。禁止预挂与正式并读可写。**

## 两套落地路线（同一子系统，测试双钉）

- **甲路（UI「升正」默认）**：`services/cut_read.promote_a` 在单个 `BEGIN IMMEDIATE`
  事务内完成「插正式行 → 拨 `tag_cut_registry` 读轨到 formal → 预挂行 `read_only=1`
  → 写 `cut_read`/`promote_formal` 审计 → 账册 committed」。任一步失败整笔回滚，
  正式签零增、读轨仍 pre、无 cut_read 痕；拒因由独立补偿事务写入
  `qc_tag.refuse_reason`（标签详情可读）并落 `promote_refused` 审计。
- **乙路（影子双写 + 原子切读）**：`open_shadow_intent` 先写旁路账册
  `tag_promo_ledger`（`pre_key UNIQUE`）并双写 `qc_tag_formal(shadow=1)` 影子行，
  活读始终只认 `qc_tag`；`commit_shadow_cut` 原子把影子转正（`shadow=0`）、
  切读轨、沉只读屉。切读故障时影子保留、活读仍 pre、拒因入详情、可重试。

**假绿三守卫 + 对账**：`cut_read.cut_status()["false_green"]`（正式侧已有行而读轨未切）
被 `tags_svc.assert_single_active_track`、`reels_svc.assert_tag_cut_complete`、
`reel_gate.snapshot()["readiness"].checks[title=tags_cut]` + triage「切读假绿」共用；
`cut_read.reconcile()` 校验账册↔正式行↔预挂屉↔读轨，裸插正式行的半修形态判不平。

**争用仲裁**：账册 `pre_key UNIQUE` + 正式活行部分唯一索引
`ux_qc_tag_formal_live_key ... WHERE shadow=0` + `BEGIN IMMEDIATE`/30s busy timeout，
同预挂键双升正恰一路成功、另一路 `DuplicatePromotion`（HTTP 409）。

## 测试（TDD 红→绿证据）

```bash
# 系统 python 已装 pytest 8.3.3（或用 /tmp/sr08venv/bin/python）
python3 -m pytest tests/test_sr08_cut_a.py tests/test_sr08_cut_b.py tests/test_sr08_cut_c.py -q
python3 -m pytest tests/ -q
# 一键自检（测试 + 并发脚本进程内自验 + 对账 CLI）
bash scripts/run_sr08_checks.sh
```

- 红：实现前三文件收集即 `ImportError: cannot import name 'cut_read'`
  （日志 `/tmp/sr08-red-run.log`，3 errors）。
- 中间：`/tmp/sr08-run1.log` = 15 passed / 2 failed（b05 占位符笔误、c04 脚本未建），
  两处修复后全绿。
- 终态：**19 passed**（含既有 `test_main_chain`、`test_seed`）；三强制文件 17 passed，
  本机耗时约 0.8s。
- 变异牙：把 `cut_status` 的 `false_green` 弱化为恒 False 后，`test_sr08_cut_b`
  b01–b05 全部变红（5 failed）；还原后 19 passed。

## 脚本（scripts/，stdlib-only，路径/地址均为参数）

| 脚本 | 作用 |
| --- | --- |
| `sr08_nanxun_concurrency.py` | 南浔切读并发双请求：`--inproc --data-dir DIR --key K`（pytest c04 子进程自验）或 `--base-url http://... --data-dir DIR --key K`（真实 urllib+双线程）。末行 JSON `verified=true` 要求状态码恰为 `[200,409]`、该键正式活行/账册/cut_read 审计各 1、对账 ok。 |
| `sr08_five_pages_flow.py` | 按 指定顺序 走查 公检标签→小籰成绞→捻接台→纤度检定→煮茧锅次：造完整主链、切读前后对账、行内升正、逐页 HTML+API+门闩断言，输出 JSON 报告，全过退出 0。**须对全新数据目录运行**（读轨是库级单指针，切后停 formal）。 |
| `sr08_reconcile.py` | 切读前后账实对账 CLI：`--data-dir DIR [--json]`，平退出 0 / 不平退出 1。 |
| `run_sr08_checks.sh` | 一键跑全部测试 + 进程内并发自验 + 对账。 |

## 真机/真实 HTTP 验收记录（2026-12-05，端口 14007，全新库 /tmp/sr08-accept-data）

```bash
SILKREEL_DATA=/tmp/sr08-accept-data SILKREEL_PORT=14007 \
LAB_FRONTEND=/workspace/frontend PYTHONPATH=/workspace/backend \
SILKREEL_SQLITE_FAST=1 /tmp/sr08venv/bin/python backend/main.py
```

- 切读前对账：`active_track=pre`，对账结果：平。
- 五页流程：**33/33 PASS，墙钟 0.321s**（报告 `/tmp/sr08-accept-five-pages.json`）。
- 南浔真实 HTTP 双请求：状态 `[200,409]`，请求时延 2.9ms / 4.3ms；
  键 `SR08-NANXUN-ACCEPT-1796474162` 正式活行=1、账册=1、cut_read 审计=1、reconcile ok。
  脚本墙钟 0.161s。
- 切读后对账：`active_track=formal`，预挂 3 行（只读 2）、正式活 2、账册已提交 2，
  对账结果：平。
- 浏览器同款 cookie 登录取 `/tags.html`/`/api/tags/cut-status` 均 200；
  observer 角色 POST promote → 403「只读账号不可写」。

> 环境备注：本机 `/tmp` 等挂载的 SQLite 逐提交 fsync 延迟很高（建表约 1s/轮），
> 测试与演示可用 `SILKREEL_SQLITE_FAST=1`（`PRAGMA synchronous=OFF`，仅作用于
> 一次性库；不改变事务、锁与唯一约束语义）。生产默认仍为 SQLite 默认 FULL 同步。

## 前端

- `frontend/tags.html` + `js/pages/tags.js`：切读轨道状态卡（读轨/phase/cut_id/
  假绿红牌/对账按钮与明细）、活跃标签自定义表（预挂轨行内「升正」，dispatcher 可用、
  observer 按钮禁用且服务端 403）、失败后拉标签详情回显拒因、预挂只读屉表格。
- `frontend/reels.html` + `js/pages/reels.js`：`#cut-track-panel` 小籰联读切轨面板，
  false_green 时显式「切读假绿」红牌；门闩结果同时出现在联读 `readiness.checks`。
- `js/common.js`：`SR.boot` 暴露 `SR.user` 供角色门控。
