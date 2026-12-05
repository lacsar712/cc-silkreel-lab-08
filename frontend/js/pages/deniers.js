/* 缫丝茧检台 · 纤度检定 */
(function () {
  const api = "/api/deniers";
  const title = "纤度检定";
  async function refresh() {
    const rows = await SR.get(api);
    SR.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await SR.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
  }
  function bind() {
    SR.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => SR.flash(e, true));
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
      } catch (ex) { SR.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await SR.boot(title); await refresh(); }
      catch (e) { SR.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
