// 背景工作進度：每秒查一次，完成後自動前往結果頁
function pollJob(id) {
  const log = document.getElementById("log");
  const status = document.getElementById("status");
  async function tick() {
    try {
      const r = await fetch(`/job/${id}?format=json`, {cache: "no-store"});
      const j = await r.json();
      log.textContent = j.log.join("\n");
      log.scrollTop = log.scrollHeight;
      if (j.status === "done") { location.href = j.result_url; return; }
      if (j.status === "error") { location.reload(); return; }
    } catch (e) {
      status.textContent = "暫時連不到程式，請確認黑色視窗還開著。";
    }
    setTimeout(tick, 1000);
  }
  tick();
}

// IAST 特殊字母按鈕：插入到最近一次點選的輸入框
let lastInput = null;
document.addEventListener("focusin", (e) => {
  if (e.target.matches("input.iast-input")) lastInput = e.target;
});
document.addEventListener("click", (e) => {
  const b = e.target.closest(".keys button");
  if (!b) return;
  e.preventDefault();
  const box = b.closest("form").querySelector("input.iast-input") || lastInput;
  if (!box) return;
  const s = box.selectionStart ?? box.value.length, t = box.selectionEnd ?? box.value.length;
  box.value = box.value.slice(0, s) + b.textContent + box.value.slice(t);
  box.focus();
  box.setSelectionRange(s + b.textContent.length, s + b.textContent.length);
});

// 勾選版本：全選／全不選
function toggleAll(name, on) {
  document.querySelectorAll(`input[name="${name}"]`).forEach((c) => (c.checked = on));
}

// 送出後按鈕變灰，避免重複送出
document.addEventListener("submit", (e) => {
  const btn = e.target.querySelector("button[type=submit]:not([name])");
  if (btn && e.target.dataset.busy) { btn.disabled = true; btn.textContent = e.target.dataset.busy; }
});

// 咒語頁的顯示選項：記在瀏覽器裡，下次打開維持一樣
(function () {
  const chant = document.getElementById("chant");
  const bar = document.getElementById("viewbar");
  if (!chant || !bar) return;
  const KEY = "mantra.view";
  let v = {hz: false, zy: false, deva: false, sidd: false, tr: false, pos: true, layout: "lines", size: 1.45};
  try { Object.assign(v, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}
  function apply() {
    for (const k of ["hz", "zy", "deva", "sidd", "tr", "pos"]) {
      chant.classList.toggle("show-" + k, !!v[k]);
      bar.querySelector(`[data-show="${k}"]`).classList.toggle("on", !!v[k]);
    }
    chant.classList.toggle("flow", v.layout === "flow");
    chant.classList.toggle("stacked", ["hz", "zy", "deva", "sidd", "tr"].some((k) => v[k]));
    bar.querySelectorAll("[data-layout]").forEach((b) => b.classList.toggle("on", b.dataset.layout === v.layout));
    chant.style.setProperty("--fs", v.size + "rem");
    localStorage.setItem(KEY, JSON.stringify(v));
  }
  bar.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.show) v[b.dataset.show] = !v[b.dataset.show];
    if (b.dataset.layout) v.layout = b.dataset.layout;
    if (b.dataset.size) v.size = Math.min(3, Math.max(0.9, +(v.size + 0.15 * b.dataset.size).toFixed(2)));
    if (b.id === "collapse-all") chant.querySelectorAll("details[open]").forEach((d) => (d.open = false));
    apply();
  });
  function markFlow() {
    chant.querySelectorAll(".fs").forEach((a) => a.classList.toggle("on", document.getElementById(a.dataset.seg).open));
  }
  chant.addEventListener("toggle", markFlow, true);
  chant.addEventListener("click", (e) => {
    const f = e.target.closest(".fs");
    if (f) {
      e.preventDefault();
      const d = document.getElementById(f.dataset.seg);
      d.open = !d.open;
      if (d.open) d.scrollIntoView({block: "nearest", behavior: "smooth"});
      return;
    }
    const c = e.target.closest("[data-close]");
    if (!c) return;
    e.preventDefault();
    const d = c.closest("details.line");
    d.open = false;
    d.scrollIntoView({block: "nearest"});
  });
  // 從修正、解說回來時，自動展開那一句
  if (location.hash.startsWith("#seg-")) {
    const d = document.getElementById(location.hash.slice(1));
    if (d) { d.open = true; setTimeout(() => d.scrollIntoView({block: "start"}), 50); }
  }
  apply();
})();
