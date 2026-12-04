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
