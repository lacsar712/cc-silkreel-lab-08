/* 缫丝茧检台 · 小籰成绞
 * SR08：小籰页联读公检标签必须跟随唯一活跃读轨；
 * cut-status.false_green（预挂与正式双轨并存而读轨未切）时显式红牌，
 * 不得把双轨并读当成“已切齐套”的假绿。
 */
(function () {
  const api = "/api/reels";
  const title = "小籰成绞";

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function chip(text, kind) {
    return '<span class="chip ' + (kind || "") + '">' + esc(text) + "</span>";
  }

  async function loadCutTrack() {
    const box = document.getElementById("cut-track-box");
    if (!box) return;
    try {
      const st = await SR.get("/api/tags/cut-status");
      const trackLabel = st.active_track === "formal"
        ? "正式签集合 qc_tag_formal（小籰联读对外口径）"
        : "预挂集合 qc_tag（小籰当前只应见预挂）";
      let banner;
      if (st.false_green) {
        banner = '<div class="flash err">⚠ 切读假绿：检测到正式侧已存在 ' + st.formal_total +
          " 行而读轨未切（半切键：" + esc((st.half_cut_keys || []).join("、") || "—") +
          "）。本页联读仍只取活跃轨，禁止并读两轨后报齐套。</div>";
      } else if (st.cut_complete) {
        banner = '<div class="flash" style="background:#2f4a2c">✓ 标签已切读正式集合，小籰联读与出厂列表同轨。</div>';
      } else {
        banner = '<div class="flash">切读未完成：公检台升正后此处将切换到正式签集合。</div>';
      }
      box.innerHTML =
        '<div class="cut-row">' +
        chip("读轨：" + trackLabel, st.cut_complete ? "ok" : "warn") +
        chip(st.cut_complete ? "tags_cut 门闩通过" : "tags_cut 门闩阻断", st.cut_complete ? "ok" : "warn") +
        (st.false_green ? chip("双轨假绿", "warn") : "") +
        "</div>" +
        '<p class="muted">cut_id=' + esc(st.cut_id || "—") + " · 预挂 " + st.pre_count +
        "（只读 " + st.pre_drawer_readonly_count + "）· 正式活 " + st.formal_live_count +
        " / 影子 " + st.shadow_count + "</p>" + banner;
    } catch (e) {
      box.textContent = "切读轨道加载失败：" + (e.message || e);
    }
  }

  async function refresh() {
    const rows = await SR.get(api);
    SR.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await SR.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }

  function bind() {
    SR.wireChrome();
    document.getElementById("btn-refresh").onclick = () =>
      Promise.allSettled([refresh(), loadCutTrack()]).catch((e) => SR.flash(e, true));
    const cutBtn = document.getElementById("btn-cut-refresh");
    if (cutBtn) cutBtn.onclick = () => loadCutTrack().catch((e) => SR.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await SR.post(api, body);
        SR.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { SR.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await SR.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        SR.renderReadiness(document.getElementById("readiness-box"), out.readiness);
        await loadCutTrack();
      } catch (ex) { SR.flash(ex, true); }
    };
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await SR.boot(title);
        await Promise.allSettled([refresh(), loadCutTrack()]);
      } catch (e) { SR.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
