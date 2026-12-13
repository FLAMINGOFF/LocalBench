// Comparative views are derived by the same verifier as the downloadable API.
let axis="chip", segment="";
const hex64=x=>typeof x==="string" && /^[0-9a-f]{64}$/.test(x);
function validRankings(data){
  const rankings=data.catalog.rankings;
  if(!rankings) return true; // v0.6 snapshots
  const ids=new Set(data.entries.map(e=>e.id));
  return ["chip","model","quantization"].every(name=>
    Object.entries(rankings[name]).every(([key,rows])=>/^[a-f0-9]{16}$/.test(key)&&Array.isArray(rows)&&rows.length&&
      rows.every(row=>[row.count,row.rank,row.reviewed].every(n=>Number.isSafeInteger(n)&&n>=0)&&
        row.count>0&&row.rank>0&&row.count===row.scores.length&&row.scores.every(id=>hex64(id)&&ids.has(id))&&
        [row.median_generation_tps,row.median_ttft_s].every(n=>Number.isFinite(n)&&n>0))));
}
function official(e){
  return e.rank!=null&&board.reviews?.[e.id]?.at(-1)?.action==="reproduced";
}
function reviewBadge(e){
  if(official(e)) return `<span class="badge trusted">✓ ${t("官方复测","Official review")}</span>`;
  if(e.review==="flagged") return `<span class="badge flagged">${t("待复核","Flagged")}</span>`;
  return `<span class="badge">${t("社区自报","Self-reported")}</span>`;
}
function deviceLink(e){
  const key=deviceIDs.get(e.id);
  return key?`<a href="#device=${key}" class="plain">${esc(e.chip)} ↗</a>`:esc(e.chip);
}
function drawRankings(){
  const panel=$("rankings"), summary=$("deviceSummary");
  const inDevice=scope.startsWith("#device=");
  summary.hidden=!inDevice;
  const rows=scoped();
  if(inDevice){
    const lead=rows[0];
    summary.innerHTML=lead?`<div class="deviceHeader">
      <span class="disc">${icon(2)}</span><div><h2>${esc(hardware(lead))}</h2>
      <p>${rows.length} ${t("条成绩","results")} · ${new Set(rows.map(e=>e.model)).size} ${t("个模型","models")} · ${esc([...new Set(rows.map(e=>e.backend))].join(" / "))}</p></div>
      <a class="plain" href="${apiRoot}devices/${deviceIDs.get(lead.id)}.json">JSON ↗</a></div>
      <p class="note">${t("同芯片、同内存配置的公开成绩可能来自不同设备。","Submissions for one chip and RAM configuration may come from different Macs.")}</p>`:
      `<p class="note">${t("未找到这台设备的公开成绩。请刷新。","No results for this configuration. Try refreshing.")}</p>`;
  }
  const source=board.catalog?.rankings;
  panel.hidden=!source||!board.stats.ranked||!!scope;
  if(panel.hidden) return;
  const lookup=new Map(items.map(e=>[e.id,e]));
  const labels={chip:t("芯片","Chips"),model:t("模型","Models"),quantization:t("量化","Quantization")};
  const data=Object.entries(source[axis]).sort((a,b)=>b[1].length-a[1].length);
  if(!data.length){panel.hidden=true;return;}
  const axisChip=axis==="chip", quant=axis==="quantization";
  const describe=(key,group)=>{
    const first=lookup.get(group[0].scores[0]);
    if(axisChip) return label(first);
    return [hardware(first),...(quant?[first.model.replace(/[-:.](?:[0-9]{1,2}bit|q[0-9](?:_[0-9kms]){0,2}|f16|bf16|fp16|fp8)$/,"")]:[]),
      first.backend, "v"+first.version, first.context+" ctx",key.slice(0,6)].join(" · ");
  };
  const [key,table]=data.find(([id])=>id===segment)||data[0];
  segment=key;
  const hint=axisChip?t("同模型、引擎、实测负载，按芯片与内存配置比较中位数。","Median speeds for the same model, engine and measured workload across chip and RAM configurations."):
    t("固定设备配置、引擎、负载摘要与实测长度，按权重分别统计。速度差不能单独归因于量化，也不代表回答质量。","Same hardware configuration, engine, workload digest and measured lengths. Each checkpoint is separate. Speed alone cannot isolate quantization effects or measure quality.");
  const content=table.map(r=>{
    const e=lookup.get(r.scores[0]);
    const name=axisChip?hardware(e):quant?e.quantization+" · "+e.model:e.model+" · "+e.quantization;
    const href=axisChip?"#device="+deviceIDs.get(e.id):"#cohort="+e.cohort;
    return `<div class="leader"><strong>#${r.rank}</strong>
      <a class="plain" href="${href}">${esc(name)} ↗<small>n=${r.count} · TTFT ${number(r.median_ttft_s,3)} s · ${r.reviewed} ${t("官方复测","reviewed")}</small></a>
      <div class="meter"><b style="width:${Math.min(100,100*r.median_generation_tps/table[0].median_generation_tps)}%"></b></div>
      <span>${number(r.median_generation_tps)} <small>token/s</small></span></div>`;
  }).join("");
  panel.innerHTML=`<div class="boardMenu"><h3>${t("生成速度中位数","Median generation speed")}</h3>
    <div class="tabs">${Object.entries(labels).map(([k,title])=>`<button data-axis="${k}" aria-pressed="${axis===k}">${title}</button>`).join("")}</div></div>
    <div class="rankBody">${select("segment",t("比较条件","Comparison group"),data.map(([id,group])=>[id,describe(id,group)]),key)}
      <p class="note">${hint} ${table.length===1?t("目前只有一项，无法比较。","Only one configuration so far."):""}</p>
      <div class="leaders">${content}</div></div>`;
}
document.addEventListener("click",e=>{
  const choice=e.target.closest("[data-axis]");
  if(choice){axis=choice.dataset.axis;segment="";drawRankings();}
});
document.addEventListener("change",e=>{
  if(e.target.id==="segment"){segment=e.target.value;drawRankings();}
});

// Verification never sends the certificate, fingerprint or file name anywhere.
const sha256=async text=>Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text))),
  byte=>byte.toString(16).padStart(2,"0")).join("");
let verificationID="";
function verifyRoute(hash){
  const key=/^#verify=[a-f0-9]{64}$/.test(hash)?hash.slice(8):"";
  if(verificationID!==key){
    verificationID=key;
    $("certificate").value="";
    $("verifyStatus").textContent=key?"SHA-256 · "+key:"";
  }
  if(key) $("verify").scrollIntoView();
}
$("certificate").onchange=async()=>{
  const file=$("certificate").files[0], target=verificationID;
  if(!file) return;
  const status=$("verifyStatus");
  status.textContent=t("正在核对…","Checking…");
  try{
    if(file.size>1048576) throw Error();
    const raw=await file.text(), doc=JSON.parse(raw);
    if(raw!==JSON.stringify({id:doc.id,payload:doc.payload,schema:doc.schema})) throw Error();
    if(doc.schema!=="localbench-hardware-certificate-v1"||!hex64(doc.id)||typeof doc.payload!=="string"||
       (target&&doc.id!==target)||await sha256(doc.payload)!==doc.id) throw Error();
    const p=JSON.parse(doc.payload);
    if(p.schema!==1||p.source!=="local"||p.synthetic!==false||p.hardware?.status!=="completed"||
      p.hardware?.protocol?.id!=="LocalBench-Hardware-1"||!Number.isFinite(p.score)||p.score!==p.hardware.overall||
      !/^Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?$/.test(p.chip)||p.score<0||p.score>100) throw Error();
    if(file!==$("certificate").files[0]||target!==verificationID) return;
    status.textContent=(target?t("文件摘要与链接一致","File hash matches the link"):t("文件内部摘要一致，未提供外部链接","Internal hash matches. No external link supplied"))+
      " · "+p.chip+" · "+number(p.score,1)+" · "+doc.id;
  }catch{
    if(file===$("certificate").files[0]) status.textContent=t("核对失败。检查文件与链接，或用本机命令核查。","Could not verify. Check the file and link, or use the local command.");
  }
};

// Preserve Python's exact numeric spelling (e.g. 32.0) in the signed digest.
// Reject foreign JSON including duplicate keys, unrecognized fields and paths.
const allowedModel=new RegExp("^(?:"+%%MODEL%%+")$");
const allowedQuant=new RegExp("^(?:"+%%QUANT%%+")$");
const scoreKeys=%%KEYS%%;
async function inspectScore(raw){
  const r=JSON.parse(raw);
  if(JSON.stringify(Object.keys(r))!==JSON.stringify(scoreKeys)) throw Error();
  if(!["model","chip","cohort","version","quantization"].every(k=>typeof r[k]==="string"&&r[k].length<=80)) throw Error();
  const parts=scoreKeys.map(k=>{
    const v=r[k];
    if(typeof v==="number"){
      const literal=raw.match(new RegExp('"'+k+'":([0-9]+(?:\\.[0-9]+)?(?:e[-+][0-9]+)?)(?:,|})'))?.[1];
      if(!literal||!Number.isFinite(v)||v<0||v>4294967295) throw Error();
      return '"'+k+'":'+literal;
    }
    return '"'+k+'":'+JSON.stringify(v);
  });
  if(raw!=="{"+parts.join(",")+"}"||r.status!=="complete"||r.synthetic!==false||r.suite!=="performance"||
    r.v!==3||!["mlx","gguf","ollama"].includes(r.backend)||!["native","server","estimated","unknown","mixed"].includes(r.generation_source)||
    !/^Apple M[1-9][0-9]?(?: Pro| Max| Ultra)?$/.test(r.chip)||!allowedModel.test(r.model)||!allowedQuant.test(r.quantization)||
    !/^[0-9]{1,3}(?:\.[0-9]{1,3}){2}$/.test(r.version)||!/^[a-f0-9]{16}$/.test(r.cohort)||!hex64(r.id)) throw Error();
  if(!["memory_gib","context","concurrency","input_tokens","output_tokens","repeat","sample_count","seed","warmup"].every(k=>Number.isSafeInteger(r[k]))||
     !["actual_input_tokens","actual_output_tokens","joules_per_token","throughput_tps"].every(k=>r[k]===null||Number.isFinite(r[k]))||
     !["engine_digest","model_digest","power_source","workload_digest","length_digest","evidence_digest"].every(k=>r[k]===null||hex64(r[k]))||
     ![r.total_s,r.ttft_s,r.generation_tps].every(n=>Number.isFinite(n)&&n>0)||
     r.ttft_s>r.total_s||r.generation_tps>100000||r.total_s<.0001||r.repeat!==r.sample_count||r.repeat<1||r.memory_gib<1) throw Error();
  if(r.signature!==null&&(!r.signature||Object.keys(r.signature).join(",")!=="key,sig"||
    typeof r.signature.key!=="string"||typeof r.signature.sig!=="string"||
    !/^[A-Za-z0-9+/]{43}=$/.test(r.signature.key)||!/^[A-Za-z0-9+/]{86}==$/.test(r.signature.sig))) throw Error();
  const sealed=parts.filter((_,i)=>!["id","signature"].includes(scoreKeys[i]));
  if(await sha256("{"+sealed.join(",")+"}")!==r.id) throw Error();
  return r;
}
let draftLink="";
function clearDraft(){
  draftLink="";
  $("preview").hidden=true;
  $("consent").checked=false;
  $("draft").disabled=true;
  $("scorePreview").textContent="";
  $("intakeStatus").textContent="";
}
function updatePrivacy(){
  clearDraft();
  $("scoreFile").value="";
  $("certificate").value="";
  $("verifyStatus").textContent=verificationID?"SHA-256 · "+verificationID:"";
}
$("scoreFile").onchange=async()=>{
  clearDraft();
  const file=$("scoreFile").files[0];
  if(!file) return;
  try{
    if(file.size>2000) throw Error();
    const raw=(await file.text()).trim(), r=await inspectScore(raw);
    if(file!==$("scoreFile").files[0]) return;
    if(items.some(e=>e.id===r.id||(r.evidence_digest&&e.evidence_digest===r.evidence_digest&&
       e.cohort===r.cohort&&hardware(e)===hardware(r)))){
      $("intakeStatus").textContent=t("该成绩或测量证据已在本页快照中。","Result or measurement evidence already in this snapshot.");
      return;
    }
    const enclosure=String.fromCharCode(96).repeat(3);
    const body="<!-- localbench-v3 -->\n"+enclosure+"json\n"+raw+"\n"+enclosure;
    const query=new URLSearchParams({title:"[LocalBench benchmark v3] "+r.id.slice(0,12),body});
    draftLink="https://github.com/FLAMINGOFF/LocalBench/issues/new?"+query.toString();
    $("intakeStatus").textContent="Mac-"+r.id.slice(0,10)+" · "+hardware(r)+" · "+r.model+" · "+number(r.generation_tps)+" token/s";
    $("scorePreview").textContent=raw;
    $("preview").hidden=false;
  }catch{
    if(file===$("scoreFile").files[0]) $("intakeStatus").textContent=t("请选择未经修改的 v3 Apple 芯片社区导出文件。","Choose an unmodified v3 Apple Silicon community export.");
  }
};
$("consent").onchange=()=>{$("draft").disabled=!draftLink||!$("consent").checked;};
$("draft").onclick=()=>{
  if(draftLink&&$("consent").checked){
    window.open(draftLink,"_blank","noopener,noreferrer");
    $("consent").checked=false;
    $("draft").disabled=true;
  }
};
render();
route();
