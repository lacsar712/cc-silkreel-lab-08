/* 缫丝茧检台 · 公检标签（SR08 切读切口）
 *
 * 页面口径：
 *  - 主表只渲染 /api/tags 当前活跃读集合（切读前=预挂 qc_tag；切读后=正式 qc_tag_formal），
 *    绝不把预挂与正式两轨合并并读；
 *  - 预挂轨行内提供「升正」，走 POST /api/tags/{id}/promote（甲路原子切读）；
 *    失败时后端整笔回滚，前端拉标签详情展示 refuse_reason；
 *  - 切读状态卡展示 active_track / cut_complete / false_green 与账实对账结果；
 *  - 预挂只读屉单独从 /api/tags/pre-drawer 读取，仅作留存展示。
 */
(function () {
  const api = "/api/tags";
  const title = "公检标签";
  let canWrite = false;
  let busyKey = null;

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function chip(text, kind) {
    return '<span class="chip ' + (kind || "") + '">' + esc(text) + "</span>";
  }

  // ---- 切读轨道状态卡 -----------------------------------------------------
  async function loadCutStatus() {
    const box = document.getElementById("cut-status-box");
    if (!box) return;
    try {
      const st = await SR.get(api + "/cut-status");
      const trackLabel = st.active_track === "formal"
        ? "正式签集合 qc_tag_formal（对外活读）"
        : "预挂集合 qc_tag（当前活读）";
      let falseGreen = "";
      if (st.false_green) {
        falseGreen =
          '<div class="flash err">⚠ 双轨假绿：正式侧已落 ' + st.formal_total +
          " 行（活正式 " + st.formal_live_count + " / 影子 " + st.shadow_count +
          "）但读轨仍指预挂；半切键：" + esc((st.half_cut_keys || []).join("、") || "—") +
          "。tags_svc / reels_svc / reel_gate 三处守卫均会拒绝“已切齐套”。</div>";
      }
      box.innerHTML =
        '<div class="cut-row">' +
        chip("读轨：" + trackLabel, st.cut_complete ? "ok" : "warn") +
        chip(st.cut_complete ? "切读完成" : "切读未完成", st.cut_complete ? "ok" : "warn") +
        (st.false_green ? chip("双轨/半修假绿", "warn") : "") +
        "</div>" +
        '<p class="muted">phase=' + esc(st.phase) + " · cut_id=" + esc(st.cut_id || "—") +
        " · 预挂 " + st.pre_count + " 行（只读 " + st.pre_drawer_readonly_count +
        "）· 正式活 " + st.formal_live_count + " · 影子 " + st.shadow_count +
        " · 双轨键 " + (st.dual_track_keys || []).length + "</p>" +
        falseGreen +
        '<div class="row cut-actions">' +
        '<button type="button" id="btn-reconcile">切读账实对账</button>' +
        '<span id="reconcile-line" class="muted"></span></div>' +
        '<pre id="reconcile-out" class="mono"></pre>';
      document.getElementById("btn-reconcile").onclick = onReconcile;
    } catch (e) {
      box.textContent = "切读状态加载失败：" + (e.message || e);
    }
  }

  async function onReconcile() {
    const line = document.getElementById("reconcile-line");
    const out = document.getElementById("reconcile-out");
    if (line) line.textContent = "对账中…";
    try {
      const rec = await SR.get(api + "/reconcile");
      if (out) out.textContent = JSON.stringify(rec, null, 2);
      if (line) line.textContent = rec.ok ? "账实相符 ✓" : "账实不平 ✗：" + (rec.problems || []).join("；");
      SR.flash(rec.ok ? "切读账实对账平" : "账实不平，见对账明细", !rec.ok);
    } catch (e) {
      if (line) line.textContent = "对账失败：" + (e.message || e);
      SR.flash(e, true);
    }
  }

  // ---- 预挂只读屉 ---------------------------------------------------------
  async function loadDrawer() {
    const box = document.getElementById("pre-drawer-table");
    if (!box) return;
    const data = await SR.get(api + "/pre-drawer");
    const rows = data.items || [];
    if (!rows.length) {
      box.innerHTML = '<p class="muted">预挂屉暂无留存签（公检台挂签后在此落屉；升正切读后转只读）。</p>';
      return;
    }
    box.innerHTML =
      "<table><thead><tr><th>id</th><th>tag_no</th><th>reel_no</th><th>状态</th>" +
      "<th>只读</th><th>升正态</th><th>拒因</th><th>更新时间</th></tr></thead><tbody>" +
      rows.map(function (r) {
        return "<tr>" +
          "<td>" + esc(r.id) + "</td>" +
          "<td>" + esc(r.tag_no) + "</td>" +
          "<td>" + esc(r.reel_no) + "</td>" +
          "<td>" + esc(r.status) + "</td>" +
          "<td>" + (Number(r.read_only) === 1 ? "🔒 只读" : "—") + "</td>" +
          "<td>" + esc(r.promote_state || "未升正") + "</td>" +
          "<td>" + esc(r.refuse_reason || "") + "</td>" +
          "<td>" + esc(r.updated_at || "") + "</td>" +
          "</tr>";
      }).join("") + "</tbody></table>";
  }

  // ---- 活跃标签主表（带行内升正） ----------------------------------------
  function renderTags(rows) {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!rows || !rows.length) {
      el.innerHTML = '<p class="muted">暂无标签（可在下方“本工序写入”挂预挂签）。</p>';
      return;
    }
    const head = ["id", "tag_no", "reel_no", "tag_code", "状态", "读轨集合", "只读", "拒因", "备注", "操作"];
    el.innerHTML =
      "<table><thead><tr>" + head.map(function (h) { return "<th>" + h + "</th>"; }).join("") +
      "</tr></thead><tbody>" +
      rows.map(function (r) {
        const isFormal = r.track === "formal" || (r.shadow !== undefined && Number(r.shadow) === 0 && r.track !== "pre");
        const trackKind = isFormal ? "ok" : "warn";
        const trackText = isFormal ? "正式集合" : "预挂集合";
        let action;
        if (isFormal) {
          action = chip("已升正 · 只读对外", "ok");
        } else if (!canWrite) {
          action = '<button type="button" class="btn-promote" disabled title="仅 dispatcher 角色可升正">升正</button>';
        } else {
          action = '<button type="button" class="btn-promote" data-id="' + esc(r.id) +
            '" data-key="' + esc(r.tag_no) + '">升正</button>';
        }
        return "<tr>" +
          "<td>" + esc(r.id) + "</td>" +
          "<td><strong>" + esc(r.tag_no) + "</strong></td>" +
          "<td>" + esc(r.reel_no) + "</td>" +
          "<td>" + esc(r.tag_code || "") + "</td>" +
          "<td>" + esc(r.status) + "</td>" +
          "<td>" + chip(trackText, trackKind) + "</td>" +
          "<td>" + (Number(r.read_only) === 1 ? "🔒" : "—") + "</td>" +
          "<td class='cell-reason'>" + esc(r.refuse_reason || "") + "</td>" +
          "<td>" + esc(r.note || "") + "</td>" +
          '<td class="cell-action">' + action + "</td>" +
          "</tr>";
      }).join("") + "</tbody></table>";

    el.querySelectorAll(".btn-promote[data-id]").forEach(function (btn) {
      btn.onclick = function () { promote(btn); };
    });
  }

  async function showRefusalDetail(id, fallback) {
    try {
      const d = await SR.get(api + "/" + id);
      if (d && d.item && d.item.refuse_reason) return fallback + "｜标签详情拒因：" + d.item.refuse_reason;
    } catch (_) { /* 详情拉取失败时保留原始错误 */ }
    return fallback;
  }

  async function promote(btn) {
    const id = btn.getAttribute("data-id");
    const key = btn.getAttribute("data-key");
    if (busyKey) return;
    if (!window.confirm("确认把预挂签 " + key + " 升为正式签？\n\n" +
      "成功：正式签落 qc_tag_formal，读集合立即切到正式集合，预挂沉只读屉，留切读审计。\n" +
      "失败：整笔回滚，正式签零增，拒因写入标签详情。\n" +
      "同一预挂键并发双升正只一路。")) return;
    busyKey = key;
    btn.disabled = true;
    btn.textContent = "升正中…";
    try {
      const res = await SR.post(api + "/" + encodeURIComponent(id) + "/promote", { mode: "A" });
      const cutId = (res && res.result && res.result.cut_id) || (res && res.cut_id) || "";
      SR.flash("升正成功：" + key + " 已切换读集合至正式签（cut_id=" + cutId + "）", false);
      await refreshAll();
    } catch (e) {
      const msg = await showRefusalDetail(id, (e && e.message) || String(e));
      SR.flash("升正被拒（正式签零增，读轨仍预挂）：" + msg, true);
      btn.disabled = false;
      btn.textContent = "升正";
      await refreshAll();
    } finally {
      busyKey = null;
    }
  }

  // ---- 汇总 / 刷新编排 -----------------------------------------------------
  async function refreshSummary() {
    const sum = await SR.get(api + "/summary");
    const box = document.getElementById("summary-box");
    if (box) box.textContent = JSON.stringify(sum, null, 2);
  }

  async function refresh() {
    const rows = await SR.get(api);
    renderTags(rows.items || []);
    await refreshSummary();
  }

  async function refreshAll() {
    // 各卡片互不阻塞；任一失败由调用方/flash 呈现
    await Promise.allSettled([refresh(), loadCutStatus(), loadDrawer()]);
  }

  function bind() {
    SR.wireChrome();
    const btnRefresh = document.getElementById("btn-refresh");
    if (btnRefresh) btnRefresh.onclick = function () {
      refreshAll().catch(function (e) { SR.flash(e, true); });
    };
    const btnCut = document.getElementById("btn-cut-refresh");
    if (btnCut) btnCut.onclick = function () {
      loadCutStatus().catch(function (e) { SR.flash(e, true); });
    };
    const btnDrawer = document.getElementById("btn-drawer-refresh");
    if (btnDrawer) btnDrawer.onclick = function () {
      loadDrawer().catch(function (e) { SR.flash(e, true); });
    };
    const form = document.getElementById("action-form");
    if (form) form.onsubmit = async function (e) {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach(function (v, k) { body[k] = v; });
        await SR.post(api, body);
        SR.flash(title + "已挂预挂签（未切读前不出正式集合）", false);
        e.target.reset();
        await refreshAll();
      } catch (ex) { SR.flash(ex, true); }
    };
    const btnCross = document.getElementById("btn-cross");
    if (btnCross) btnCross.onclick = async function () {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await SR.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        SR.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { SR.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async function () {
      try {
        await SR.boot(title);
        canWrite = !!(SR.user && SR.user.role === "dispatcher");
        await refreshAll();
      } catch (e) { SR.flash(e, true); }
    }, 50);
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
