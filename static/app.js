{
const $=s=>document.querySelector(s);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const api=async(url,opt)=>{const r=await fetch(url,opt);if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||r.statusText);return r.json()};
const CONF=["","低","中","高"];
let DATA=null;

// 分頁
document.querySelectorAll("[data-tab]").forEach(b=>b.addEventListener("click",()=>{
 document.querySelectorAll("[data-tab]").forEach(x=>x.setAttribute("aria-selected",x===b));
 for(const t of ["curated","search","play"])$("#tab-"+t).hidden=t!==b.dataset.tab;}));

// 結果呈現
function render(){if(!DATA)return;const q=$("#q").value.trim().toLowerCase(),cf=+$("#cf").value,sd=$("#sDev").checked,ss=$("#sSid").checked,sz=$("#sZy").checked;
 const vis=DATA.rows.filter(r=>(!cf||(cf===1?r.confidence===1:r.confidence>=cf))&&(!q||(r.zh+r.iast+(r.words||[]).map(w=>w.form+w.grammar+w.meaning).join(" ")+r.note).toLowerCase().includes(q)));
 $("#list").innerHTML=vis.length?vis.map(r=>`<article class="ph"><div class="no">${r.n}</div><div>
  <div class="zh">${esc(r.zh)}${r.notes?.length?`<span class="auto">（${r.notes.map(n=>esc(n.text)).join("、")}）</span>`:""}</div>
  <div class="iast">${esc(r.iast)}<span class="conf c${r.confidence}">${CONF[r.confidence]}信心</span>${r.method==="auto"?`<span class="auto">自動初稿</span>`:""}</div>
  <div class="scr">${sd?`<span class="dev" lang="sa-Deva">${esc(r.scripts.deva)}</span>`:""}${ss?`<span class="sid" lang="sa-Sidd">${esc(r.scripts.siddham)}</span>`:""}${sz?`<span class="zy">${esc(r.scripts.zhuyin)}</span>`:""}</div></div>
  <details><summary>拆連音、詞性與各版本對照</summary>
  ${r.words?.length?`<table><thead><tr><th>詞</th><th>語法分析</th><th>意義</th></tr></thead><tbody>${r.words.map(w=>`<tr><td class="w">${esc(w.form)}</td><td>${esc(w.grammar)}</td><td>${esc(w.meaning)}</td></tr>`).join("")}</tbody></table>`:
   r.units?`<table><thead><tr><th>漢字</th><th>推定音節</th></tr></thead><tbody>${r.units.map(u=>`<tr><td>${esc(u[0])}</td><td class="w">${esc(u[1])}</td></tr>`).join("")}</tbody></table>`:""}
  <table class="vz"><tbody><tr><td>${esc(DATA.base.work)}（主）</td><td>${esc(r.zh)}</td></tr>${r.versions.map(v=>`<tr><td>${esc(v.work)}</td><td>${v.missing||!v.text?`<span class="merge">（無對應）</span>`:v.continued?`<span class="merge">↑ 與上句合併對應</span>`:esc(v.text)+(v.span>1?` <span class="merge">（對應本句起 ${v.span} 句）</span>`:"")}</td></tr>`).join("")}</tbody></table>
  ${r.note?`<p class="note">註：${esc(r.note)}</p>`:""}</details></article>`).join(""):`<div class="empty">沒有符合的句子。</div>`;}
["#q","#cf","#sDev","#sSid","#sZy"].forEach(s=>$(s).addEventListener("input",render));
let open=false;$("#openAll").addEventListener("click",()=>{open=!open;document.querySelectorAll("#list details").forEach(d=>d.open=open);$("#openAll").textContent=open?"全部收合":"全部展開"});
function show(d,title,basis){DATA=d;$("#result").hidden=false;$("#rTitle").textContent=title;$("#rBasis").textContent=basis||"";render();$("#result").scrollIntoView({behavior:"smooth"})}

// 校訂咒本
api("/api/curated").then(list=>{$("#curList").innerHTML=list.map(c=>`<button data-id="${esc(c.id)}"><span><b>${esc(c.title)}</b><br><small>${esc(c.work)}・${c.phrases} 句・含人工校訂</small></span></button>`).join("");
 $("#curList").querySelectorAll("button").forEach(b=>b.addEventListener("click",async()=>{b.disabled=true;b.querySelector("small").textContent="載入中，正在從 CBETA 抓取各版本…";
  try{const d=await api(`/api/curated/${encodeURIComponent(b.dataset.id)}`);show(d,d.meta.title,d.meta.basis)}catch(e){b.querySelector("small").textContent="載入失敗："+e.message}finally{b.disabled=false}}))});

// 從 CBETA 找咒語
let BASE=null;
$("#sForm").addEventListener("submit",async e=>{e.preventDefault();const q=$("#sQ").value.trim();if(!q)return;$("#sStatus").textContent="搜尋中…";$("#dList").innerHTML="";$("#vBox").hidden=true;
 try{const r=await api(`/api/search?q=${encodeURIComponent(q)}&rows=30`);$("#sStatus").textContent=`找到 ${r.num_found} 卷，選一卷看裡面的咒語：`;
  $("#sResults").innerHTML=r.results.map(x=>`<button data-w="${esc(x.work)}" data-j="${esc(x.juan)}"><span><b>${esc(x.work)} ${esc(x.title)}</b> 卷${esc(x.juan)}<br><small>${esc(x.byline)}・${esc(x.category)}・命中 ${esc(x.term_hits)} 次</small></span></button>`).join("");
  $("#sResults").querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>loadJuan(b.dataset.w,+b.dataset.j)))}catch(err){$("#sStatus").textContent="搜尋失敗："+err.message}});
async function loadJuan(w,j){$("#sStatus").textContent=`讀取 ${w} 卷${j}…`;try{const d=await api(`/api/dharanis?work=${encodeURIComponent(w)}&juan=${j}`);
 $("#sStatus").textContent=d.dharanis.length?`${d.title}：共 ${d.dharanis.length} 部咒，選一部：`:`${d.title} 這一卷沒有標記為咒文的段落。`;
 $("#dList").innerHTML=d.dharanis.map(g=>`<button data-i="${g.index}"><span><b>${esc(g.text.slice(0,40))}${g.text.length>40?"…":""}</b><br><small>${g.segments.length} 句・${esc(g.context)}</small></span></button>`).join("");
 $("#dList").querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{BASE={work:w,juan:j,index:+b.dataset.i};findVariants()}))}catch(e){$("#sStatus").textContent="讀取失敗："+e.message}}
async function findVariants(){$("#vBox").hidden=false;$("#vList").innerHTML=`<div class="status">正在用咒句到 CBETA 搜尋其他版本，可能要十幾秒…</div>`;
 const p=new URLSearchParams({work:BASE.work,juan:BASE.juan,index:BASE.index});if($("#vTitle").value.trim())p.set("title_query",$("#vTitle").value.trim());if($("#vExtra").value.trim())p.set("extra",$("#vExtra").value.trim());
 try{const r=await api("/api/variants?"+p);$("#vList").innerHTML=(r.variants.length?r.variants.map(v=>v.error?`<label><input type="checkbox" disabled><span>${esc(v.work)} 讀取失敗</span></label>`:`<label><input type="checkbox" data-w="${esc(v.work)}" data-j="${v.juan}" data-i="${v.dharani_index}" ${v.accepted?"checked":""}><span><b>${esc(v.work)} ${esc(v.title)}</b><br><small>${esc(v.byline)}・相似度 ${(v.score*100).toFixed(0)}%・${v.segments.length} 句・${esc(v.segments.slice(0,3).join(" "))}…</small></span></label>`).join(""):`<div class="status">沒找到其他版本，可用經題或經號再找。</div>`)+`<p class="note">搜尋探針：${r.probes.map(esc).join("、")}</p>`}catch(e){$("#vList").innerHTML=`<div class="status">尋找失敗：${esc(e.message)}</div>`}}
$("#vForm").addEventListener("submit",e=>{e.preventDefault();if(BASE)findVariants()});
$("#cmpBtn").addEventListener("click",async()=>{const others=[...$("#vList").querySelectorAll("input:checked")].map(i=>({work:i.dataset.w,juan:+i.dataset.j,index:+i.dataset.i}));
 $("#cmpBtn").disabled=true;$("#cmpBtn").textContent="比對中…";try{const d=await api("/api/compare",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({base:BASE,others})});
 show(d,`${d.base.work} ${d.base.title}`,`與 ${d.versions.map(v=>v.work).join("、")||"（無其他版本）"} 對照。沒有校訂資料的句子為自動音譯初稿。`)}catch(e){alertBox(e.message)}finally{$("#cmpBtn").disabled=false;$("#cmpBtn").textContent="逐句比對並還原"}});
function alertBox(m){$("#vList").insertAdjacentHTML("beforeend",`<div class="status">比對失敗：${esc(m)}</div>`)}

// 轉寫工具
let tmr;function play(){clearTimeout(tmr);tmr=setTimeout(async()=>{const v=$("#pin").value;try{const r=await api("/api/translit?iast="+encodeURIComponent(v));
 $("#pout").innerHTML=`<div><span>天城體</span><span class="dev">${esc(r.deva)}</span></div><div><span>悉曇體</span><span class="sid">${esc(r.siddham)}</span></div><div><span>注音</span><span class="zy">${esc(r.zhuyin)}</span></div>`}catch(e){}},150)}
$("#pin").addEventListener("input",play);play();
}
