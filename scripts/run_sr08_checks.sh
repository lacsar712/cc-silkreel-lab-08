#!/usr/bin/env bash
# -*- coding: utf-8 -*-
# SR08 缫丝茧检台 · 南浔切读切口 一键自检
#
# 依次执行：
#   1. 三个强制测试文件（cut_a 甲路回滚 / cut_b 乙路影子与假绿守卫 / cut_c 并发争用）
#   2. 全量 tests/（含主链门闩与种子测试）
#   3. 南浔切读并发双请求脚本 · 进程内自验（verified=true）
#   4. 切读账实对账 CLI（一次性临时库，预期“对账结果：平”）
#
# 用法：bash scripts/run_sr08_checks.sh
# 可选：PYTHON=/path/to/python bash scripts/run_sr08_checks.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ -z "${PYTHON:-}" ]; then
  if [ -x /tmp/sr08venv/bin/python ]; then
    PYTHON=/tmp/sr08venv/bin/python
  else
    PYTHON=python3
  fi
fi
export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
# 测试/一次性库关闭高延迟 fsync（不影响锁、唯一约束与事务语义）
export SILKREEL_SQLITE_FAST=1

echo "=============================================================="
echo "SR08 自检 · Python=$PYTHON"
echo "=============================================================="

echo; echo "== [1/4] 强制三文件：test_sr08_cut_a / b / c =="
"$PYTHON" -m pytest tests/test_sr08_cut_a.py tests/test_sr08_cut_b.py tests/test_sr08_cut_c.py -q

echo; echo "== [2/4] 全量测试 tests/ =="
"$PYTHON" -m pytest tests/ -q

echo; echo "== [3/4] 南浔切读并发双请求（进程内双线程，脚本自验） =="
INPROC_DATA="/tmp/sr08-check-inproc-$$"
mkdir -p "$INPROC_DATA"
"$PYTHON" scripts/sr08_nanxun_concurrency.py --inproc \
  --data-dir "$INPROC_DATA" --key "SR08-CHECK-RACE-$$" \
  | tee "/tmp/sr08-check-inproc-$$.log"
grep -q '"verified": true' "/tmp/sr08-check-inproc-$$.log"

echo; echo "== [4/4] 切读账实对账 CLI（对上面的并发库） =="
"$PYTHON" scripts/sr08_reconcile.py --data-dir "$INPROC_DATA"

echo; echo "=============================================================="
echo "SR08 ALL CHECKS PASSED · 耗时自检通过"
echo "=============================================================="
