{
const $=s=>document.querySelector(s);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const api=async(url,body)=>{const r=await fetch(url,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:undefined);if(!r.ok)throw new Error((await r.json().catch(()=>({}))).detail||r.statusText);return r.json()};
const CONF=["","低","中","高"];
const show=(id,on=true)=>{$(id).hidden=!on};

// ---------- 分頁 ----------
document.querySelectorAll("[data-tab]").forEach(b=>b.addEventListener("click",()=>{
 document.querySelectorAll("[data-tab]").forEach(x=>x.setAttribute("aria-selected",x===b));
 for(const t of ["curated","search","play"])show("#tab-"+t,t===b.dataset.tab);
 show("#result",false);}));

// ---------- 結果呈現 ----------
let DATA=null;
function render(){if(!DATA)return;const q=$("#q").value.trim().toLowerCase(),cf=+$("#cf").value,sd=$("#sDev").checked,ss=$("#sSid").checked,sz=$("#sZy").checked;
 const vis=DATA.rows.filter(r=>(!cf||(cf===1?r.confidence===1:r.confidence>=cf))&&(!q||(r.zh+r.iast+(r.words||[]).map(w=>w.form+w.grammar+w.meaning).join(" ")+r.note).toLowerCase().includes(q)));
 $("#list").innerHTML=vis.length?vis.map(r=>`<article class="ph"><div class="no">${r.n}</div><div>
  <div class="zh">${esc(r.zh)}${r.notes?.length?`<span class="auto">（${r.notes.map(n=>esc(n.text)).join("、")}）</span>`:""}${r.gloss?`<span class="auto">〔${esc(r.gloss)}〕</span>`:""}</div>
  <div class="iast">${esc(r.iast)}<span class="conf c${r.confidence}">${CONF[r.confidence]}信心</span>${r.method==="auto"?`<span class="auto">自動初稿</span>`:""}</div>
  <div class="scr">${sd?`<span class="dev" lang="sa-Deva">${esc(r.scripts.deva)}</span>`:""}${ss?`<span class="sid" lang="sa-Sidd">${esc(r.scripts.siddham)}</span>`:""}${sz?`<span class="zy">${esc(r.scripts.zhuyin)}</span>`:""}</div></div>
  <details><summary>拆連音、詞性與各版本對照</summary>
  ${r.words?.length?`<table><thead><tr><th>詞</th><th>語法分析</th><th>意義</th></tr></thead><tbody>${r.words.map(w=>`<tr><td class="w">${esc(w.form)}</td><td>${esc(w.grammar)}</td><td>${esc(w.meaning)}</td></tr>`).join("")}</tbody></table>`:
   r.units?`<table><thead><tr><th>漢字</th><th>推定音節</th></tr></thead><tbody>${r.units.map(u=>`<tr><td>${esc(u[0])}</td><td class="w">${esc(u[1])}</td></tr>`).join("")}</tbody></table>`:""}
  ${r.versions.length?`<table class="vz"><tbody><tr><td>主版本</td><td>${esc(r.zh)}</td></tr>${r.versions.map(v=>`<tr><td>${esc(v.work)}</td><td>${v.missing||!v.text?`<span class="merge">（無對應）</span>`:v.continued?`<span class="merge">↑ 與上句合併對應</span>`:esc(v.text)+(v.span>1?` <span class="merge">（對應本句起 ${v.span} 句）</span>`:"")}</td></tr>`).join("")}</tbody></table>`:""}
  ${r.note?`<p class="note">註：${esc(r.note)}</p>`:""}</details></article>`).join(""):`<div class="empty">沒有符合的句子。</div>`;}
["#q","#cf","#sDev","#sSid","#sZy"].forEach(s=>$(s).addEventListener("input",render));
let open=false;$("#openAll").addEventListener("click",()=>{open=!open;document.querySelectorAll("#list details").forEach(d=>d.open=open);$("#openAll").textContent=open?"全部收合":"全部展開"});
function showResult(d,title,basis){DATA=d;show("#result");$("#rTitle").textContent=title;$("#rBasis").textContent=basis||"";render();$("#result").scrollIntoView({behavior:"smooth"})}

// ---------- 校訂咒本 ----------
api("/api/curated").then(list=>{$("#curList").innerHTML=list.map(c=>`<button class="item" data-id="${esc(c.id)}"><b>${esc(c.title)}</b><small>${esc(c.work)}・${c.phrases} 句・含人工校訂</small></button>`).join("");
 $("#curList").querySelectorAll("button").forEach(b=>b.addEventListener("click",async()=>{b.disabled=true;const sm=b.querySelector("small"),old=sm.textContent;sm.textContent="載入中，正在從 CBETA 抓取各版本…";
  try{const d=await api(`/api/curated/${encodeURIComponent(b.dataset.id)}`);sm.textContent=old;showResult(d,d.meta.title,d.meta.basis)}catch(e){sm.textContent="載入失敗："+e.message}finally{b.disabled=false}}))});

// ---------- 搜尋 ----------
const S={q:"",category:"",page:1,data:null};
$("#sForm").addEventListener("submit",e=>{e.preventDefault();S.q=$("#sQ").value.trim();S.category="";S.page=1;if(S.q)doSearch()});
async function doSearch(){$("#sStatus").textContent="搜尋中，並檢查各卷是否有咒文…";["#dBox","#edBox","#vBox","#result"].forEach(x=>show(x,false));
 const p=new URLSearchParams({q:S.q,page:S.page});if(S.category)p.set("category",S.category);
 try{S.data=await api("/api/search?"+p);$("#sStatus").textContent="";show("#sRes");drawSearch()}catch(e){$("#sStatus").textContent="搜尋失敗："+e.message}}
const juanBtns=(work,juans)=>`<div class="jz">${juans.map(j=>`<button type="button" class="${j.dharanis>0?"has":j.dharanis===0?"none":""}" data-w="${esc(work)}" data-j="${j.juan}">卷${j.juan}${j.dharanis>0?`・${j.dharanis} 咒`:""}</button>`).join("")}</div>`;
function drawSearch(){const d=S.data,only=$("#onlyD").checked;
 const total=d.facets.reduce((a,f)=>a+f.docs,0);
 $("#facets").innerHTML=`<button type="button" data-c="" aria-pressed="${!S.category}">全部 ${total}</button>`+d.facets.map(f=>`<button type="button" data-c="${esc(f.name)}" aria-pressed="${S.category===f.name}">${esc(f.name)} ${f.docs}</button>`).join("");
 $("#facets").querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{S.category=b.dataset.c;S.page=1;doSearch()}));
 const titles=d.titles.filter(t=>!only||t.dharanis>0);
 $("#titles").innerHTML=titles.length?titles.map(t=>`<div class="item"><b>${esc(t.work)} ${esc(t.title)}</b><small>${esc(t.byline)}</small>${juanBtns(t.work,[{juan:t.juan,dharanis:t.dharanis}])}</div>`).join(""):`<p class="note">沒有${only?"含咒文的":""}經名相符。</p>`;
 const ft=d.fulltext.filter(g=>!only||g.dharanis>0);
 $("#fulltext").innerHTML=ft.length?ft.map(g=>`<div class="item"><b>${esc(g.work)} ${esc(g.title)}${g.dharanis>0?`<span class="badge">${g.dharanis} 咒</span>`:""}</b><small>${esc(g.byline)}・${esc(g.category)}・命中 ${g.term_hits} 次</small>${juanBtns(g.work,g.juans)}</div>`).join(""):`<p class="note">這一頁沒有${only?"含咒文的":""}結果。</p>`;
 const hidden=(d.titles.length-titles.length)+(d.fulltext.length-ft.length);$("#hiddenN").textContent=hidden?`已隱藏 ${hidden} 個沒有咒文的結果`:"";
 $("#ftN").textContent=`共 ${d.num_found} 卷・第 ${d.page} 頁`;
 const pages=Math.ceil(d.num_found/d.rows);$("#pager").innerHTML=(d.page>1?`<button type="button" data-p="${d.page-1}">上一頁</button>`:"")+(d.page<pages?`<button type="button" data-p="${d.page+1}">下一頁</button>`:"");
 $("#pager").querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{S.page=+b.dataset.p;doSearch()}));
 document.querySelectorAll("#sRes .jz button").forEach(b=>b.addEventListener("click",()=>loadJuan(b.dataset.w,+b.dataset.j)));}
$("#onlyD").addEventListener("input",()=>S.data&&drawSearch());

async function loadJuan(w,j){$("#sStatus").textContent=`讀取 ${w} 卷${j}…`;["#edBox","#vBox","#result"].forEach(x=>show(x,false));
 try{const d=await api(`/api/dharanis?work=${encodeURIComponent(w)}&juan=${j}`);$("#sStatus").textContent="";show("#dBox");
  $("#dTitle").textContent=`${w} ${d.title} 卷${j}：${d.dharanis.length} 部咒`;
  $("#dList").innerHTML=d.dharanis.length?d.dharanis.map(g=>`<button class="item" data-i="${g.index}"><b>${esc(g.text.slice(0,48))}${g.text.length>48?"…":""}</b><small>${g.segments.length} 句${g.split_method==="heuristic"?"（部分為自動補切）":""}${g.context?"・"+esc(g.context):""}</small></button>`).join(""):`<p class="note">這一卷沒有標記為咒文的段落。可以改用「直接貼上咒文」。</p>`;
  $("#dList").querySelectorAll("button").forEach(b=>b.addEventListener("click",()=>{const g=d.dharanis[+b.dataset.i];openEditor({work:w,juan:j,index:g.index,label:`${w} ${d.title}`},g.segments.map(s=>s.text))}));
  $("#dBox").scrollIntoView({behavior:"smooth"})}catch(e){$("#sStatus").textContent="讀取失敗："+e.message}}

// ---------- 直接貼上 ----------
$("#pasteBtn").addEventListener("click",()=>{show("#pasteBox",$("#pasteBox").hidden);$("#pasteText").focus()});
$("#pasteGo").addEventListener("click",async()=>{const t=$("#pasteText").value.trim();if(!t)return;try{const r=await api("/api/segment",{text:t});["#sRes","#dBox"].forEach(x=>show(x,false));openEditor({work:"",juan:1,index:0,label:$("#pasteLabel").value.trim()||"自訂咒文"},r.segments.map(s=>s.text))}catch(e){$("#sStatus").textContent="分段失敗："+e.message}});

// ---------- 分段編輯器 ----------
const ED={ref:null,auto:[],segs:[],hist:[],text:false};
function openEditor(ref,segs){ED.ref=ref;ED.auto=[...segs];ED.segs=[...segs];ED.hist=[];ED.text=false;show("#edText",false);show("#edChars");$("#edMode").textContent="文字模式";
 ["#vBox","#result"].forEach(x=>show(x,false));show("#edBox");drawEditor();$("#edBox").scrollIntoView({behavior:"smooth"})}
function drawEditor(){$("#edInfo").textContent=`${ED.ref.label}・${ED.segs.length} 句`;
 let h="";ED.segs.forEach((s,i)=>{[...s].forEach((ch,k)=>{h+=`<span class="c">${esc(ch)}</span>`;if(k<[...s].length-1)h+=`<span class="gap" data-s="${i}" data-k="${k+1}" title="在這裡切開"></span>`});
  if(i<ED.segs.length-1)h+=`<span class="cut" data-s="${i}" title="合併這兩句">｜<sup>${i+1}</sup></span>`});
 $("#edChars").innerHTML=h||`<p class="note">（沒有內容）</p>`}
const push=()=>{ED.hist.push([...ED.segs]);if(ED.hist.length>100)ED.hist.shift()};
$("#edChars").addEventListener("click",e=>{const g=e.target.closest(".gap"),c=e.target.closest(".cut");
 if(g){push();const i=+g.dataset.s,k=+g.dataset.k,a=[...ED.segs[i]];ED.segs.splice(i,1,a.slice(0,k).join(""),a.slice(k).join(""));drawEditor()}
 else if(c){push();const i=+c.dataset.s;ED.segs.splice(i,2,ED.segs[i]+ED.segs[i+1]);drawEditor()}});
$("#edUndo").addEventListener("click",()=>{if(ED.text)syncText();if(ED.hist.length){ED.segs=ED.hist.pop();ED.text?$("#edText").value=ED.segs.join("\n"):drawEditor()}});
$("#edAuto").addEventListener("click",()=>{push();ED.segs=[...ED.auto];ED.text?$("#edText").value=ED.segs.join("\n"):drawEditor()});
const syncText=()=>{const n=$("#edText").value.split("\n").map(s=>s.replace(/\s/g,"")).filter(Boolean);if(n.join("|")!==ED.segs.join("|")){push();ED.segs=n}};
$("#edMode").addEventListener("click",()=>{if(ED.text){syncText();drawEditor()}else{$("#edText").value=ED.segs.join("\n")}ED.text=!ED.text;show("#edText",ED.text);show("#edChars",!ED.text);$("#edMode").textContent=ED.text?"點選模式":"文字模式"});
const baseRef=()=>{if(ED.text)syncText();return {...ED.ref,segments:ED.segs}};

// ---------- 找版本、比對 ----------
let VARS=[];
async function findVariants(){show("#vBox");$("#vList").innerHTML=`<div class="status">正在用咒句到 CBETA 搜尋其他版本，可能要十幾秒…</div>`;$("#vBox").scrollIntoView({behavior:"smooth"});
 try{const r=await api("/api/variants",{base:baseRef(),title_query:$("#vTitle").value.trim()||null,extra:$("#vExtra").value.trim()||null});VARS=r.variants.filter(v=>!v.error);
  $("#vList").innerHTML=(VARS.length?VARS.map((v,i)=>`<div class="item"><label class="row"><input type="checkbox" data-i="${i}" ${v.accepted?"checked":""}><span><b>${esc(v.work)} ${esc(v.title)}</b> 卷${v.juan}<br><small>${esc(v.byline)}・相似度 ${(v.score*100).toFixed(0)}%・${v.segments.length} 句</small></span></label>
   <details><summary>看內容、調整分段（一行一句）</summary><textarea class="vseg" rows="6" data-i="${i}">${esc(v.segments.join("\n"))}</textarea></details></div>`).join(""):`<div class="status">沒找到其他版本，可用經題或經號再找。</div>`)+(r.probes.length?`<p class="note">搜尋探針：${r.probes.map(esc).join("、")}</p>`:"")}catch(e){$("#vList").innerHTML=`<div class="status">尋找失敗：${esc(e.message)}</div>`}}
$("#findV").addEventListener("click",findVariants);
$("#vForm").addEventListener("submit",e=>{e.preventDefault();findVariants()});
async function compare(others){const b=$("#cmpBtn"),c=$("#cmpOnly");[b,c].forEach(x=>x.disabled=true);
 try{const base=baseRef();const d=await api("/api/compare",{base,others});
  showResult(d,base.label,others.length?`與 ${d.versions.map(v=>v.work).join("、")} 對照。沒有校訂資料的句子為自動音譯初稿。`:"沒有校訂資料的句子為自動音譯初稿。")}
 catch(e){$("#sStatus").textContent="比對失敗："+e.message}finally{[b,c].forEach(x=>x.disabled=false)}}
$("#cmpBtn").addEventListener("click",()=>compare([...$("#vList").querySelectorAll("input:checked")].map(i=>{const v=VARS[+i.dataset.i];const ta=$(`.vseg[data-i="${i.dataset.i}"]`);
 return {work:v.work,juan:v.juan,index:v.dharani_index,segments:ta.value.split("\n").map(s=>s.replace(/\s/g,"")).filter(Boolean)}})));
$("#cmpOnly").addEventListener("click",()=>compare([]));

// ---------- 轉寫工具 ----------
let tmr;function play(){clearTimeout(tmr);tmr=setTimeout(async()=>{try{const r=await api("/api/translit?iast="+encodeURIComponent($("#pin").value));
 $("#pout").innerHTML=`<div><span>天城體</span><span class="dev">${esc(r.deva)}</span></div><div><span>悉曇體</span><span class="sid">${esc(r.siddham)}</span></div><div><span>注音</span><span class="zy">${esc(r.zhuyin)}</span></div>`}catch(e){}},150)}
$("#pin").addEventListener("input",play);play();
}
