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
  let v = {hz: false, zy: false, deva: false, sidd: false, tr: false, layout: "lines", size: 1.45};
  try { Object.assign(v, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}
  function apply() {
    for (const k of ["hz", "zy", "deva", "sidd", "tr"]) {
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
  // 寬螢幕：點一句，分析搬到右邊欄；窄螢幕：照舊在那一句下面展開
  const side = document.getElementById("side");
  // 右欄要停在「顯示」工具列下面：依工具列實際高度（會因視窗寬度換行而變）計算
  function setStick() {
    const top = parseFloat(getComputedStyle(bar).top) || 0;
    document.documentElement.style.setProperty("--stick", top + bar.offsetHeight + "px");
  }
  setStick();
  window.addEventListener("resize", () => { setStick(); place(); });
  if (window.ResizeObserver) new ResizeObserver(setStick).observe(bar);
  const wide = window.matchMedia("(min-width: 1000px)");
  let cur = null;
  function release() {
    if (!cur) return;
    cur.classList.remove("sel");
    if (cur._detail) cur.appendChild(cur._detail);
    cur = null;
    side.classList.remove("has");
    side.style.paddingTop = "";
  }
  // 右欄不另外捲動：分析內容從被點那一句的高度開始，跟著整頁一起捲
  function place() {
    if (!cur || !wide.matches) { side.style.paddingTop = ""; return; }
    const anchor = chant.classList.contains("flow")
      ? chant.querySelector(`.fs[data-seg="${cur.id}"]`) : cur;
    const off = anchor.getBoundingClientRect().top - side.getBoundingClientRect().top;
    side.style.paddingTop = Math.max(0, off) + "px";
  }
  function select(d, scroll) {
    if (cur === d) { release(); markFlow(); return; }
    release();
    d.open = false;
    d._detail = d._detail || d.querySelector(".detail");
    if (!d._detail) return;
    side.appendChild(d._detail);
    side.classList.add("has");
    d.classList.add("sel");
    cur = d;
    history.replaceState(null, "", "#" + d.id);
    markFlow();
    place();
    // 分析的開頭若不在畫面內，捲過去讓它露出來
    const r = d._detail.getBoundingClientRect();
    const stick = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--stick")) || 0;
    if (scroll) d.scrollIntoView({block: "start"});
    else if (r.top < stick || r.top > innerHeight * 0.45) {
      // 點的句子在畫面下半部：把它捲到工具列下面，分析就有足夠空間顯示
      const a = chant.classList.contains("flow") ? chant.querySelector(`.fs[data-seg="${d.id}"]`) : d;
      a.scrollIntoView({block: "start", behavior: "smooth"});
    }
  }
  function markFlow() {
    chant.querySelectorAll(".fs").forEach((a) => {
      const d = document.getElementById(a.dataset.seg);
      a.classList.toggle("on", d.open || d === cur);
    });
  }
  wide.addEventListener("change", () => {
    if (!wide.matches && cur) { const d = cur; release(); d.open = true; }
  });
  chant.addEventListener("toggle", markFlow, true);
  document.addEventListener("click", (e) => {
    const sm = e.target.closest("#chant .line>summary");
    if (sm && wide.matches) { e.preventDefault(); select(sm.parentElement); return; }
    const f = e.target.closest("#chant .fs");
    if (f) {
      e.preventDefault();
      const d = document.getElementById(f.dataset.seg);
      if (wide.matches) { select(d); return; }
      d.open = !d.open;
      if (d.open) d.scrollIntoView({block: "nearest", behavior: "smooth"});
      return;
    }
    const c = e.target.closest("[data-close]");
    if (!c) return;
    e.preventDefault();
    if (cur && side.contains(c)) { release(); markFlow(); return; }
    const d = c.closest("details.line");
    d.open = false;
    d.scrollIntoView({block: "nearest"});
  });
  bar.addEventListener("click", (e) => { if (e.target.id === "collapse-all") { release(); markFlow(); } else place(); });
  window.addEventListener("load", place);
  // 從修正、解說回來時，自動顯示那一句
  if (location.hash.startsWith("#seg-")) {
    const d = document.getElementById(location.hash.slice(1));
    if (d) {
      if (wide.matches) select(d, true);
      else { d.open = true; setTimeout(() => d.scrollIntoView({block: "start"}), 50); }
    }
  }
  apply();
})();
