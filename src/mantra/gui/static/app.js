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
  // 寬螢幕：整頁不捲動，左右兩欄各自捲動。兩欄的高度＝視窗剩下的高度
  const split = document.getElementById("split2");
  const paneL = document.getElementById("paneL");
  function layout() {
    const on = wide.matches;
    document.body.classList.toggle("appmode", on);
    if (!on) return;
    window.scrollTo(0, 0);
    const h = window.innerHeight - split.getBoundingClientRect().top - 12;
    document.documentElement.style.setProperty("--paneh", Math.max(240, h) + "px");
  }
  const wide = window.matchMedia("(min-width: 1000px)");
  layout();
  window.addEventListener("resize", layout);
  window.addEventListener("load", layout);
  if (window.ResizeObserver) new ResizeObserver(layout).observe(bar);
  let cur = null;
  function release() {
    if (!cur) return;
    cur.classList.remove("sel");
    if (cur._detail) cur.appendChild(cur._detail);
    cur = null;
    side.classList.remove("has");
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
    side.scrollTop = 0;  // 新的一句從右欄最上面開始看
    const a = chant.classList.contains("flow") ? chant.querySelector(`.fs[data-seg="${d.id}"]`) : d;
    if (scroll) { a.scrollIntoView({block: "start"}); if (wide.matches) window.scrollTo(0, 0); }
  }
  function markFlow() {
    chant.querySelectorAll(".fs").forEach((a) => {
      const d = document.getElementById(a.dataset.seg);
      a.classList.toggle("on", d.open || d === cur);
    });
  }
  wide.addEventListener("change", () => {
    layout();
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
  bar.addEventListener("click", (e) => { if (e.target.id === "collapse-all") { release(); markFlow(); } });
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

// ---- IAST 字母輸入小工具：任何輸入框都能用 --------------------------------------
// 1) 右下角「ā」按鈕打開字母盤，點一下就插入到游標位置（游標不會跑掉）。
// 2) 快速鍵：在輸入框打一個字母後按 Ctrl+;（分號），會依序換成帶符號的字母，例如 a→ā、s→ś→ṣ→s。
(function () {
  const LETTERS = ["ā", "ī", "ū", "ṛ", "ṝ", "ḷ", "ḹ", "ṃ", "ḥ", "ṅ", "ñ", "ṭ", "ḍ", "ṇ", "ś", "ṣ", "ṁ", "'"];
  const CYCLE = {a: "ā", ā: "a", i: "ī", ī: "i", u: "ū", ū: "u", r: "ṛ", ṛ: "ṝ", ṝ: "r", l: "ḷ", ḷ: "ḹ", ḹ: "l",
    m: "ṃ", ṃ: "ṁ", ṁ: "m", h: "ḥ", ḥ: "h", n: "ṅ", ṅ: "ñ", ñ: "ṇ", ṇ: "n", t: "ṭ", ṭ: "t", d: "ḍ", ḍ: "d",
    s: "ś", ś: "ṣ", ṣ: "s"};
  const isField = (el) => el && ((el.tagName === "TEXTAREA" && !el.readOnly) ||
    (el.tagName === "INPUT" && /^(text|search|)$/.test(el.type || "") && !el.readOnly));
  let last = null;
  document.addEventListener("focusin", (e) => { if (isField(e.target)) last = e.target; });

  function target() {
    if (isField(document.activeElement)) return document.activeElement;
    if (window.mantraIastTarget) { const t = window.mantraIastTarget(); if (t) return t; }  // 工作表：選取的格子
    return last && document.body.contains(last) ? last : null;
  }
  function insert(el, text, replaceBefore = 0) {
    el.focus();
    const s = el.selectionStart ?? el.value.length, e = el.selectionEnd ?? s;
    el.setRangeText(text, s - replaceBefore, e, "end");
    el.dispatchEvent(new Event("input", {bubbles: true}));
  }
  function cycleBefore(el) {
    const s = el.selectionStart;
    if (s == null || s !== el.selectionEnd || s === 0) return false;
    const ch = el.value[s - 1], low = ch.toLowerCase(), up = ch !== low;
    const nx = CYCLE[low];
    if (!nx) return false;
    insert(el, up ? nx.toUpperCase() : nx, 1);
    return true;
  }
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey && !e.altKey && (e.key === ";" || e.code === "Semicolon") && isField(e.target)) {
      if (cycleBefore(e.target)) e.preventDefault();
    }
  }, true);

  const box = document.createElement("div");
  box.className = "iastpad";
  box.innerHTML = `<button type="button" class="ip-toggle" title="IAST 字母輸入（快速鍵：打字母後按 Ctrl+;）">ā</button>
    <div class="ip-body" hidden>
      <div class="ip-keys"></div>
      <div class="ip-foot"><button type="button" class="ip-shift" title="大寫">大寫</button>
        <span>先點要輸入的格子，再點字母。也可以打字母後按 <b>Ctrl+;</b> 換成帶符號的字母（a→ā、s→ś→ṣ）。</span></div>
    </div>`;
  const keys = box.querySelector(".ip-keys");
  let upper = false;
  function draw() {
    keys.innerHTML = LETTERS.map((c) => `<button type="button" data-ch="${c}">${upper ? c.toUpperCase() : c}</button>`).join("");
  }
  draw();
  // mousedown 不搶焦點：游標留在原本的輸入框
  box.addEventListener("mousedown", (e) => { if (e.target.closest("button")) e.preventDefault(); });
  box.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.classList.contains("ip-toggle")) {
      const body = box.querySelector(".ip-body");
      body.hidden = !body.hidden;
      localStorage.setItem("mantra.iastpad", body.hidden ? "" : "1");
      return;
    }
    if (b.classList.contains("ip-shift")) { upper = !upper; b.classList.toggle("on", upper); return draw(); }
    if (b.dataset.ch) {
      const el = target();
      if (!el) { b.blur(); return alert("請先點一下要輸入的欄位"); }
      insert(el, upper ? b.dataset.ch.toUpperCase() : b.dataset.ch);
    }
  });
  document.addEventListener("DOMContentLoaded", () => {
    document.body.appendChild(box);
    if (localStorage.getItem("mantra.iastpad")) box.querySelector(".ip-body").hidden = false;
  });
})();
