// Only the embedded, schema-checked snapshot is used. No server or storage is required.
const $ = id => document.getElementById(id);
const esc = value => String(value ?? "—").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;").replaceAll("'","&#39;");
const number = (v,n=2) => Number.isFinite(v) ? v.toFixed(n) : "—";
const originalJSON=$("snapshot").textContent;
let rawJSON=originalJSON, board=JSON.parse(rawJSON), items=board.entries;
const profiles = new Map();
const deviceIDs = new Map();
const groups = new Map();
function rebuild() {
  profiles.clear(); groups.clear();
  deviceIDs.clear();
  for (const config of board.catalog?.hardware || []) {
    if (config.device_id) for (const id of config.scores) deviceIDs.set(id, config.device_id);
  }
for (const [fingerprint, ids] of Object.entries(board.profiles)) {
  for (const id of ids) profiles.set(id, fingerprint);
}

for (const record of items.filter(e => e.rank != null)) {
  if (!groups.has(record.cohort)) groups.set(record.cohort, []);
  groups.get(record.cohort).push(record);
}
}
rebuild();
let zh = navigator.language.toLowerCase().startsWith("zh");
const t = (cn,en) => zh ? cn : en;
const preset = Object.fromEntries([...document.querySelectorAll("[data-zh]")].map((e,i) => {
  e.dataset.index = i;
  return [i,e.textContent];
}));
const icons = [
  "M5 3h14v18H5zM9 8h6m-6 4h6m-6 4h3",
  "M12 3 2 8l10 5 10-5zM2 12l10 5 10-5M2 16l10 5 10-5",
  "M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  "M3 19V9m6 10V4m6 15v-7m6 7V7"
];
const icon = n => `<svg width="23" height="23" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linejoin="round" stroke-linecap="round" stroke-width="1.7" aria-hidden="true"><path d="${icons[n]}"/></svg>`;
const chip = e => e.chip.replace(/^Apple /,"");
const hardware = e => chip(e)+" · "+e.memory_gib+" GiB";
const label = e => [e.model,e.quantization,e.backend,"v"+e.version,e.context+" ctx",e.cohort.slice(0,6)].join(" · ");
const src = e => "https://github.com/FLAMINGOFF/LocalBench/issues/"+e.issue;
const fragment = (kind,key) => "#"+kind+"="+key;
const visibleURL = hash => (location.protocol==="file:" ? "" : location.origin+location.pathname)+hash;
const reviews = () => ({
  signed:t("已签名","Signed"),trusted:t("受信任密钥","Trusted key"),unsigned:t("未签名","Unsigned"),
  flagged:t("待复核","Flagged"),unavailable:t("签名未验证","Unchecked")
});
let scope = "", mode = board.stats.ranked ? "ranked" : "all", page = 0, filters = {};
let cohort = "", left = "", right = "", device = "";
const perPage = 12;
function scoped() {
  if (scope.startsWith("#device=")) return items.filter(e => deviceIDs.get(e.id)===scope.slice(8));
  if (scope.startsWith("#profile=")) return items.filter(e => profiles.get(e.id)===scope.slice(9));
  if (scope.startsWith("#cohort=")) return items.filter(e => e.cohort===scope.slice(8));
  return items;
}
function options(values,selected) {
  return values.map(([v,l]) => `<option value="${esc(v)}"${String(v)===String(selected)?" selected":""}>${esc(l)}</option>`).join("");
}
let catalogTab="hardware",catalogPage=0;
const apiRoot="https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v2/";
const publicRoot="https://flamingoff-localbench.fizzy-sage-8314.chatgpt.site/";
function features(){
  const links=[["#guides",t("本地运行","Run locally"),t("原生应用与 CLI","App and CLI")],
               ["#leaderboard",t("社区成绩","Community"),t("公开性能榜","Open leaderboard")],
               ["#database",t("设备与模型","Hardware"),t("实测配置库","Model database")],
               ["#api",t("开放数据","Open data"),t("API 与离线快照","API and snapshots")]];
  return links.map(([url,title,caption],i)=>`<a class="feature" href="${url}"><i class="disc">${icon(i)}</i>
    <span><b>${title}</b><small>${caption}</small></span></a>`).join("");
}
function drawCatalog(){
  const tabs={hardware:t("设备","Devices"),models:t("模型","Models"),profiles:t("签名者","Profiles")};
  const list=catalogTab==="profiles"?Object.entries(board.profiles):(board.catalog?.[catalogTab]||[]);
  const device=catalogTab==="hardware";
  const labels=catalogTab==="profiles"?[t("公钥指纹","Public key fingerprint"),t("成绩","Results")]:
    device?[t("芯片","Chip"),t("内存","RAM"),t("后端","Backends"),"LocalBench",t("成绩","Results")]:
    [t("模型","Model"),t("量化","Quantization"),t("版本","Revision"),t("许可","License"),t("后端","Backends"),t("成绩","Results")];
  const from=catalogPage*perPage;
  const lines=list.slice(from,from+perPage).map(row=>{
    if(catalogTab==="profiles") return `<tr><td><a class="plain" href="#profile=${row[0]}">${row[0].slice(0,24)}… ↗</a></td><td>${row[1].length}</td></tr>`;
    const first=device&&row.device_id?`<a class="plain" href="#device=${row.device_id}">${esc(row.chip)} ↗</a>`:
      `<button class="plain" data-config="${row.scores[0]}" data-kind="${catalogTab}">${esc(device?row.chip:row.model)} ↗</button>`;
    const license=row.issue?`<a class="plain" href="${src(row)}">${esc(row.license)} ↗</a>`:"—";
    const cols=device?[first,esc(row.memory_gib)+" GiB",esc(row.backends.join(", ")),esc(row.localbench_versions.join(", ")),row.count]:
      [first+`<small>${esc(row.digest?.slice(0,16))}</small>`,esc(row.quantization),esc(row.version),license,esc(row.backends.join(", ")),row.count];
    return "<tr>"+cols.map(v=>"<td>"+v+"</td>").join("")+"</tr>";
  }).join("");
  const note= t("版本和许可证只引用已核对的模型摘要。破折号表示资料不足。","Revision and license require a documented model digest. Dashes mean unknown.");
  const empty=t("当前快照中没有符合条件的记录。请刷新或提交实测。","No eligible records in this snapshot. Refresh or contribute a measurement.");
  $("catalog").innerHTML=`<div class="boardMenu"><div class="tabs">${Object.entries(tabs).map(([k,title])=>
    `<button data-catalog="${k}" aria-pressed="${k===catalogTab}">${title}</button>`).join("")}</div><span class="sub">${list.length} ${tabs[catalogTab]}</span></div>`+
    (lines?`<div class="scroll"><table><thead><tr>${labels.map(k=>"<th>"+k+"</th>").join("")}</tr></thead><tbody>${lines}</tbody></table></div>`:
      `<div class="empty"><span class="disc">${icon(1)}</span><p>${empty}</p></div>`)+
    (catalogTab==="models"?`<div class="pages">${note}</div>`:"")+
    (list.length>perPage?`<div class="pages"><button data-step="-1" ${from===0?"disabled":""}>←</button>
      ${from+1}–${Math.min(list.length,from+perPage)} / ${list.length}<button data-step="1" ${from+perPage>=list.length?"disabled":""}>→</button></div>`:"");
}
function multiDevice(key){
  const points=board.catalog?.comparisons?.[key];
  if(!points || points.length<2) return "";
  const ordered=[...points].sort((a,b)=>b.median_generation_tps-a.median_generation_tps);
  const peak=ordered[0].median_generation_tps;
  return `<h3>${t("多设备对比","Across devices")}</h3>
    <p>${t("每台设备按芯片和内存分组，展示组内生成速度与首段等待中位数。","Median generation speed and first-text latency by chip and memory for this workload.")}</p>
    <div class="medians">${ordered.map(point=>`<div class="deviceScore"><span>${esc(hardware(point))}<small> · n=${point.count}</small></span>
      <div class="line"><i style="width:${100*point.median_generation_tps/peak}%"></i></div>
      <b>${number(point.median_generation_tps)} token/s<small> · ${number(point.median_ttft_s,3)} s</small></b></div>`).join("")}</div>`;
}
function verdict(name){
  return ({reproduced:t("复测一致","Reproduced"),disputed:t("有争议","Disputed"),appealed:t("申诉中","Appealed"),
    reinstated:t("已恢复","Reinstated"),upheld:t("维持原判","Decision upheld")})[name]||"—";
}
function ledger(row){
  if(!row.issue) return "";
  const records=board.reviews?.[row.id]||[];
  const title=t("独立复核与申诉","Independent review and appeals");
  const titleParam=encodeURIComponent("[LocalBench review] #"+row.issue+" · "+row.id);
  return `<details><summary>${title}</summary>
    ${records.length?`<ol class="ledger">${records.map(d=>`<li>${esc(verdict(d.action))} · ${esc(d.reviewer.slice(0,12))} · <a class="plain" href="${src(d)}">#${d.issue} ↗</a></li>`).join("")}</ol>`:
      `<p>${t("暂无独立复核结论。","No independent decision recorded.")}</p>`}
    <p>${t("请附上脱敏证据。如需撤回，请关闭成绩原议题。","Include redacted evidence. To withdraw, close the original submission.")}</p>
    <a class="plain" href="https://github.com/FLAMINGOFF/LocalBench/issues/new?title=${titleParam}">${t("申请复核或申诉 ↗","Request review or appeal ↗")}</a></details>`;
}
function validCatalog(data){
  if(!data.catalog) return !data.reviews;
  const {hardware,models,comparisons}=data.catalog;
  const id=k=>typeof k==="string"&&/^[0-9a-f]{64}$/.test(k);
  const count=n=>Number.isSafeInteger(n)&&n>0;
  const common=r=>Array.isArray(r.scores)&&r.scores.every(id)&&count(r.count)&&r.scores.length===r.count&&
    Array.isArray(r.backends)&&Array.isArray(r.localbench_versions);
  return Array.isArray(hardware)&&Array.isArray(models)&&hardware.every(r=>common(r)&&(!r.device_id||id(r.device_id)))&&
    validRankings(data)&&
    models.every(r=>common(r)&&(!r.issue||count(r.issue))&&(!r.digest||id(r.digest)))&&
    Object.entries(comparisons).every(([k,rows])=>/^[0-9a-f]{16}$/.test(k)&&Array.isArray(rows)&&rows.every(r=>
      common(r)&&typeof r.chip==="string"&&Number.isFinite(r.median_generation_tps)&&r.median_generation_tps>0&&Number.isFinite(r.median_ttft_s)))&&
    Object.entries(data.reviews).every(([key,records])=>id(key)&&Array.isArray(records)&&records.every(d=>
      count(d.issue)&&id(d.reviewer)&&["reproduced","disputed","appealed","reinstated","upheld"].includes(d.action)));
}

function drawFilters() {
  drawRankings();
  const all = scoped();
  if(!items.length){$("filters").innerHTML="";return;}
  const fields = {model:t("模型","Model"),chip:t("芯片","Chip"),backend:t("后端","Backend"),
                  memory_gib:t("内存","Memory"),quantization:t("量化","Quantization"),version:t("版本","Version")};
  const controls = Object.entries(fields).map(([k,name]) => {
    const values = [...new Set(all.map(e => e[k]))].sort((a,b) => String(a).localeCompare(String(b),"en",{numeric:true}));
    const opts = values.map(v => [v,k==="memory_gib"?v+" GiB":v]);
    opts.unshift(["",t("全部","All")]);
    return `<label>${name}<select data-filter="${k}" ${values.length?"":"disabled"}>${options(opts,filters[k])}</select></label>`;
  });
  const modes = {all:t("全部成绩","All"),ranked:t("已排名","Ranked"),official:t("官方复测","Reviewed"),reported:t("自报","Self-reported"),flagged:t("待复核","Flagged")};
  const tabs = Object.entries(modes).map(([k,name]) =>
    `<button data-mode="${k}" aria-pressed="${mode===k}">${name}</button>`).join("");
  let banner = "";
  if (scope) {
    const caption = scope.startsWith("#device=")?t("设备配置","Hardware"):scope.startsWith("#profile=") ? t("签名者公钥","Signing key") : t("同组成绩","Group");
    banner = `<div class="profile"><strong>${caption} · ${esc(scope.split("=")[1].slice(0,16))}</strong>
      <span class="sub">${all.length} ${t("成绩","results")} · ${new Set(all.map(hardware)).size} ${t("设备配置","devices")}</span>
      <button data-copy="${esc(scope)}">${t("复制链接","Copy link")}</button><a class="plain" href="#leaderboard">${t("查看全部","Show all")} ×</a></div>`;
  }
  $("filters").innerHTML = banner+`<div class="toolbar"><div class="tabs">${tabs}</div>
    <span class="sub">${t("按同组生成速度排名","Ranked by generation speed within groups")}</span></div>
    <div class="fields">${controls.join("")}<button class="ghost" data-action="clear">${t("重置","Reset")} ↺</button></div>`;
}
function drawResults() {
  const filtered = scoped().filter(e => Object.keys(filters).every(k => !filters[k] || String(e[k])===filters[k]))
    .filter(e => mode==="all" || (mode==="ranked" ? e.rank!=null : mode==="official"?official(e):
      mode==="reported"?!official(e)&&e.review!=="flagged":e.review==="flagged"));
  if (!filtered.length) {
    const title = items.length?t("没有符合条件的记录","No matching results"):t("等待第一条公开成绩","The first run starts here");
    const hint = items.length?t("可重置筛选条件或查看全部成绩。","Reset filters or browse all results."):
      t("当前快照没有符合条件的 Apple Silicon 成绩。分享你的实测，帮助其他人选择模型。","No eligible Apple Silicon results in this snapshot. Share a measurement to help others choose a model.");
    $("results").innerHTML = `<div class="empty"><span class="disc">${icon(2)}</span><div><h3>${title}</h3><p>${hint}</p></div>
      ${items.length?`<button data-action="clear">${t("查看全部","View all")}</button>`:`<a class="button" href="#submit">${t("如何提交 →","Get started →")}</a>`}</div>`;
    return;
  }
  const names=[t("组内排名","Rank"),t("模型与组别","Model & group"),t("设备","Hardware"),t("后端","Backend"),
    t("生成速度","Generation"),t("首段等待","First text"),t("审核","Review")];
  const start=page*perPage, end=Math.min(filtered.length,start+perPage);
  const rows=filtered.slice(start,end).map(e => {
    const cols=[
      e.rank==null?"—":"#"+e.rank,
      `<a class="textLink" href="#result=${e.id}">${esc(e.model)} ↗</a><a class="sub" href="#cohort=${e.cohort}">${esc(e.quantization)} · ${e.cohort.slice(0,8)}</a>`,
      `${deviceLink(e)}<small>${e.memory_gib} GiB</small>`,
      `${esc(e.backend)}<small>v${esc(e.version)}</small>`,
      `<strong>${number(e.generation_tps)}</strong><small>token/s</small>`,number(e.ttft_s,3)+" s",
      `${reviewBadge(e)}<small>${reviews()[e.review]}</small>`];
    return "<tr>"+cols.map((c,i)=>`<td data-label="${names[i]}">${c}</td>`).join("")+"</tr>";
  });
  $("results").innerHTML=`<div class="scroll"><table><thead><tr>${names.map(n=>"<th>"+n+"</th>").join("")}</tr></thead>
    <tbody>${rows.join("")}</tbody></table></div><div class="pages"><span>${start+1}–${end} / ${filtered.length}</span>
    <div class="row"><button data-action="prev" ${page?"":"disabled"}>${t("上一页","Previous")}</button>
    <button data-action="next" ${end===filtered.length?"disabled":""}>${t("下一页","Next")}</button></div></div>`;
}
function select(id,title,opts,value) {
  return `<label>${title}<select id="${id}">${options(opts,value)}</select></label>`;
}
function historyPlot(group) {
  const buckets=new Map();
  for (const e of group) {
    if (!Number.isFinite(Date.parse(e.published))) continue;
    const key=hardware(e);
    if (!buckets.has(key)) buckets.set(key,[]);
    buckets.get(key).push(e);
  }
  const choices=[...buckets].filter(([,g]) => g.length>=2).map(([key])=>[key,key]);
  const heading=`<h3>${t("速度历史","Speed history")}</h3>`;
  if (!choices.length) return heading+`<p>${t("至少需要同组、同芯片与内存的两条已公开成绩。","Requires two dated submissions with the same group, chip and memory.")}</p>`;
  if (!choices.some(([v])=>v===device)) device=choices[0][0];
  const events=buckets.get(device).sort((a,b)=>Date.parse(a.published)-Date.parse(b.published));
  const rates=events.map(e=>e.generation_tps);
  const hi=Math.max(...rates), lo=Math.min(...rates);
  const xy=rates.map((v,i)=>[36+i*728/(rates.length-1),hi===lo?80:135-(v-lo)*110/(hi-lo)]);
  const nodes=xy.map(([x,y],i)=>`<circle cx="${x}" cy="${y}" r="4" fill="#007953"><title>${esc(events[i].published)} · ${number(rates[i])} token/s</title></circle>`);
  const records=events.map(e=>`<tr><td>${esc(e.published)}</td><td>${number(e.generation_tps)}</td><td><a class="plain" href="#result=${e.id}">#${e.issue} ↗</a></td></tr>`);
  return heading+`<p>${t("按 GitHub 议题发布时间等距排列。记录可能来自不同用户和设备。","Equally spaced by GitHub publication order. Measurements can come from different people and machines.")}</p>
    <div class="two">${select("device",t("设备","Hardware"),choices,device)}<p>${number(lo)} – ${number(hi)} token/s · n=${events.length}</p></div>
    <svg class="trend" viewBox="0 0 800 160" aria-hidden="true"><path d="M36 25H764M36 80H764M36 135H764" stroke="#d5e6dd"/>
    <polyline points="${xy.map(p=>p.join(",")).join(" ")}" stroke="#007953" stroke-width="2.8" fill="none"/>${nodes.join("")}</svg>
    <div class="pages"><span>${esc(events[0].published.slice(0,10))}</span><span>${esc(events.at(-1).published.slice(0,10))}</span></div>
    <details><summary>${t("查看数值","Show values")}</summary><div class="scroll"><table><thead><tr><th>UTC</th><th>token/s</th><th>GitHub</th></tr></thead><tbody>${records.join("")}</tbody></table></div></details>`;
}
function drawCompare() {
  const scopedIDs=new Set(scoped().map(e=>e.id));
  const choices=[...groups].filter(([,rows])=>rows.length>=2 && rows.some(e=>scopedIDs.has(e.id)));
  if (!choices.length) {
    $("comparisons").innerHTML=`<div class="row"><span class="disc">${icon(3)}</span><div><h3>${t("还需同组成绩","Waiting for a matched pair")}</h3>
       <p>${t("当两条成绩的模型、引擎和工作负载匹配时，这里会显示设备对比。查看历史需要同配置的多次公开提交。","Hardware comparisons require two ranked results for the same model, engine and workload. Speed history requires repeated public submissions for the same hardware configuration.")}</p></div></div>`;
    return;
  }
  if (!choices.some(([k])=>k===cohort)) cohort=choices[0][0];
  const group=groups.get(cohort);
  const a=group.find(e=>e.id===left) || group.find(e=>scopedIDs.has(e.id)) || group[0];
  const b=group.find(e=>e.id===right && e!==a) || group.find(e=>hardware(e)!==hardware(a)) || group.find(e=>e!==a);
  left=a.id; right=b.id;
  const optionsFor = rows => rows.map(e=>[e.id,hardware(e)+" · "+e.id.slice(0,7)]);
  const med=board.stats.cohorts.find(g=>g.cohort===cohort);
  const metrics=[["generation_tps","token/s"],["ttft_s",t("首段等待 · s","First text · s")],["total_s",t("总耗时 · s","Total time · s")]];
  if (a.power_source && a.power_source===b.power_source) metrics.push(["joules_per_token","J/token"]);
  const lines=metrics.map(([key,name])=>{
    const diff=100*(b[key]/a[key]-1);
    return `<tr><td>${name}</td><td>${number(a[key],3)}</td><td>${number(b[key],3)}</td><td>${diff>0?"+":""}${number(diff,1)}%</td></tr>`;
  }).join("");
  $("comparisons").innerHTML=select("group",t("选择匹配组","Matched group"),choices.map(([k,rows])=>[k,label(rows[0])]),cohort)+
    `<p>${t("组内中位数","Group medians")} · ${number(med.median_generation_tps)} token/s · TTFT ${number(med.median_ttft_s,3)} s · n=${med.count}</p>
    <div class="two">${select("left","A",optionsFor(group),left)}${select("right","B",optionsFor(group.filter(e=>e!==a)),right)}</div>
    <div class="row"><button data-action="swap">${t("交换","Swap")} A ⇄ B</button><button data-copy="#compare=${left}.${right}">${t("复制对比链接","Copy comparison")}</button></div>
    <div class="scroll"><table><thead><tr><th>${t("指标","Metric")}</th>
    <th><a href="#result=${left}" class="plain">A ↗</a></th><th><a href="#result=${right}" class="plain">B ↗</a></th><th>Δ B / A</th></tr></thead><tbody>${lines}</tbody></table></div>
    <p>${t("能耗仅在两项功耗来源一致且完整时比较。","Energy comparisons require complete readings from the same source.")}</p>`+multiDevice(cohort)+historyPlot(group);
}
function showEntry(id) {
  const e=items.find(r=>r.id===id);
  if (!e) {
    $("entry").innerHTML=`<div class="sectionHead"><h3>${t("当前快照中没有这条成绩。","This result is absent from the snapshot.")}</h3><button data-action="refresh">${t("从 GitHub 刷新","Refresh from GitHub")}</button><button data-action="close">×</button></div>`;
  } else {
    const key=profiles.get(id);
    const info=[
      [t("成绩代号","Result alias"),"Mac-"+id.slice(0,10)],
      [t("设备","Hardware"),hardware(e)],[t("后端与版本","Backend & version"),e.backend+" · "+e.quantization+" · v"+e.version],
      [t("生成速度","Generation"),number(e.generation_tps)+" token/s · "+e.generation_source],
      [t("首段等待 / 总耗时","First text / total"),number(e.ttft_s,3)+" s / "+number(e.total_s,3)+" s"],
      ["J/token",number(e.joules_per_token,4)],
      [t("样本 / 预热","Samples / warmups"),e.sample_count+" / "+e.warmup],
      [t("上下文 / 并发","Context / slots"),e.context+" / "+e.concurrency],
      [t("目标输入 / 输出","Target in / out"),e.input_tokens+" / "+e.output_tokens],
      [t("实测输入 / 输出","Observed in / out"),number(e.actual_input_tokens,1)+" / "+number(e.actual_output_tokens,1)],
      [t("发布时间","Published"),e.published],[t("审核","Review"),[reviews()[e.review],...e.flags].join(" · ")]
    ];
    const fields=["id","cohort","seed","model_digest","engine_digest","workload_digest","length_digest","evidence_digest","power_source"];
    const dl=rows=>"<dl>"+rows.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")+"</dl>";
    $("entry").innerHTML=`<div class="sectionHead"><h2>${esc(e.model)}</h2><button data-action="close" aria-label="${t("关闭","Close")}">×</button></div>
      <div class="shareBlock"><strong>${number(e.generation_tps)} token/s</strong><small>${esc(hardware(e))} · ${esc(e.backend)} · ${esc(e.quantization)} · ${reviews()[e.review]}</small></div>
      <div class="row">${reviewBadge(e)} ${deviceLink(e)}</div>
      <div class="row"><button class="green" data-copy="#result=${e.id}">${t("复制成绩链接","Copy link")}</button>
      ${e.issue?`<a href="${src(e)}" class="plain">GitHub #${e.issue} ↗</a>`:""}
      <a class="plain" href="#cohort=${e.cohort}">${t("同组","Group")} ↗</a>
      ${key?`<a class="plain" href="#profile=${key}">${t("签名者","Profile")} ↗</a>`:""}</div>
      ${e.issue?`<div class="row"><button data-social="${e.id}">${t("分享成绩","Share result")} ↗</button>
        <button data-badge="${e.id}">${t("复制 README 徽章","Copy README badge")}</button>
        <a class="plain" href="${apiRoot}scores/${e.id}.json">JSON ↗</a></div>`:""}
      ${dl(info)}${ledger(e)}<details><summary>${t("公开证据","Public evidence")}</summary>${dl(fields.map(k=>[k,e[k]]))}${key?dl([["Ed25519 · SHA-256",key]]):""}</details>`;
  }
  if (!$("detail").open) $("detail").showModal();
}
function route() {
  const hash=location.hash;
  verifyRoute(hash);
  if (/^#result=[a-f0-9]{64}$/.test(hash)) {
    showEntry(hash.slice(8));
    return;
  }
  if ($("detail").open) $("detail").close();
  const next=/^#((profile|device)=[a-f0-9]{64}|cohort=[a-f0-9]{16})$/.test(hash)?hash:"";
  if (scope!==next) {
    scope=next; filters={}; mode="all"; page=0; cohort="";
    drawFilters(); drawResults(); drawCompare();
  }
  if (next) $("leaderboard").scrollIntoView();
  if(/^#compare=[a-f0-9]{64}\.[a-f0-9]{64}$/.test(hash)){
    const [a,b]=hash.slice(9).split(".");
    const first=items.find(e=>e.id===a&&e.rank!=null);
    if(first&&a!==b&&groups.get(first.cohort)?.some(e=>e.id===b)){
      left=a;right=b;cohort=first.cohort;drawCompare();
    }else $("comparisons").textContent=t("快照中未找到可比较的两条成绩。请刷新。","This pair is absent or no longer comparable. Refresh to check for updates.");
    $("compare").scrollIntoView();
  }
}
function download(name,payload,mime) {
  const a=document.createElement("a");
  a.href=URL.createObjectURL(new Blob([payload],{type:mime}));
  a.download=name; a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),3000);
}
async function copy(value,button) {
  try {
    await navigator.clipboard.writeText(value);
    const before=button.textContent;
    button.textContent=t("已复制","Copied");
    setTimeout(()=>button.textContent=before,1800);
  } catch { window.prompt(t("复制下方内容","Copy the text below"),value); }
}
function render() {
  document.documentElement.lang=zh?"zh-CN":"en";
  document.title=t("LocalBench · Apple Silicon 全球性能榜","LocalBench · Apple Silicon Leaderboard");
  $("language").textContent=zh?"EN":"中文";
  document.querySelectorAll("[data-zh]").forEach(e=>e.textContent=zh?e.dataset.zh:preset[e.dataset.index]);
  if (board.source!=="github") {
    $("source").hidden=false;
    $("source").textContent=board.source==="preview"?t("本地预览 · 仅供测试，请勿发布","Private preview · Test data only. Do not publish."):
      t("离线构建 · 未同步 GitHub","Offline build · GitHub sync was off");
  }
  const s=board.stats;
  $("stats").innerHTML=[[s.entries,t("公开成绩","Results")],[s.models,t("模型","Models")],[s.chips,t("芯片型号","Chip variants")],[s.cohorts.length,t("可排名组","Ranked groups")]]
    .map(([v,name],i)=>`<div class="stat"><i>${icon(i)}</i><div><strong>${v}</strong><span>${name}</span></div></div>`).join("");
  if(!s.entries) $("stats").innerHTML=features();
  drawCatalog();
  $("updated").textContent=t("快照","Snapshot")+" · "+board.generated.slice(0,16).replace("T"," ")+" UTC";
  $("downloads").innerHTML=["scores","stats","profiles"].map(k=>`<a class="button" href="api/v1/${k}.json" data-json="${k}" download>api/v1/${k}.json ↓</a>`).join("");
  drawFilters(); drawResults(); drawCompare();
}
const updateURL="https://raw.githubusercontent.com/FLAMINGOFF/LocalBench/board-data/api/v1/scores.json";
// This snapshot is produced by the v3 Python verifier. Bound all fetched data
// and validate the identifiers, numeric attributes and links used in this DOM.
function validSnapshot(data) {
  const hash=x=>typeof x==="string" && /^[0-9a-f]{64}$/.test(x);
  const group=x=>typeof x==="string" && /^[0-9a-f]{16}$/.test(x);
  const count=x=>Number.isSafeInteger(x)&&x>=0;
  const safe=x=>typeof x==="string" && x.length<=90 && /^[a-zA-Z0-9 ._:/-]+$/.test(x);
  const s=data?.stats;
  return data?.api_version===1 && data.source==="github" && Number.isFinite(Date.parse(data.generated)) &&
    typeof data.generated==="string" && Array.isArray(data.entries) && data.entries.length<=65536 && validCatalog(data) &&
    s?.entries===data.entries.length && [s.models,s.chips,s.ranked,s.profiles].every(count) &&
    Array.isArray(s.cohorts) && s.cohorts.every(c=>group(c.cohort)&&count(c.count)&&
      Number.isFinite(c.median_generation_tps)&&Number.isFinite(c.median_ttft_s)) &&
    Object.entries(data.profiles).every(([k,list])=>hash(k)&&Array.isArray(list)&&list.every(hash)) &&
    data.entries.every(e=>e.v===3 && e.synthetic===false && e.status==="complete" &&
      e.source==="github" && e.suite==="performance" && hash(e.id) && group(e.cohort) &&
      (e.rank===null || (count(e.rank)&&e.rank>0&&s.cohorts.some(c=>c.cohort===e.cohort))) &&
      count(e.issue)&&count(e.memory_gib)&&count(e.context)&&[e.generation_tps,e.ttft_s,e.total_s].every(Number.isFinite) &&
      (e.joules_per_token===null||Number.isFinite(e.joules_per_token)) &&
      (e.published===null || (typeof e.published==="string" && Number.isFinite(Date.parse(e.published)))) &&
      [e.model,e.chip,e.backend,e.quantization,e.version,e.review].every(safe) &&
      Object.hasOwn(reviews(),e.review) && Array.isArray(e.flags) && e.flags.every(safe));
}
$("refresh").onclick=async()=>{
  $("refresh").disabled=true;
  const status=$("refreshStatus");
  status.textContent=t("正在读取公开快照…","Reading public snapshot…");
  try {
    const response=await fetch(updateURL,{credentials:"omit",referrerPolicy:"no-referrer",redirect:"error",
      cache:"no-store",signal:AbortSignal.timeout(12000)});
    if(!response.ok) throw Error();
    let bytes=0, raw="";
    const stream=response.body.getReader(), decoder=new TextDecoder("utf-8",{fatal:true});
    while(true) {
      const {value,done}=await stream.read();
      if(done) break;
      bytes+=value.length;
      if(bytes>67108864) {await stream.cancel();throw Error();}
      raw+=decoder.decode(value,{stream:true});
    }
    raw+=decoder.decode();
    const data=JSON.parse(raw);
    if(!validSnapshot(data)) throw Error();
    board=data; items=board.entries; rawJSON=raw;
    clearDraft(); $("scoreFile").value="";
    rebuild(); catalogPage=0; filters={}; page=0; mode=board.stats.ranked?"ranked":"all";
    cohort=""; left=""; right=""; device="";
    $("source").hidden=true;
    render(); route();
    status.textContent=t("已载入 GitHub 公开快照。","Loaded the public GitHub snapshot.");
  } catch {
    status.textContent=t("更新失败，已保留本页快照。","Could not refresh. The current snapshot is still available.");
  } finally { $("refresh").disabled=false; }
};
const original="<!doctype html>\n"+document.documentElement.outerHTML.replace('id="directory"','id="directory" hidden');
$("saveHTML").onclick=()=>download("LocalBench.html",original.replace(originalJSON,()=>rawJSON.replaceAll("<","\\u003c").replaceAll(">","\\u003e").replaceAll("&","\\u0026")),"text/html;charset=utf-8");
$("copyCmd").onclick=e=>copy($("cmd").textContent,e.currentTarget);
$("language").onclick=()=>{zh=!zh;render();updatePrivacy();route();};
$("detail").oncancel=e=>{e.preventDefault(); location.hash=scope||"#leaderboard";};
document.addEventListener("click",event=>{
  const button=event.target.closest("button,a");
  if(!button) return;
  const {mode:m,action,copy:hash,json}=button.dataset;
  if (hash) copy(visibleURL(hash),button);
  const {catalog,step,config,kind,social,badge}=button.dataset;
  if(catalog){catalogTab=catalog;catalogPage=0;drawCatalog();}
  if(step){catalogPage+=Number(step);drawCatalog();}
  if(action==="refresh") $("refresh").click();
  if(action==="swap"){[left,right]=[right,left];drawCompare();}
  if(config){
    const selected=items.find(e=>e.id===config);
    if(selected){
      scope="";page=0;mode="all";
      filters=kind==="models"?{model:selected.model}:{chip:selected.chip,memory_gib:String(selected.memory_gib)};
      location.hash="#leaderboard";
      drawFilters();drawResults();drawCompare();
    }
  }
  if(badge) copy(`[![LocalBench](${apiRoot}badges/${badge}.svg)](${publicRoot}#result=${badge})`,button);
  if(social){
    const record=items.find(e=>e.id===social);
    if(record){
      const text=`LocalBench · ${record.model} · ${hardware(record)} · ${number(record.generation_tps)} token/s · ${reviews()[record.review]}`;
      const url=publicRoot+"#result="+social;
      if(navigator.share) navigator.share({title:"LocalBench",text,url}).catch(err=>{if(err.name!=="AbortError") copy(text+" "+url,button);});
      else copy(text+" "+url,button);
    }
  }
  if (json) {
    event.preventDefault();
    download(json+".json",json==="scores"?rawJSON:JSON.stringify(board[json]),"application/json");
  }
  if (m) {mode=m;page=0;drawFilters();drawResults();}
  if (action==="clear") {
    if(scope) location.hash="#leaderboard";
    else {mode="all";page=0;filters={};drawFilters();drawResults();}
  }
  if (action==="next" || action==="prev") {
    page+=action==="next"?1:-1;drawResults();$("leaderboard").scrollIntoView();
  }
  if (action==="close") location.hash=scope||"#leaderboard";
});
document.addEventListener("change",e=>{
  const {dataset,value,id}=e.target;
  if(dataset.filter) {filters[dataset.filter]=value;page=0;drawResults();return;}
  if(id==="group") cohort=value;
  if(id==="left") left=value;
  if(id==="right") right=value;
  if(id==="device") device=value;
  drawCompare();
});
window.addEventListener("hashchange",route);
