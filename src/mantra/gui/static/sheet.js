// 工作表：仿 Excel 的操作。點一格選取、Enter／連點兩下編輯、方向鍵移動，修改自動存檔。
(function () {
  const wrap = document.getElementById("swrap");
  const side = document.getElementById("sside");
  const bar = document.getElementById("sbar");
  if (!wrap || !bar) return;
  const editor = document.getElementById("ceditor");
  const toast = document.getElementById("toast");
  const mid = () => document.getElementById("sheet").dataset.m;
  const KEY = "mantra.sheet." + document.getElementById("sheet").dataset.m;
  let view = {preset: "all", hidden: [], sub: {zy: false, deva: false, sidd: false}, size: 1, side: true};
  try { Object.assign(view, JSON.parse(localStorage.getItem(KEY) || "{}")); } catch (e) {}
  let sel = null;          // 目前選取的格子 <td>
  let editing = null;      // 正在編輯的格子
  const undo = [];         // [{row, col, text}] 或 [{snap}]（結構性動作的復原點）

  // ---- 小工具 ---------------------------------------------------------------
  function say(msg, bad) {
    toast.textContent = msg;
    toast.className = "toast" + (bad ? " bad" : "");
    toast.hidden = false;
    clearTimeout(say.t);
    say.t = setTimeout(() => (toast.hidden = true), bad ? 5000 : 1800);
  }
  async function post(url, data) {
    const body = new URLSearchParams(data);
    const r = await fetch(url, {method: "POST", body, headers: {"Content-Type": "application/x-www-form-urlencoded"}});
    return r.json();
  }
  async function op(o) {
    const res = await post(`/m/${mid()}/sheet/op`, {json: JSON.stringify(o)});
    if (!res.ok) { say(res.error || "沒有成功", true); return null; }
    if (res.undo) { undo.push({snap: res.undo}); if (undo.length > 100) undo.shift(); }
    return res;
  }
  const rowOf = (td) => td && td.closest("tr").dataset.r;
  const colOf = (td) => td && td.dataset.c;
  const cellText = (td) => (td.querySelector(".ct") || td).textContent;

  // ---- 版面：模式、欄位顯示、字級、側欄 ----------------------------------------
  const colsAll = () => [...document.querySelectorAll("#sheet thead th[data-c]")];
  function presetHidden(p) {
    const ths = colsAll();
    if (p === "chant") return ths.filter((t) => t.dataset.kind !== "iast").map((t) => t.dataset.c);
    if (p === "compare") return ths.filter((t) => !["iast", "version"].includes(t.dataset.kind)).map((t) => t.dataset.c);
    return [];
  }
  function apply() {
    const hidden = new Set(view.preset === "custom" ? view.hidden : presetHidden(view.preset));
    let css = [...hidden].map((c) => `#sheet [data-c="${c}"]{display:none}`).join("\n");
    document.getElementById("colvis-style")?.remove();
    const st = document.createElement("style");
    st.id = "colvis-style";
    st.textContent = css;
    document.head.appendChild(st);
    document.querySelectorAll("[data-colvis]").forEach((cb) => (cb.checked = !hidden.has(cb.dataset.colvis)));
    bar.querySelectorAll("[data-preset]").forEach((b) => b.classList.toggle("on", b.dataset.preset === view.preset));
    for (const k of ["zy", "deva", "sidd"]) {
      document.body.classList.toggle("sub-" + k, !!view.sub[k]);
      bar.querySelector(`[data-sub="${k}"]`).classList.toggle("on", !!view.sub[k]);
    }
    document.body.classList.toggle("chantmode", view.preset === "chant");
    document.documentElement.style.setProperty("--sfs", view.size);
    document.getElementById("ssplit").classList.toggle("noside", !view.side);
    document.getElementById("sidetoggle").classList.toggle("on", !!view.side);
    localStorage.setItem(KEY, JSON.stringify(view));
    layout();
  }
  function layout() {
    const split = document.getElementById("ssplit");
    const h = window.innerHeight - split.getBoundingClientRect().top - 8;
    split.style.height = Math.max(260, h) + "px";
  }
  window.addEventListener("resize", layout);

  bar.addEventListener("click", (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.preset) { view.preset = b.dataset.preset; view.hidden = presetHidden(b.dataset.preset); }
    if (b.dataset.sub) view.sub[b.dataset.sub] = !view.sub[b.dataset.sub];
    if (b.dataset.size) view.size = Math.min(2, Math.max(0.7, +(view.size + 0.1 * b.dataset.size).toFixed(2)));
    if (b.id === "sidetoggle") view.side = !view.side;
    if (b.dataset.op) return rowOp(b.dataset.op);
    apply();
  });
  document.getElementById("colmenu").addEventListener("change", (e) => {
    const cb = e.target.closest("[data-colvis]");
    if (!cb) return;
    const hidden = new Set(view.preset === "custom" ? view.hidden : presetHidden(view.preset));
    cb.checked ? hidden.delete(cb.dataset.colvis) : hidden.add(cb.dataset.colvis);
    view.preset = "custom";
    view.hidden = [...hidden];
    apply();
  });
  document.getElementById("addcol").addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(e.target);
    if (await op({op: "add_col", title: f.get("title"), kind: f.get("kind")})) location.reload();
  });

  // ---- 選取與編輯 -----------------------------------------------------------
  function select(td, scroll = true) {
    if (!td) return;
    if (sel) sel.classList.remove("sel");
    document.querySelectorAll("#sheet tr.selrow").forEach((t) => t.classList.remove("selrow"));
    sel = td;
    td.classList.add("sel");
    td.closest("tr").classList.add("selrow");
    if (scroll) td.scrollIntoView({block: "nearest", inline: "nearest"});
    loadPanel(rowOf(td));
  }
  function startEdit(td) {
    if (!td || !td.classList.contains("cell")) return;
    finishEdit(true);
    editing = td;
    const r = td.getBoundingClientRect();
    editor.value = cellText(td);
    editor.hidden = false;
    Object.assign(editor.style, {left: r.left + "px", top: r.top + "px", width: Math.max(r.width, 160) + "px",
      minHeight: Math.max(r.height, 40) + "px"});
    editor.className = "ceditor" + (td.classList.contains("k-iast") ? " iast" : "");
    editor.focus();
    editor.setSelectionRange(editor.value.length, editor.value.length);
  }
  async function finishEdit(save) {
    if (!editing) return;
    const td = editing;
    editing = null;
    editor.hidden = true;
    if (!save) return td.focus?.();
    const text = editor.value.replace(/\s+$/, "");
    const before = cellText(td);
    if (text === before) return;
    await setCell(td, text, before);
  }
  async function setCell(td, text, before) {
    const row = rowOf(td), col = colOf(td);
    const res = await op({op: "set", row, col, text});
    if (!res) return;
    undo.push({row, col, text: before});
    if (undo.length > 100) undo.shift();
    if (res.html !== undefined) td.innerHTML = res.html;
    else (td.querySelector(".ct") || td).textContent = res.text ?? text;
    td.classList.toggle("dash", (res.text ?? text) === "-");
    if (res.ai !== undefined) { td.classList.toggle("ai-filled", res.ai === "filled"); td.classList.toggle("ai-diff", res.ai === "diff"); }
    say("已存檔");
    if (sel === td) loadPanel(row);
  }
  editor.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { e.preventDefault(); finishEdit(false); }
    else if (e.key === "Enter" && !e.shiftKey && !e.altKey && !e.isComposing) {
      e.preventDefault();
      const td = editing;
      finishEdit(true).then(() => select(move(td, 1, 0)));
    } else if (e.key === "Tab") {
      e.preventDefault();
      const td = editing;
      finishEdit(true).then(() => select(move(td, 0, e.shiftKey ? -1 : 1)));
    }
  });
  editor.addEventListener("blur", () => finishEdit(true));
  // IAST 字母小工具：沒有輸入框在用時，插入到選取的格子（自動開始編輯）
  window.mantraIastTarget = () => { if (!editing && sel) startEdit(sel); return editing ? editor : null; };
  wrap.addEventListener("scroll", () => { if (editing) finishEdit(true); });

  // 方向鍵移動：用畫面位置找鄰格（合併儲存格也能正確移動）
  function visibleCells() { return [...document.querySelectorAll("#sheet td.cell")].filter((t) => t.offsetParent); }
  function move(td, dy, dx) {
    if (!td) return td;
    const r = td.getBoundingClientRect();
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
    let best = null, bestD = Infinity;
    for (const t of visibleCells()) {
      if (t === td) continue;
      const q = t.getBoundingClientRect();
      if (dy > 0 && !(q.top >= r.bottom - 2 && q.left <= cx && q.right >= cx)) continue;
      if (dy < 0 && !(q.bottom <= r.top + 2 && q.left <= cx && q.right >= cx)) continue;
      if (dx > 0 && !(q.left >= r.right - 2 && q.top <= cy && q.bottom >= cy)) continue;
      if (dx < 0 && !(q.right <= r.left + 2 && q.top <= cy && q.bottom >= cy)) continue;
      const d = Math.abs(q.top - r.top) + Math.abs(q.left - r.left);
      if (d < bestD) { bestD = d; best = t; }
    }
    return best || td;
  }

  wrap.addEventListener("click", (e) => {
    const td = e.target.closest("td.cell");
    if (td) return select(td, false);
    const no = e.target.closest("td.no");
    if (no) return select(no.closest("tr").querySelector("td.cell"), false);
    const sec = e.target.closest("td.sec");
    if (sec) return sectionDialog(sec.dataset.sec, sec.textContent.trim());
    const th = e.target.closest("th[data-c]");
    if (th && !e.target.classList.contains("rz")) return colDialog(th);
  });
  wrap.addEventListener("dblclick", (e) => {
    const td = e.target.closest("td.cell");
    if (td) { select(td, false); startEdit(td); }
  });
  document.addEventListener("keydown", (e) => {
    if (editing || !sel) return;
    if (e.target.closest("input, textarea, select, [contenteditable]")) return;
    const k = e.key;
    if (k === "ArrowDown") { e.preventDefault(); select(move(sel, 1, 0)); }
    else if (k === "ArrowUp") { e.preventDefault(); select(move(sel, -1, 0)); }
    else if (k === "ArrowRight" || (k === "Tab" && !e.shiftKey)) { e.preventDefault(); select(move(sel, 0, 1)); }
    else if (k === "ArrowLeft" || (k === "Tab" && e.shiftKey)) { e.preventDefault(); select(move(sel, 0, -1)); }
    else if (k === "Enter" || k === "F2") { e.preventDefault(); startEdit(sel); }
    else if ((e.ctrlKey || e.metaKey) && k.toLowerCase() === "z") { e.preventDefault(); undoLast(); }
    else if ((e.ctrlKey || e.metaKey) && k.toLowerCase() === "c") { navigator.clipboard?.writeText(cellText(sel)); say("已複製"); }
    else if ((e.ctrlKey || e.metaKey) && k.toLowerCase() === "v") {
      e.preventDefault();
      navigator.clipboard?.readText().then((t) => setCell(sel, t.replace(/\s+$/, ""), cellText(sel)));
    } else if (k === "Delete") {
      e.preventDefault();
      if (cellText(sel)) setCell(sel, "", cellText(sel));
    } else if (k.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) {
      startEdit(sel);  // 直接打字就開始編輯（接在原本文字後面）
    }
  });
  async function undoLast() {
    const u = undo.pop();
    if (!u) return say("沒有可以復原的修改");
    if (u.snap) {
      const keep = sel ? {row: rowOf(sel), col: colOf(sel)} : null;
      const res = await op({op: "undo", snap: u.snap});
      if (res) { await reloadGrid(keep); say("已復原"); }
      return;
    }
    const td = document.querySelector(`#sheet tr[data-r="${u.row}"] td[data-c="${u.col}"]`);
    const res = await op({op: "set", row: u.row, col: u.col, text: u.text});
    if (res && td) {
      if (res.html !== undefined) td.innerHTML = res.html; else (td.querySelector(".ct") || td).textContent = u.text;
      select(td);
      say("已復原");
    }
  }

  // ---- 列與格的操作 -----------------------------------------------------------
  async function reloadGrid(keep) {
    const st = wrap.scrollTop, sl = wrap.scrollLeft;
    const html = await (await fetch(`/m/${mid()}/sheet/grid`)).text();
    wrap.innerHTML = html;
    wrap.scrollTop = st; wrap.scrollLeft = sl;
    apply();
    if (keep) {
      const td = document.querySelector(`#sheet tr[data-r="${keep.row}"] td[data-c="${keep.col}"]`) ||
                 document.querySelector(`#sheet tr[data-r="${keep.row}"] td.cell`);
      if (td) select(td, false);
    }
  }
  async function rowOp(kind) {
    if (!sel) return say("請先點一格", true);
    const row = rowOf(sel), col = colOf(sel);
    if (kind === "section") {
      const cur = sectionOf(sel.closest("tr"));
      return sectionDialog(row, cur);
    }
    if (kind === "delete_row" && !confirm("刪除這一列？（可以在右側「修改紀錄」看到刪掉的內容）")) return;
    const res = await op({op: kind, row, col});
    if (!res) return;
    let keep = {row, col};
    if (kind === "insert_below") {
      await reloadGrid(null);
      const tr = document.querySelector(`#sheet tr[data-r="${row}"]`);
      const nxt = tr && tr.nextElementSibling;
      if (nxt) select(nxt.querySelector(`td[data-c="${col}"]`) || nxt.querySelector("td.cell"), true);
      return;
    }
    if (kind === "delete_row") keep = null;
    await reloadGrid(keep);
    say({insert_above: "已插入一列", merge_rows: "已併入下一列", delete_row: "已刪除", merge_down: "已合併",
         unmerge: "已取消合併"}[kind] || "完成");
  }
  function sectionOf(tr) {
    let t = tr;
    while (t) {
      const s = t.querySelector("td.sec");
      if (s) return s.textContent.trim();
      t = t.previousElementSibling;
    }
    return "";
  }
  async function sectionDialog(row, cur) {
    const name = prompt("從這一列開始的段落名稱（清空＝併入上一個段落）：", cur || "");
    if (name === null) return;
    if (await op({op: "section", row, text: name})) reloadGrid(sel ? {row: rowOf(sel), col: colOf(sel)} : null);
  }
  async function colDialog(th) {
    const c = th.dataset.c;
    const title = th.querySelector(".ht").textContent;
    const act = prompt(`欄「${title}」\n輸入新的欄名來改名；\n或輸入：< 左移、> 右移、hide 隱藏、delete 刪除這一欄`, title);
    if (act === null || act === title) return;
    let res;
    if (act === "<" || act === ">") res = await op({op: "move_col", col: c, dir: act === ">" ? "right" : "left"});
    else if (act === "hide") {
      view.preset = "custom";
      view.hidden = [...new Set([...(view.hidden || []), c])];
      return apply();
    } else if (act === "delete") {
      if (!confirm(`刪除整欄「${title}」？刪除前會自動備份整張表，可以在「⋯ → 備份」還原。`)) return;
      res = await op({op: "delete_col", col: c});
    } else res = await op({op: "rename_col", col: c, title: act});
    if (res) location.reload();
  }

  // 拖曳欄寬
  wrap.addEventListener("mousedown", (e) => {
    const h = e.target.closest(".rz");
    if (!h) return;
    e.preventDefault();
    const th = h.closest("th");
    const colEl = document.querySelector(`#sheet col[data-c="${th.dataset.c}"]`);
    const x0 = e.clientX, w0 = th.getBoundingClientRect().width;
    const mv = (ev) => { colEl.style.width = Math.max(50, w0 + ev.clientX - x0) + "px"; };
    const up = () => {
      document.removeEventListener("mousemove", mv);
      document.removeEventListener("mouseup", up);
      op({op: "width", col: th.dataset.c, width: parseInt(colEl.style.width)});
    };
    document.addEventListener("mousemove", mv);
    document.addEventListener("mouseup", up);
  });

  // ---- 右側面板 -------------------------------------------------------------
  let panelRow = null;
  async function loadPanel(row) {
    if (!view.side || !row) return;
    if (panelRow === row && !loadPanel.force) return;
    loadPanel.force = false;
    panelRow = row;
    showTab("row");
    const pane = document.getElementById("rowpane");
    pane.innerHTML = '<p class="muted">讀取中…</p>';
    const html = await (await fetch(`/sheet/row/${row}`)).text();
    if (panelRow === row) { pane.innerHTML = html; pane.scrollTop = 0; side.scrollTop = 0; }
  }
  async function refreshMark(row) {
    // Claude 的結果可能讓「≠」標記改變：重新載入表格（保留捲動位置與選取）
    await reloadGrid(sel ? {row: rowOf(sel), col: colOf(sel)} : {row, col: null});
  }
  // 工具列「Claude 還原」：只有一列時直接在右側做，其他範圍交給背景工作
  const aiform = document.getElementById("aiform");
  if (aiform) aiform.addEventListener("submit", (e) => {
    const mode = (e.submitter && e.submitter.dataset.mode) || "chat";
    const radio = aiform.querySelector("input[name=scope]:checked");
    const scope = radio.value;
    if ((scope === "row" || scope === "section") && !sel) { e.preventDefault(); return say("請先點一格，選好要還原的列", true); }
    const full = scope === "row" ? "row:" + rowOf(sel) : scope === "section" ? "section:" + rowOf(sel) : scope;
    if (mode === "chat") {
      e.preventDefault();
      const redo = aiform.querySelector("input[name=redo]").checked ? "1" : "";
      location.href = `/m/${mid()}/sheet/chat?` + new URLSearchParams({scope: full, redo: scope === "row" ? "1" : redo});
      return;
    }
    if (scope === "row") {
      e.preventDefault();
      aiform.closest("details").open = false;
      if (!view.side) document.getElementById("sidetoggle").click();
      let tries = 0;
      const go = () => { const b = side.querySelector(`[data-ai="${rowOf(sel)}"]`); if (b) b.click(); else if (tries++ < 25) setTimeout(go, 200); };
      loadPanel.force = true; loadPanel(rowOf(sel)).then(go);
      return;
    }
    radio.value = full;
    if (!confirm(scope === "all" ? "用 API 請 Claude 還原全部的列？列數多時會花一些時間與 API 額度。" : "用 API 請 Claude 還原？會在背景進行。")) {
      e.preventDefault(); radio.value = scope;
    }
  });
  function showTab(name) {
    side.querySelectorAll("[data-tab]").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
    side.querySelectorAll("[data-pane]").forEach((p) => (p.hidden = p.dataset.pane !== name));
  }
  side.addEventListener("click", async (e) => {
    const tab = e.target.closest("[data-tab]");
    if (tab) return showTab(tab.dataset.tab);
    const g = e.target.closest("[data-guess]");
    if (g) {
      const out = side.querySelector(`[data-guess-out="${g.dataset.guess}"]`);
      out.innerHTML = '<span class="muted">推測中…</span>';
      out.innerHTML = await (await fetch(`/sheet/row/${panelRow}/guess?col=${g.dataset.guess}`)).text();
      return;
    }
    const f = e.target.closest("[data-fill]");
    if (f) {
      const td = document.querySelector(`#sheet tr[data-r="${panelRow}"] td.k-iast`) ||
        [...document.querySelectorAll("#sheet td.k-iast")].find((t) => t.closest("tr").dataset.r === panelRow);
      if (!td) return say("這一列的 IAST 格被合併了，請直接編輯合併格", true);
      const before = cellText(td);
      if (before && !confirm(`把 IAST 從\n${before}\n換成\n${f.dataset.fill}？（可以按 Ctrl+Z 復原）`)) return;
      await setCell(td, f.dataset.fill, before);
      loadPanel.force = true;
      return loadPanel(panelRow);
    }
    const ai = e.target.closest("[data-ai]");
    if (ai) {
      ai.disabled = true; ai.textContent = "Claude 還原中…（約 10–30 秒）";
      const res = await post(`/sheet/row/${ai.dataset.ai}/ai`, {});
      if (!res.ok) { say(res.error || "沒有成功", true); ai.disabled = false; ai.textContent = "請 Claude 還原這一列"; return; }
      await refreshMark(ai.dataset.ai);
      loadPanel.force = true;
      return loadPanel(panelRow);
    }
    const ex = e.target.closest("[data-explain]");
    if (ex) {
      ex.disabled = true; ex.textContent = "Claude 解說中…（約半分鐘）";
      const res = await post(`/sheet/row/${ex.dataset.explain}/explain`, {});
      if (!res.ok) { say(res.error || "沒有成功", true); ex.disabled = false; ex.textContent = "請 Claude 解說這一列"; return; }
      loadPanel.force = true;
      return loadPanel(panelRow);
    }
  });

  apply();
  const first = document.querySelector("#sheet td.cell");
  if (location.hash.startsWith("#r")) select(document.querySelector(`#sheet tr[data-r="${location.hash.slice(2)}"] td.cell`));
  else if (first && view.side) loadPanel(rowOf(first));
})();
