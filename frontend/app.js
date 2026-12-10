"use strict";
const $=s=>document.querySelector(s);
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const COLORS={Low:"#5a9367",Moderate:"#e3b341",High:"#e07a2d",Critical:"#a3162f",Info:"#3b5f8a"};
const S={area:localStorage.getItem("area")||"",radius:+(localStorage.getItem("radius")||5),lsLayer:null,user:null,token:sessionStorage.getItem("tok")||"",meta:null,rainMode:"published",pub:null,map:null,marker:null,overlay:null,last:null,calc:{}};

async function api(path,opts={}){
  const o={method:opts.method||"GET",headers:{}};
  if(S.token) o.headers.Authorization="Bearer "+S.token;
  if(opts.body){o.headers["Content-Type"]="application/json";o.body=JSON.stringify(opts.body);}
  const r=await fetch(path,o); let j={}; try{j=await r.json();}catch(e){}
  if(r.status===401&&S.token&&path!=="/api/login"){S.token="";S.user=null;sessionStorage.removeItem("tok");renderWho();showGate("Your session ended. Log in again.");}
  if(!r.ok) throw new Error(j.error||("Request failed ("+r.status+")"));
  return j;
}
function toast(t){const e=$("#toast");e.textContent=t;e.style.display="block";clearTimeout(toast.t);toast.t=setTimeout(()=>e.style.display="none",2600);}
const when=iso=>new Date(iso).toLocaleString([], {day:"numeric",month:"short",hour:"2-digit",minute:"2-digit"});

/* ---------- routing ---------- */
const PAGES=[["map","Check a place"],["rain","Rainfall"],["alerts","Alerts"],["evidence","Evidence"],["about","About"]];
function renderNav(){
  const pages=[...PAGES]; if(S.user&&S.user.role==="admin") pages.push(["admin","Admin"]);
  const cur=(location.hash||"#/map").slice(2);
  $("#nav").innerHTML=pages.map(([k,t])=>`<button data-p="${k}" ${cur===k?'aria-current="page"':""}>${t}</button>`).join("");
  $("#nav").querySelectorAll("button").forEach(b=>b.onclick=()=>go(b.dataset.p));
}
function go(p){location.hash="#/"+p;}
async function route(){
  const p=(location.hash||"#/map").slice(2)||"map";
  document.querySelectorAll(".page").forEach(e=>e.classList.toggle("on",e.id==="page-"+p));
  renderNav();
  if(p==="map"&&S.map) setTimeout(()=>S.map.invalidateSize(),50);
  if(p==="rain") loadRain();
  if(p==="alerts") loadAlerts();
  if(p==="evidence") loadEvidence();
  if(p==="about") renderAbout();
  if(p==="admin") loadAdmin();
}
window.addEventListener("hashchange",route);

/* ---------- account ---------- */
function renderWho(){
  $("#who").innerHTML=S.user?`<span class="small" style="margin-right:.6em">${esc(S.user.username)} (${esc(S.user.account_role||S.user.role)}${S.user.status==="pending"?", waiting for approval":""})</span><button class="btn small ghost" style="color:#fff;border-color:#fff" id="lo">Log out</button>`
    :`<button class="btn small" style="background:#fff;color:var(--ink)" id="li">Log in</button>`;
  if(S.user) $("#lo").onclick=async()=>{try{await api("/api/logout",{method:"POST"});}catch(e){} S.token="";S.user=null;sessionStorage.removeItem("tok");sessionStorage.removeItem("guest");renderWho();route();refreshBell();showGate();};
  else $("#li").onclick=()=>showGate();
}
/* ---------- rain chip and published state ---------- */
const SRC={official:"published",automatic:"automatic"};
/* a plain sentence when another reading shows heavier rain than the one in use */
function higherNote(n){
  const o=(n&&n.other_readings||[]).filter(x=>x.higher); if(!o.length) return "";
  const nm={official:"published",automatic:"automatic"};
  return o.map(x=>`The ${nm[x.source]} reading shows ${x.state}${x.stale?" (old, from "+x.day+")":""}, which is higher than the status in use. Do not assume the rain is calm.`).join(" ");
}
async function refreshPub(){
  try{S.pub=(await api("/api/rain/current")).current;}catch(e){S.pub=null;}
  const c=$("#rainchip");
  if(!S.pub){c.innerHTML='<i class="dot"></i><span>Rain: not available</span>';c.title="No rainfall status yet";}
  else{c.innerHTML=`<i class="dot ${S.pub.state}"></i><span>Rain: ${S.pub.state} (${SRC[S.pub.source]}${S.pub.stale?", old":""})${S.pub.hidden_risk?" ⚠":""}</span>`;c.title=`${S.pub.by}, for ${S.pub.day}`+(S.pub.hidden_risk?". "+higherNote(S.pub):"");}
  c.style.cursor="pointer";c.onclick=()=>go("rain");
  updateRainHelp(); refreshOverlay();
}
function updateRainHelp(){
  const m=S.rainMode,h=$("#rainhelp"),p=S.pub;
  if(m!=="published") h.textContent=`Scenario: the answer assumes the rain status is ${m}. Nothing is published.`;
  else if(!p) h.textContent="No rainfall status is available, so only the ground (terrain) rating is shown. Try a scenario above.";
  else h.textContent=p.source==="official"?`Using the status published by an authority: ${p.state}, for ${p.day}${p.stale?". It is more than 24 hours old, so treat it with care.":"."}`
    :`Using the automatic rainfall reading (${p.state}, for ${p.day}). An authority has not reviewed it${p.stale?" and it is old":""}.`;
  if(m==="published"&&p) h.textContent+=" "+(p.hidden_risk?higherNote(p):"")+(p.stale?" Old data can hide heavy rain: check for a newer update.":"");
}

/* ---------- map ---------- */
function overlayMode(){
  if(S.rainMode==="published") return S.pub&&S.pub.state&&S.pub.state!=="Unknown"?S.pub.state:"sus";
  return S.rainMode;
}
function renderLegend(){
  const m=overlayMode(),sus=m==="sus";
  const items=sus?[["Low ground rating",COLORS.Low],["Medium",COLORS.Moderate],["High",COLORS.High]]:[["Low",COLORS.Low],["Moderate",COLORS.Moderate],["High",COLORS.High],["Critical",COLORS.Critical]];
  $("#legend").innerHTML=`<b>${sus?"Terrain only":"Risk with rain: "+m}</b><br>`+items.map(([t,c])=>`<i style="background:${c}"></i>${t}`).join("<br>");
}
function refreshOverlay(){
  renderLegend();
  if(S.overlay&&S.meta){S.overlay.setUrl(`/api/overlay/${overlayMode()}.png?t=${Date.now()}`);}
}
function initMap(){
  if(!window.L){$("#map").innerHTML='<p style="padding:20px">The map needs an internet connection to load. You can still check places with the town list or coordinates.</p>';return;}
  const b=S.meta.bounds; S.map=L.map("map").fitBounds(b);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png",{maxZoom:17,attribution:"© OpenStreetMap contributors"}).addTo(S.map);
  S.overlay=L.imageOverlay(`/api/overlay/${overlayMode()}.png`,b,{opacity:.85,interactive:false}).addTo(S.map);
  S.map.on("click",e=>{setCoords(e.latlng.lat,e.latlng.lng);check();});
}
function setCoords(la,lo){$("#lat").value=la.toFixed(5);$("#lon").value=lo.toFixed(5);}
async function check(){
  const la=$("#lat").value.trim(),lo=$("#lon").value.trim(); if(!la||!lo){toast("Enter latitude and longitude, or click the map.");return;}
  const out=$("#result"); out.innerHTML='<p class="muted">Checking…</p>';
  try{
    const r=await api(`/api/point?lat=${encodeURIComponent(la)}&lon=${encodeURIComponent(lo)}&rain=${encodeURIComponent(S.rainMode)}`);
    S.last=r; if(S.map&&window.L){
      if(S.marker)S.marker.remove(); S.marker=L.marker([+la,+lo]).addTo(S.map);
      if(S.lsLayer)S.lsLayer.remove(); S.lsLayer=L.layerGroup().addTo(S.map);   // the mapped landslides nearest to the clicked spot
      ((r.history&&r.history.closest)||[]).forEach(x=>L.circleMarker([x.lat,x.lon],{radius:6,color:"#fff",weight:1.5,fillColor:"#1b1b1b",fillOpacity:.9}).bindTooltip(`Mapped landslide${x.year?", "+x.year:""}, ${x.distance_m} m ${x.direction}`).addTo(S.lsLayer));
    }
    renderResult(r); if(innerWidth<=860) out.scrollIntoView({behavior:"smooth"});
  }catch(e){out.innerHTML=`<div class="note bad">${esc(e.message)}</div>`;}
}
function matrixHTML(r){
  const SUS=["Low","Medium","High"],RAIN=["Normal","Watch","Warning"],M=[["Low","Low","Moderate"],["Low","Moderate","High"],["Moderate","High","Critical"]];
  const ri=r.rain&&RAIN.includes(r.rain.state)?RAIN.indexOf(r.rain.state):-1; let h='<div class="matrix"><div class="h"></div>'+RAIN.map(x=>`<div class="h">Rain ${x.toLowerCase()}</div>`).join("");
  for(let i=0;i<3;i++){h+=`<div class="r">Ground ${SUS[i].toLowerCase()}</div>`;
    for(let j=0;j<3;j++){const on=(i+1===r.sus_class&&j===ri);const c=COLORS[M[i][j]];
      h+=`<div class="${on?"on":""}" style="background:${on?c:c+"40"};color:${on&&M[i][j]!=="Moderate"?"#fff":"var(--ink)"}">${M[i][j]}</div>`;}}
  return h+"</div>";
}
function factorHTML(f){
  const up=f.effect>=0,w=Math.min(50,Math.abs(f.effect)*160);
  const u=f.unit==="°"?"°":(f.unit?" "+f.unit:""),cap=t=>t.charAt(0).toUpperCase()+t.slice(1);
  const val=f.value===null?"":` ${Math.round(f.value*10)/10}${esc(u)} here, ${Math.round(f.typical*10)/10}${esc(u)} is typical.`;
  return `<div class="factor"><b>${esc(f.factor)}</b><span class="muted small">${val}</span>
    <div class="bar"><i style="left:50%;width:1px;background:#8aa;height:8px"></i><i style="${up?"left:50%":"right:50%"};width:${w}%;background:${up?"var(--high)":"var(--rain)"}"></i></div>
    <div class="small muted">${up?"Pushes the rating up":"Pushes the rating down"} (${f.effect>0?"+":""}${f.effect}). ${cap(esc(f.meaning))}.</div></div>`;
}
const slopeWord=d=>d<10?"gentle":d<25?"moderate":d<35?"steep":"very steep";
const SRCNAME={official:"published by an authority",automatic:"automatic reading, not yet reviewed by an authority",scenario:"a scenario you chose, not real rain"};
function rainBlock(r){
  const n=r.rain; if(!n) return '<p class="muted">No rainfall status is available right now. Choose a scenario above to see how rain would change the answer.</p>';
  const rows=(n.windows||[]).filter(w=>w.mm!==null).map(w=>`<span>${w.days}-day ${w.mm} mm</span>`).join("");
  return `<p><span class="badge ${n.state}">${n.state}</span> <span class="src ${n.source}${n.stale?" stale":""}">${SRCNAME[n.source]}${n.stale?" (old)":""}</span>${n.demo?' <span class="demotag">DEMO data</span>':""}</p>
    ${rows?`<div class="mini">${rows}</div>`:""}
    ${n.why?`<p class="small muted">${esc(n.why)}${n.station?` Reading nearest to this spot: ${esc(n.station)}.`:""}${n.trend?` The last 3 days are ${n.trend}.`:""}</p>`:""}
    ${n.stale?'<div class="note">This rainfall status is old and may not show the rain falling now. Check for newer official updates.</div>':""}
    ${n.hidden_risk?`<div class="note bad">${esc(higherNote(n))}</div>`:""}`;
}
function landslideBlock(h){
  const rows=(h.closest||[]).map(x=>`<tr><td>${x.distance_m} m ${esc(x.direction)}</td><td>${x.year||"year unknown"}</td><td>${esc(x.kind||"type unknown")}${x.near_road?", by a road":""}</td></tr>`).join("");
  const years=Object.entries(h.years_within_3km).map(([y,n])=>`${n} from ${y}`).join(", ");
  return `<p><b>${h.within_1km}</b> within 1 km and <b>${h.within_3km}</b> within 3 km${years?` (${esc(years)})`:""}. The closest is ${h.nearest_m} m away. The five closest are dots on the map.</p>
    <table class="ls"><tr><th>Distance</th><th>Year</th><th>Kind</th></tr>${rows}</table>`;
}
function renderResult(r){
  const out=$("#result");
  const L=r.location||{name:"Selected spot",detail:""};
  const head=`<div class="loc">${esc(L.name)}</div><div class="small muted">${(+r.lat).toFixed(5)}, ${(+r.lon).toFixed(5)}${L.detail?" · "+esc(L.detail):""}</div>`;
  if(!r.inside){out.innerHTML=`<hr style="border:0;border-top:1px solid var(--line);margin:1em 0"><div class="report">${head}<div class="note">${esc(r.message)}</div></div>`;return;}
  const risk=r.risk,h=r.history,col=risk?COLORS[risk]:"";
  const verdict=risk?`<div class="verdict ${risk}" style="background:${col}"><span>Combined risk level</span><b>${risk}</b><span class="small">Ground ${r.sus_name.toLowerCase()} + rain ${r.rain.state.toLowerCase()}${r.rain.source==="scenario"?" (scenario)":""}</span></div>`
    :`<div class="verdict none"><span>Terrain only</span><b>Ground rating ${esc(r.sus_name.toLowerCase())}</b><span class="small">The combined risk needs a rainfall status.</span></div>`;
  const here=(r.alerts_here||[]).map(a=>`<div class="alert ${a.level}"><span class="badge ${a.level}">${a.level}</span> <b>${esc(a.title)}</b></div>`).join("");
  out.innerHTML=`<hr style="border:0;border-top:1px solid var(--line);margin:1em 0"><div class="report">
    ${head}${verdict}
    <h3>Recommended safety action</h3>
    <div class="todo" style="border-color:${col||"var(--ink)"}">${r.advice?esc(r.advice):"No combined risk yet. Keep an eye on official rainfall updates and alerts for your area."}</div>
    ${here?`<h3>Active alerts for this spot</h3>${here}`:""}
    <h3>The ground here</h3>
    <div class="facts"><div class="fact"><b>${r.terrain.elevation_m} m</b><span>Elevation</span></div>
      <div class="fact"><b>${r.terrain.slope_deg}°</b><span>Slope angle (${slopeWord(r.terrain.slope_deg)})</span></div>
      <div class="fact"><b>${esc(r.sus_name)}</b><span>Terrain susceptibility</span></div></div>
    <p class="small muted">Susceptibility score ${r.score}, higher than ${r.rank}% of the study area. It is a ranking, not a probability. Local relief is ${r.terrain.relief_m} m.</p>
    ${r.factors.slice(0,3).map(factorHTML).join("")}
    <h3>Current rainfall status</h3>${rainBlock(r)}
    <h3>How ground and rain combine</h3>${matrixHTML(r)}
    <h3>Nearby historical landslides</h3>${landslideBlock(h)}
    <div class="row" style="margin-top:.8em;gap:8px;flex-wrap:wrap"><a class="btn small" id="spotpdf" href="/api/report/point.pdf?lat=${encodeURIComponent(r.lat)}&lon=${encodeURIComponent(r.lon)}&rain=${encodeURIComponent(S.rainMode)}" download>Download report (PDF)</a>
    <button class="btn ghost small" id="askspot">Ask the assistant about this spot</button></div>
    <div class="note ok small" style="margin-top:.8em">This is decision support, not an official warning. Follow the Kerala State Disaster Management Authority and the India Meteorological Department. In an emergency call 112.</div></div>`;
  $("#askspot").onclick=()=>openAI("What is the risk here and what should I do?",true);
}
function initPanel(){
  const sel=$("#place");
  S.meta.places.filter(p=>p.inside).forEach(p=>sel.insertAdjacentHTML("beforeend",`<option value="${p.lat},${p.lon}">${esc(p.name)}</option>`));
  sel.onchange=()=>{if(!sel.value)return;const [a,b]=sel.value.split(",");setCoords(+a,+b);if(S.map)S.map.setView([+a,+b],13);check();};
  $("#go").onclick=check;
  $("#geo").onclick=()=>{if(!navigator.geolocation){toast("Your browser cannot share location.");return;}
    navigator.geolocation.getCurrentPosition(p=>{setCoords(p.coords.latitude,p.coords.longitude);if(S.map)S.map.setView([p.coords.latitude,p.coords.longitude],13);check();},()=>toast("Location was not shared."));};
  $("#rainseg").querySelectorAll("button").forEach(b=>b.onclick=()=>{
    S.rainMode=b.dataset.m;$("#rainseg").querySelectorAll("button").forEach(x=>x.setAttribute("aria-pressed",x===b));
    updateRainHelp();refreshOverlay();if($("#lat").value&&$("#lon").value)check();});
  ["lat","lon"].forEach(i=>$("#"+i).addEventListener("keydown",e=>{if(e.key==="Enter")check();}));
}

/* ---------- rainfall page ---------- */
const WIN=[1,3,7,15];
function xpos(p){ // non-linear scale so the 90-100th percentile zone is readable
  if(p<=50) return p/50*30; if(p<=90) return 30+(p-50)/40*30; if(p<=97) return 60+(p-90)/7*20; return 80+(p-97)/3*20;
}
function windowsHTML(rows,total=false){
  return rows.map(w=>`<div class="win"><div><b>${w.days}-day</b></div><div>${w.mm===null?'<span class="muted">not given</span>':w.mm+" mm"}</div>
    <div>${w.pct===null?"":`<div class="track"><div class="pin" style="left:${xpos(w.pct)}%"></div></div>
    <div class="small muted">Higher than ${w.pct.toFixed(0)}% of monsoon periods. Watch from ${w.watch_mm} mm, Warning from ${w.warn_mm} mm.</div>`}</div></div>`).join("");
}
function stateHTML(e){
  if(e.state==="Unknown") return '<p class="muted">Enter at least one total.</p>';
  return `<p><span class="badge ${e.state}">${e.state}</span> ${esc(e.why)}</p>`;
}
const ago=h=>h<1?"less than an hour ago":h<48?Math.round(h)+" hours ago":Math.round(h/24)+" days ago";
function renderMonitor(st){
  const c=st.current,a=st.automatic,m=st.monitor||{},mon=$("#monitor");
  if(!c) mon.innerHTML='<div class="note">No rainfall status yet. An authority can publish totals below, or the automatic reading fills in when the server can reach the weather service.</div>';
  else mon.innerHTML=`<div class="status"><span class="big">${c.state}</span><span class="badge ${c.state}">${c.state}</span>
      <span class="src ${c.source}${c.stale?" stale":""}">${c.source==="official"?"Published by "+esc(c.by):(c.demo?esc(c.by):"Automatic reading, not reviewed")}${c.stale?" (old)":""}</span>${c.demo?' <span class="demotag">DEMO data</span>':""}</div>
    <p>${esc(c.why||"")}</p>
    <p class="small muted">For ${esc(c.day)}, updated ${ago(c.age_hours)}.${c.source==="automatic"?" The map uses this because it is the highest fresh reading."+(c.station?" It comes from the wettest weather point ("+esc(c.station)+").":""):" The map uses the highest fresh reading, so a calm reading cannot hide heavy rain."}${c.hidden_risk?" <b>"+esc(higherNote(c))+"</b>":""}
    ${a&&a.trend?` The last 3 days are <b>${a.trend}</b> compared with the 3 days before.`:""}
    ${a&&a.outlook?` Forecast for the next 3 days: ${a.outlook_3day} mm, which would be rated <b>${a.outlook_state}</b>. (The forecast never changes the status.)`:""}</p>`;
  const stf=S.user&&["authority","admin"].includes(S.user.role);
  mon.innerHTML+=`<p class="small muted">${m.enabled?`Automatic readings are on (every ${Math.round(m.every_minutes/60*10)/10} hours).`:"Automatic readings are off."}
    ${m.last_ok?` Last success ${when(m.last_ok)}.`:""}</p>${m.error?`<div class="note">${esc(m.error)}</div>`:""}
    ${stf?'<button class="btn small ghost" id="refreshbtn">Refresh automatic reading now</button>':""}`;
  if(stf)$("#refreshbtn").onclick=async()=>{try{await api("/api/rain/refresh",{method:"POST"});toast("Rainfall refreshed");loadRain();}catch(e){toast(e.message);}};
  // 15-day chart (past days solid, forecast days striped)
  const d=a?[...a.daily.map(x=>({...x,fc:false})),...a.outlook.map(x=>({date:x.date,mm:x.mm||0,fc:true}))]:[];
  $("#daily").innerHTML=!d.length?'<p class="muted">The daily chart appears once an automatic reading is available.</p>':
    `<div class="days" role="img" aria-label="Daily rainfall for the last 15 days and a 3-day forecast">${d.map(x=>`<div class="${x.fc?"fc":""}" style="height:${Math.max(2,x.mm/Math.max(...d.map(y=>y.mm),10)*100)}%" title="${x.date}: ${x.mm} mm${x.fc?" (forecast)":""}"></div>`).join("")}</div>
     <div class="dayl">${d.map(x=>`<span>${+x.date.slice(8)}</span>`).join("")}</div>
     <p class="small muted">Millimetres per day, averaged over six points in Wayanad. Striped bars are the forecast. Day of month under each bar. Peak day: ${Math.max(...d.filter(x=>!x.fc).map(x=>x.mm))} mm.</p>`;
  $("#stations").innerHTML=!(a&&a.stations&&a.stations.length)?'<p class="muted">Per-point totals appear with the automatic reading.</p>':
    `<table><tr><th>Point</th><th class="n">1 d</th><th class="n">3 d</th><th class="n">7 d</th><th class="n">15 d</th><th>Status</th></tr>${a.stations.map(x=>`<tr><td>${esc(x.name)}</td><td class="n">${x.totals.r1}</td><td class="n">${x.totals.r3}</td><td class="n">${x.totals.r7}</td><td class="n">${x.totals.r15}</td><td><span class="badge ${x.state}">${x.state}</span></td></tr>`).join("")}</table>
     <p class="small muted">Millimetres. Each town on the map uses the point nearest to it when the automatic reading is in use. These are weather-model values, so they can differ from rain gauges.</p>`;
  $("#pubhist").innerHTML=(st.history||[]).length?`<h3 style="margin-top:1em">Recent publications</h3><table><tr><th>For</th><th class="n">1 d</th><th class="n">3 d</th><th class="n">7 d</th><th class="n">15 d</th><th>By</th></tr>${st.history.map(x=>`<tr><td>${esc(x.day)}</td><td class="n">${x.r1}</td><td class="n">${x.r3}</td><td class="n">${x.r7}</td><td class="n">${x.r15}</td><td>${esc(x.by)}</td></tr>`).join("")}</table>`:"";
}
async function loadRain(){
  await refreshPub();
  let st={};try{st=await api("/api/rain/status");}catch(e){}
  renderMonitor(st);
  const p=st.official,el=$("#pub");
  if(!p) el.innerHTML='<div class="note">No rainfall has been published yet. An authority can publish the latest totals on this page.</div>';
  else el.innerHTML=`${stateHTML(p)}${windowsHTML(p.windows)}<p class="small muted">Totals ending ${esc(p.day)}, published by ${esc(p.by)} (${p.age_hours} hours ago).</p>${p.stale?'<div class="note">These totals are more than 24 hours old.</div>':""}`;
  if(!$("#calc").children.length){
    $("#calc").innerHTML=WIN.map(k=>`<label for="c${k}">Last ${k} ${k===1?"day":"days"} (mm)</label><input id="c${k}" inputmode="decimal" placeholder="e.g. ${[40,100,180,320][WIN.indexOf(k)]}">`).join("");
    WIN.forEach(k=>$("#c"+k).addEventListener("input",calc));
    try{const n=await api("/api/rain/notable");$("#notable").innerHTML='<option value="">Choose…</option>'+n.items.map(i=>`<option value="${i.date}">${esc(i.label)} (${i.state})</option>`).join("");
      $("#replaydate").min=n.first;$("#replaydate").max=n.last;$("#replaylabel").textContent=`Or any date from ${n.first.slice(0,4)}–${n.last.slice(0,4)}`+(n.demo_from?` (${n.demo_from.slice(0,4)} is demo data)`:"");
      const ys=n.years.slice().reverse();$("#yearsel").innerHTML=ys.map(y=>`<option value="${y}">${y}${n.demo_from&&y>=+n.demo_from.slice(0,4)?" (demo data)":""}</option>`).join("");
      $("#yearsel").onchange=()=>loadYear($("#yearsel").value);loadYear(ys[0]);}catch(e){}
    $("#notable").onchange=()=>{if($("#notable").value){$("#replaydate").value=$("#notable").value;replay();}};
    $("#replaybtn").onclick=replay; $("#publish").onclick=publish; $("#livebtn").onclick=fetchLive;
  }
  $("#pubbox").style.display=S.user&&["authority","admin"].includes(S.user.role)?"block":"none";
  $("#pendnote").style.display=S.user&&S.user.status==="pending"?"block":"none";
  if(!$("#pubday").value)$("#pubday").value=new Date().toISOString().slice(0,10);
}
async function calc(){
  const body={};WIN.forEach(k=>body["r"+k]=$("#c"+k).value.trim());
  try{const e=await api("/api/rain/evaluate",{method:"POST",body});S.calc=e;$("#calcres").innerHTML=stateHTML(e)+windowsHTML(e.windows);}
  catch(er){$("#calcres").innerHTML=`<div class="note bad">${esc(er.message)}</div>`;}
}
const MN=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
async function loadYear(y){
  const box=$("#yearview");$("#rainpdf").href="/api/report/rainfall.pdf?year="+encodeURIComponent(y);
  try{
    const r=await api("/api/rain/year/"+y),top=Math.max(...r.months.map(m=>Math.max(m.mm||0,m.avg||0)),10);
    box.innerHTML=`<div class="facts"><div class="fact"><b>${Math.round(r.total_mm)} mm</b><span>Total rain${r.demo?" (demo)":""}</span></div>
      <div class="fact"><b>${r.monsoon_days.Watch}</b><span>Monsoon days rated Watch</span></div>
      <div class="fact"><b>${r.monsoon_days.Warning}</b><span>Monsoon days rated Warning</span></div></div>
      <div class="yr" role="img" aria-label="Monthly rainfall in ${r.year} compared with the average">${r.months.map(m=>`<div class="c" title="${MN[m.month-1]}: ${m.mm===null?"no data":m.mm+" mm"} (average ${m.avg} mm)"><i style="height:${(m.mm||0)/top*100}%"></i><b style="bottom:${(m.avg||0)/top*100}%"></b></div>`).join("")}</div>
      <div class="yrl">${MN.map(m=>`<span>${m}</span>`).join("")}</div>
      <p class="small muted">Bars: rain in ${r.year}. Black marks: average for that month in the other years of 2015–2025. Data from ${r.first} to ${r.last}. Wettest month: ${(()=>{const w=r.months.filter(m=>m.mm!==null).sort((a,b)=>b.mm-a.mm)[0];return w?MN[w.month-1]+" ("+w.mm+" mm)":"n/a";})()}.</p>
      <table><tr><th>Wettest days</th><th class="n">Rain (mm)</th><th>Rated</th></tr>${r.wettest_days.map(x=>`<tr><td><a href="#" data-d="${x.date}">${x.date}</a></td><td class="n">${x.mm}</td><td><span class="badge ${x.state}">${x.state}</span></td></tr>`).join("")}</table>
      ${r.demo?'<div class="note small">The 2026 numbers are <b>demonstration data</b> built from the patterns of the real 2015–2025 record. They were not measured, and they are not used to set the Watch and Warning levels.</div>':""}`;
    box.querySelectorAll("a[data-d]").forEach(a=>a.onclick=e=>{e.preventDefault();$("#replaydate").value=a.dataset.d;replay();});
  }catch(e){box.innerHTML=`<div class="note bad">${esc(e.message)}</div>`;}
}
async function replay(){
  const d=$("#replaydate").value;$("#replayerr").textContent="";$("#replaynote").textContent="";if(!d)return;
  try{const r=await api("/api/rain/replay?date="+d);WIN.forEach(k=>$("#c"+k).value=r.totals["r"+k]??"");calc();toast("Replayed "+d);
    if(r.demo)$("#replaynote").textContent="This day is in the 2026 demonstration data, not measured rain.";}
  catch(e){$("#replayerr").textContent=e.message;}
}
async function fetchLive(){
  const b=$("#livebtn"),box=$("#liveinfo");b.disabled=true;b.textContent="Fetching…";$("#puberr").textContent="";box.innerHTML="";
  try{
    const r=await api("/api/rain/live");
    WIN.forEach(k=>$("#c"+k).value=r.totals["r"+k]);$("#pubday").value=r.as_of;calc();
    box.innerHTML=`<div class="note ok small"><b>Fetched for ${esc(r.as_of)}.</b> Next 3 days forecast: ${r.outlook.map(o=>`${o.date.slice(5)}: ${o.mm} mm`).join(", ")} (total ${r.outlook_3day} mm, which would be rated <b>${r.outlook_state}</b>). The forecast does not change the published status.<br>${esc(r.note)}</div>`;
  }catch(e){$("#puberr").textContent=e.message;}
  b.disabled=false;b.textContent="Fetch latest rainfall";
}
async function publish(){
  const body={day:$("#pubday").value};WIN.forEach(k=>body["r"+k]=$("#c"+k).value.trim());$("#puberr").textContent="";
  try{await api("/api/rain/publish",{method:"POST",body});toast("Published");await loadRain();}catch(e){$("#puberr").textContent=e.message;}
}

/* ---------- alerts, my areas, bell ---------- */
const isStaff=()=>S.user&&["authority","admin"].includes(S.user.role);
const seenSet=()=>{try{return new Set(JSON.parse(localStorage.getItem("seen")||"[]"));}catch(e){return new Set();}};
const markSeen=ids=>{const q=seenSet();ids.forEach(i=>q.add(i));localStorage.setItem("seen",JSON.stringify([...q].slice(-200)));};
function alertsURL(all){const q=new URLSearchParams();if(!S.user&&S.area){q.set("area",S.area);q.set("radius",S.radius);}if(all)q.set("all","1");return "/api/alerts?"+q;}
const isUnread=a=>a.relevant&&a.status!=="closed"&&(S.user?!a.acked_by_me:!seenSet().has(a.id));
S.showAll=false;
async function loadAlerts(){
  const r=await api(alertsURL(S.showAll)),alerts=r.alerts;
  renderAreas(r);
  $("#alertlist").innerHTML=(r.needs_area?'<div class="note">Choose your place above to see only the alerts that matter to you. Until then, every alert for the district is shown.</div>':"")+
   (alerts.length?alerts.map(a=>`<div class="alert ${a.level} ${a.status==="closed"?"closed":""}">
    <span class="badge ${a.level}">${a.level}</span> <b>${esc(a.title)}</b>${a.status==="closed"?' <span class="muted small">(closed)</span>':""}${isUnread(a)?' <span class="badge Info">New</span>':""}
    <p>${esc(a.message)}</p>
    <div class="small muted">${a.place?esc(a.place)+" and "+(a.radius_km||5)+" km around · ":"Whole district · "}${when(a.at)} · by ${esc(a.by)} · ${a.acks} confirmed${a.reach!==undefined?` · reaches ${a.reach} followers`:""}</div>
    ${a.why&&!isStaff()?`<div class="why">${esc(a.why)}</div>`:""}${!a.relevant?'<div class="why" style="color:var(--ink2)">Not for your areas</div>':""}
    <div style="margin-top:.5em">${S.user&&a.status!=="closed"?`<button class="btn small" data-ack="${a.id}" ${a.acked_by_me?"disabled":""}>${a.acked_by_me?"You confirmed":"I have seen this"}</button> `:""}
    ${isStaff()&&a.status!=="closed"?`<button class="btn small ghost" data-close="${a.id}">Close alert</button>`:""}</div></div>`).join("")
    :`<div class="card"><h2>No alerts for you</h2><p class="muted">There are no alerts for ${S.user||S.area?"your places":"the district"} at the moment.${r.hidden?` ${r.hidden} alert${r.hidden>1?"s are":" is"} for other areas.`:""}</p></div>`);
  if(!S.user) markSeen(alerts.map(a=>a.id)); refreshBell();
  document.querySelectorAll("[data-ack]").forEach(b=>b.onclick=async()=>{await api(`/api/alerts/${b.dataset.ack}/ack`,{method:"POST"});toast("Confirmed");loadAlerts();});
  document.querySelectorAll("[data-close]").forEach(b=>b.onclick=async()=>{await api(`/api/alerts/${b.dataset.close}/close`,{method:"POST"});toast("Closed");loadAlerts();});
  const f=$("#alertform");
  if(isStaff()){
    f.innerHTML=`<div class="card"><h2>New alert</h2>
      <label for="al">Level</label><select id="al"><option>Info</option><option>Moderate</option><option selected>High</option><option>Critical</option></select>
      <label for="at">Title</label><input id="at" maxlength="120">
      <label for="am">Message</label><textarea id="am" rows="4" maxlength="600"></textarea>
      <label for="ap">Who should receive it?</label><select id="ap"><option value="">Whole district (everyone)</option>${S.meta.places.map(p=>`<option>${esc(p.name)}</option>`).join("")}</select>
      <div id="arw" style="display:none"><label for="ar">Distance around that place</label><select id="ar"><option value="2">2 km</option><option value="5" selected>5 km</option><option value="10">10 km</option><option value="20">20 km</option></select>
      <p class="small muted">Only residents who follow a place within this distance will see it.</p></div>
      <button class="btn" id="asend" style="margin-top:.8em">Send alert</button><div class="err" id="aerr"></div></div>`;
    $("#ap").onchange=()=>$("#arw").style.display=$("#ap").value?"block":"none";
    $("#asend").onclick=async()=>{try{const x=await api("/api/alerts",{method:"POST",body:{level:$("#al").value,title:$("#at").value,message:$("#am").value,place:$("#ap").value,radius_km:$("#ar").value}});
      toast(`Alert sent. It reaches ${x.reach} follower${x.reach===1?"":"s"}.`);loadAlerts();}catch(e){$("#aerr").textContent=e.message;}};
  }else f.innerHTML=S.user&&S.user.status==="pending"?'<div class="card"><h2>Waiting for approval</h2><p class="muted">Your authority account has not been approved by an administrator yet, so you cannot send or close alerts. You can see alerts for your places like a resident.</p></div>':"";
}
function renderAreas(r){
  const box=$("#myareas"),opts=S.meta.places.map(p=>`<option>${esc(p.name)}</option>`).join("");
  const radius=sel=>`<select id="${sel}" style="width:auto">${[2,5,10,20].map(k=>`<option value="${k}" ${k===5?"selected":""}>within ${k} km</option>`).join("")}</select>`;
  if(isStaff()){box.innerHTML="<h2>Your view</h2><p class='muted'>Authorities see every alert. Choose who receives a new alert in the form.</p>";return;}
  const mine=S.user?r.areas:(S.area?[{place:S.area,radius_km:S.radius}]:[]);
  box.innerHTML=`<h2>Alerts for my places</h2>
    <p class="muted small">${S.user?"Saved to your account.":"Saved on this device. Log in to keep your places on every device."} You see alerts for these places and for the whole district.</p>
    <div class="areas">${mine.map(a=>`<span class="pill">${esc(a.place)}, ${a.radius_km} km<button data-rm="${esc(a.place)}" aria-label="Stop following ${esc(a.place)}">×</button></span>`).join("")||'<span class="muted small">No place chosen yet.</span>'}</div>
    <div class="row"><div><label for="newarea">${S.user?"Add a place":"My place"}</label><select id="newarea"><option value="">Choose…</option>${opts}</select></div>
      <div><label for="newrad">Distance</label>${radius("newrad")}</div><button class="btn" id="addarea" style="flex:0 0 auto">${S.user?"Add":"Show alerts"}</button></div>
    ${S.user?`<label for="minlvl">Lowest level I want to see</label><select id="minlvl" style="width:auto">${["Info","Moderate","High","Critical"].map(l=>`<option ${l===r.min_level?"selected":""}>${l}</option>`).join("")}</select>`:""}
    <label style="font-weight:400;margin-top:.8em"><input type="checkbox" id="showall" style="width:auto" ${S.showAll?"checked":""}> Also show alerts for other places${r.hidden?` (${r.hidden} hidden)`:""}</label>
    ${"Notification" in window&&Notification.permission==="default"?'<button class="btn small ghost" id="bnotif" style="margin-top:.6em">Turn on pop-up notifications on this device</button>':""}`;
  $("#addarea").onclick=async()=>{const pl=$("#newarea").value,rd=+$("#newrad").value;if(!pl){toast("Choose a place first.");return;}
    try{if(S.user)await api("/api/me/areas",{method:"POST",body:{place:pl,radius_km:rd}});else{S.area=pl;S.radius=rd;localStorage.setItem("area",pl);localStorage.setItem("radius",rd);}loadAlerts();}catch(e){toast(e.message);}};
  box.querySelectorAll("[data-rm]").forEach(b=>b.onclick=async()=>{if(S.user)await api("/api/me/areas/"+encodeURIComponent(b.dataset.rm),{method:"DELETE"});else{S.area="";localStorage.removeItem("area");}loadAlerts();});
  if($("#minlvl"))$("#minlvl").onchange=async()=>{await api("/api/me/prefs",{method:"POST",body:{min_level:$("#minlvl").value}});loadAlerts();};
  $("#showall").onchange=()=>{S.showAll=$("#showall").checked;loadAlerts();};
  if($("#bnotif"))$("#bnotif").onclick=async()=>{await Notification.requestPermission();loadAlerts();};
}
let bannerAlert=null;
async function refreshBell(){
  let r;try{r=await api(alertsURL(false));}catch(e){return;}
  const live=r.alerts.filter(a=>a.relevant&&a.status!=="closed"),un=live.filter(isUnread),n=$("#bellcount");
  n.textContent=un.length;n.style.display=un.length?"block":"none";$("#bell").title=un.length?`${un.length} new alert${un.length>1?"s":""} for you`:"No new alerts for you";
  const top=un.filter(a=>["High","Critical"].includes(a.level)).sort((x,y)=>y.id-x.id)[0],last=+localStorage.getItem("bannerSeen")||0;
  if(top&&top.id>last){bannerAlert=top;$("#banner").className="banner on "+top.level;$("#bannertext").textContent=`${top.level} alert${top.place?" for "+top.place:""}: ${top.title}`;
    if(S.polled&&"Notification" in window&&Notification.permission==="granted")new Notification("Landslide Sentinel: "+top.level,{body:top.title});}
  else if(!top)$("#banner").className="banner"; S.polled=true;
}
$("#bell").onclick=()=>go("alerts");
$("#bannerview").onclick=()=>{go("alerts");$("#bannerx").click();};
$("#bannerx").onclick=()=>{if(bannerAlert)localStorage.setItem("bannerSeen",bannerAlert.id);$("#banner").className="banner";};

/* ---------- evidence ---------- */
function hbars(obj,max,fmt=v=>v){return Object.entries(obj).sort((a,b)=>b[1]-a[1]).map(([k,v])=>`<div class="hbar"><span class="l">${esc(k)}</span><div class="t"><i style="width:${Math.max(1,v/max*100)}%"></i></div><span class="v">${fmt(v)}</span></div>`).join("");}
async function loadEvidence(){
  const e=await api("/api/evidence"),inv=e.inventory,cap=e.capture,fr=e.alert_frequency;
  const cvt=e.cv_terrain,by={};cvt.forEach(r=>{(by[r.model]=by[r.model]||{})[r.validation]=r;});
  const imp=e.importance,names={dem:"Elevation",slope:"Slope",relief:"Local relief",tpi:"Position on slope",curv:"Curvature",asp_sin:"Direction (sine)",asp_cos:"Direction (cosine)",rain:"Mean annual rain"};
  const impo={};Object.entries(imp).forEach(([k,v])=>impo[names[k]||k]=Math.max(0,v));
  $("#evidence").innerHTML=`<h1>Evidence</h1>
  <p>The landslides, terrain and rainfall behind this page are real records, and the numbers come from tests run on them. The places without a landslide are random points, not confirmed stable ground. Where the results are weak, we say so.</p>
  <div class="card"><h2>What the system is built on</h2>
    <p>${inv.n} mapped landslide locations in Wayanad from the Geological Survey of India inventory (the inventory has 282 records, but two records share the exact coordinates of another, so there are ${inv.n} distinct places; the model and these statistics use the ${inv.n} places), 30 m SRTM elevation, and daily rainfall from the India Meteorological Department for 2015–2025 (2020 is missing).</p>
    <p>${Math.round(inv.road_linked*100)}% of the landslides are linked to a named road. The inventory describes slopes beside roads much better than slopes far from them.</p></div>
  <div class="card"><h2>How well does the terrain model work?</h2>
    <p>We tested it two ways. A <b>random split</b> hides random landslides. A <b>spatial block</b> test hides whole 11 km areas, which is closer to predicting somewhere the model has not seen. The spatial result is the honest one.</p>
    <table><tr><th>Model</th><th class="n">Random split</th><th class="n">Spatial block</th></tr>
    ${Object.entries(by).map(([m,v])=>`<tr><td>${esc(m)}</td><td class="n">${v.random.auc.toFixed(2)}</td><td class="n">${v["spatial block"].auc.toFixed(2)}</td></tr>`).join("")}</table>
    <p class="small muted">Area under the ROC curve (AUC): 0.5 is a coin flip and 1.0 is perfect. This app uses the random forest.</p>
    <h3>In plain terms</h3>
    <p>With the spatial test, the <b>High</b> ground class covers ${Math.round(cap.high_area_share*100)}% of the study area and holds ${Math.round(cap.high_capture*100)}% of the mapped landslides. Medium and High together cover ${Math.round(cap.medhigh_area_share*100)}% of the area and hold ${Math.round(cap.medhigh_capture*100)}%. The model is clearly better than guessing, but it misses many landslides, so it is a guide and not a guarantee.</p></div>
  <div class="card"><h2>What matters most</h2><p>Fall in AUC when each factor is shuffled. Bigger means the model leans on it more. This chart comes from the gradient-boosting experiment with spatial blocks (which also tested mean annual rain); the map itself uses a random forest.</p>${hbars(impo,Math.max(...Object.values(impo))||1,v=>v.toFixed(3))}
    <p class="small muted">Slope and local relief lead. Mean annual rainfall did not help, because at 0.25° it barely changes across the district.</p></div>
  <div class="card"><h2>Rain: what Wayanad's records show</h2>
    <table><tr><th>Year</th><th class="n">Annual (mm)</th><th class="n">Wettest 3 days (mm)</th><th class="n">Landslides in inventory</th></tr>
    ${e.year_summary.map(y=>`<tr><td>${y.year}</td><td class="n">${Math.round(y.annual).toLocaleString()}</td><td class="n">${Math.round(y.max3d)}</td><td class="n">${y.events}</td></tr>`).join("")}</table>
    <div class="note">Landslide counts follow when the inventory was surveyed as much as the rain. 2019 had the heaviest 3-day rain but far fewer recorded landslides than 2018, and later years have none. Do not read these counts as a measure of how rain causes landslides.</div>
    <p>Under the Watch and Warning rule, <b>${(fr.watch_or_more*100).toFixed(0)}%</b> of June to September days in 2015–2025 would be Watch or Warning, and <b>${(fr.warning*100).toFixed(0)}%</b> would be Warning. That is how often an alert-level reaction would be triggered, and it matters because too many false alarms make people stop listening.</p>
    <h3>Replay of notable days</h3>
    <table>${e.notable.map(n=>`<tr><td>${n.date}</td><td>${esc(n.label)}</td><td><span class="badge ${n.state}">${n.state}</span></td></tr>`).join("")}</table>
    <div class="note bad">The only landslide with an exact date inside the rainfall record (27 June 2017, Highway 766) fell on a day rated Normal. The rain bands are not proven landslide thresholds.</div></div>`;
}

/* ---------- about ---------- */
function renderAbout(){
  $("#about").innerHTML=`<h1>About Landslide Sentinel</h1>
  <p>Landslide Sentinel answers two questions about a spot in Wayanad: how likely is the ground to fail, and is the rain unusual right now? It then combines the two.</p>
  <div class="card"><h2>How it works</h2>
    <p><b>The ground.</b> A random forest model learned from 280 real mapped landslide places (the inventory has 282 records, but two share the location of another record) and random places without landslides, using slope, elevation, local relief, position on the slope, curvature and slope direction from 30 m satellite elevation data. Every 120 m cell of the study area gets a score and a rating: Low (lowest half), Medium, or High (top 15%).</p>
    <p><b>The rain.</b> Rainfall totals for the last 1, 3, 7 and 15 days are compared with the real Wayanad history. Watch means at or above the 90th percentile in any period. Warning means the 97th.</p>
    <p><b>The result.</b> A 3 × 3 table combines the ground rating and the rain status into Low, Moderate, High or Critical.</p>
    <p><b>The people.</b> Residents read alerts and confirm them. Authorities publish rainfall and send alerts. Administrators manage accounts.</p></div>
  <div class="card"><h2>What it cannot do</h2>
    <p>It is not an official warning system. Always follow the Kerala State Disaster Management Authority and the India Meteorological Department.</p>
    <p>The rain bands are percentiles of past rainfall. They are not thresholds that have been shown to trigger landslides. Only one landslide with an exact date lies inside the rainfall record.</p>
    <p>It only covers the study area, the land around the mapped landslides. Outside it, no estimate is given.</p>
    <p>The landslide inventory is biased towards roads, and rainfall comes from a 0.25° grid, which is coarse for steep terrain.</p>
    <p>The town positions are approximate. Click the map for an exact spot.</p></div>
  <div class="card"><h2>Data sources</h2>
    <p>Geological Survey of India, field-validated landslide inventory (Bhusanket). NASA/USGS SRTM 1 arc-second elevation. India Meteorological Department, 0.25° daily gridded rainfall. Map tiles © OpenStreetMap contributors.</p></div>`;
}

/* ---------- admin ---------- */
async function loadAdmin(){
  if(!S.user||S.user.role!=="admin"){$("#admin").innerHTML='<div class="note bad">Only administrators can see this page.</div>';return;}
  const {users,audit}=await api("/api/admin/users"),pend=users.filter(u=>u.role==="authority"&&u.status==="pending");
  $("#admin").innerHTML=`<h1>Admin</h1>
   <div class="card"><h2>Authority accounts waiting for approval ${pend.length?`<span class="badge Warning">${pend.length}</span>`:""}</h2>
    <p class="small muted">An authority account cannot publish rainfall or send alerts until you approve it. Until then it works like a resident account.</p>
    ${pend.length?`<table><tr><th>User</th><th>Office or department</th><th>Asked</th><th></th></tr>${pend.map(u=>`<tr><td>${esc(u.username)}</td><td>${esc(u.note||"not given")}</td><td>${when(u.created)}</td>
      <td style="white-space:nowrap"><button class="btn small" data-dec="approve" data-u2="${esc(u.username)}">Approve</button> <button class="btn small ghost" data-dec="reject" data-u2="${esc(u.username)}">Reject</button></td></tr>`).join("")}</table>`:'<p class="muted">No requests are waiting.</p>'}</div>
   <div class="card"><h2>Accounts</h2><table><tr><th>User</th><th>Role</th><th>Status</th><th>Office</th><th>Created</th></tr>
   ${users.map(u=>`<tr><td>${esc(u.username)}</td><td><select style="width:auto" data-u="${esc(u.username)}" ${u.username===S.user.username?"disabled":""}>${["resident","authority","admin"].map(r=>`<option ${r===u.role?"selected":""}>${r}</option>`).join("")}</select></td>
     <td><span class="status-pill ${u.status}">${u.status==="active"?"approved":u.status==="pending"?"waiting":"rejected"}</span>${u.status==="rejected"?` <button class="link" data-dec="approve" data-u2="${esc(u.username)}">Approve</button>`:""}</td><td class="small">${esc(u.note||"")}</td><td>${when(u.created)}</td></tr>`).join("")}</table>
    <p class="small muted">Changing a role here also approves it.</p></div>
   <div class="card"><h2>Activity log</h2><table><tr><th>When</th><th>Who</th><th>What</th></tr>${audit.map(a=>`<tr><td>${when(a.at)}</td><td>${esc(a.who)}</td><td>${esc(a.action)} ${esc((a.detail||"").replace(/^\[demo\] /,""))}</td></tr>`).join("")}</table></div>`;
  document.querySelectorAll("[data-u]").forEach(s=>s.onchange=async()=>{try{await api("/api/admin/role",{method:"POST",body:{username:s.dataset.u,role:s.value}});toast("Role updated");loadAdmin();}catch(e){toast(e.message);loadAdmin();}});
  document.querySelectorAll("[data-dec]").forEach(b=>b.onclick=async()=>{try{await api("/api/admin/approve",{method:"POST",body:{username:b.dataset.u2,decision:b.dataset.dec}});toast(b.dataset.dec==="approve"?"Approved. They can now publish rainfall and send alerts.":"Rejected.");loadAdmin();}catch(e){toast(e.message);}});
}
function aiAdd(role,text){const d=document.createElement("div");d.className="msg "+(role==="user"?"user":"bot");d.textContent=text;$("#aimsgs").appendChild(d);$("#aimsgs").scrollTop=1e9;return d;}
function aiSuggest(list){$("#aisugg").innerHTML=(list||[]).map(t=>`<button>${esc(t)}</button>`).join("");$("#aisugg").querySelectorAll("button").forEach(b=>b.onclick=()=>aiAsk(b.textContent));}
function openAI(q,send){
  $("#aipanel").classList.add("on");$("#aibtn").setAttribute("aria-expanded","true");
  if(!$("#aimsgs").children.length){aiAdd("bot","Hello. I can tell you the landslide risk at a place, today's rain status, the alerts for your places and what to do. I only use this app's data, and I am not an official warning. In an emergency call 112.");aiSuggest(["Is it safe in Meppadi right now?","What does Watch or Warning mean?","Any alerts for my area?"]);}
  if(q&&send)aiAsk(q);else $("#aiq").focus();
}
async function aiAsk(text){
  text=(text||$("#aiq").value).trim();if(!text||AI.busy)return;$("#aiq").value="";aiSuggest([]);aiAdd("user",text);AI.busy=true;
  const wait=aiAdd("bot","Thinking…");
  try{
    const body={message:text,history:AI.hist,area:S.area};
    if(S.last&&S.last.inside)body.focus={lat:S.last.lat,lon:S.last.lon};
    const r=await api("/api/assistant",{method:"POST",body});
    wait.textContent=r.reply;AI.hist.push({role:"user",text},{role:"assistant",text:r.reply});AI.hist=AI.hist.slice(-8);aiSuggest(r.suggestions);
  }catch(e){wait.textContent=e.message;}
  AI.busy=false;$("#aimsgs").scrollTop=1e9;
}
$("#aibtn").onclick=()=>$("#aipanel").classList.contains("on")?$("#aiclose").click():openAI();
$("#aiclose").onclick=()=>{$("#aipanel").classList.remove("on");$("#aibtn").setAttribute("aria-expanded","false");};
$("#aisend").onclick=()=>aiAsk();
$("#aiq").addEventListener("keydown",e=>{if(e.key==="Enter")aiAsk();});

/* ---------- full-page login ---------- */
let gMode="login";
const gLock=on=>document.querySelectorAll("body>header,body>main,body>#aibtn,body>#aipanel,body>#banner").forEach(e=>e.inert=on);
let gRole="resident";
const GDESC={resident:"Free for everyone. Check places, follow your area and get alerts. No approval needed.",
  authority:"For officials of disaster management, taluk offices and similar. You can ask for an account here, but you cannot publish rainfall or send alerts until an administrator approves it.",
  admin:"Administrators only. Approve authority accounts, manage roles and read the activity log. Admin accounts cannot be created on this page."};
const GHINT={resident:"Demo login: resident / user123",authority:"Demo logins: authority / auth123 (approved), kalpetta_office / office123 (still waiting for approval)",admin:"Demo login: admin / admin123"};
function gClear(){["gun","gpw","gpw2","goff"].forEach(i=>{$("#e-"+i).textContent="";$("#"+i).removeAttribute("aria-invalid");});$("#gerr").textContent="";}
function gateText(){const l=gMode==="login",R=gRole,N={resident:"Resident",authority:"Authority",admin:"Administrator"}[R];
  document.querySelectorAll("#gtabs button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.r===R)));
  $("#gtitle").textContent=l?N+" log in":R==="authority"?"Request an authority account":"Create a free resident account";
  $("#gok").textContent=l?"Log in":R==="authority"?"Send request":"Create account";
  $("#gdesc").textContent=GDESC[R];$("#gswitch").hidden=R==="admin";
  $("#gswitch").textContent=l?(R==="authority"?"Request authority access":"Create a free resident account"):"I have an account";
  $("#g2wrap").hidden=l;$("#goffwrap").hidden=l||R!=="authority";$("#gguest").hidden=R!=="resident";
  $("#gpw").autocomplete=l?"current-password":"new-password";
  const h=$("#ghint");h.hidden=!(S.meta&&S.meta.demo)||!l;h.textContent=GHINT[R];gClear();}
function showGate(msg){gMode="login";gateText();$("#gpw").value=$("#gpw2").value="";$("#gerr").textContent=msg||"";$("#gate").classList.add("on");gLock(true);setTimeout(()=>$("#gun").focus(),50);}
function hideGate(){$("#gate").classList.remove("on");gLock(false);}
function gCheck(u,p){
  const bad={},reg=gMode==="register";
  if(reg&&gRole==="authority"&&$("#goff").value.trim().length<3)bad.goff="Enter your office or department.";
  if(!u)bad.gun="Enter your username.";else if(reg&&!/^[A-Za-z0-9_.]{3,30}$/.test(u))bad.gun="Use 3 to 30 letters, digits, dots or underscores.";
  if(!p)bad.gpw="Enter your password.";else if(reg&&(p.length<8||!/[A-Za-z]/.test(p)||!/\d/.test(p)))bad.gpw="Use at least 8 characters with a letter and a number.";
  if(reg&&p!==$("#gpw2").value)bad.gpw2="The passwords do not match.";
  gClear();Object.entries(bad).forEach(([i,t])=>{$("#e-"+i).textContent=t;$("#"+i).setAttribute("aria-invalid","true");});
  const first=Object.keys(bad)[0];if(first)$("#"+first).focus();return !first;
}
$("#gswitch").onclick=()=>{gMode=gMode==="login"?"register":"login";gateText();};
document.querySelectorAll("#gtabs button").forEach(b=>b.onclick=()=>{gRole=b.dataset.r;if(gRole==="admin")gMode="login";$("#gun").value=$("#gpw").value=$("#gpw2").value="";gateText();});
$("#gguest").onclick=()=>{sessionStorage.setItem("guest","1");hideGate();};
$("#gshow").onclick=()=>{const s=$("#gpw").type==="password";$("#gpw").type=$("#gpw2").type=s?"text":"password";$("#gshow").textContent=s?"Hide":"Show";};
$("#gform").onsubmit=async ev=>{
  ev.preventDefault();
  const body={username:$("#gun").value.trim(),password:$("#gpw").value,as:gRole},b=$("#gok");
  if(b.disabled||!gCheck(body.username,body.password))return;
  b.disabled=true;b.textContent="Please wait…";
  try{
    let pending=false;
    if(gMode==="register"){await api("/api/register",{method:"POST",body:{...body,role:gRole,office:$("#goff").value.trim()}});pending=gRole==="authority";gMode="login";gateText();}
    const r=await api("/api/login",{method:"POST",body});
    S.token=r.token;sessionStorage.setItem("tok",r.token);S.user={username:r.username,role:r.role,account_role:r.account_role,status:r.status};
    $("#gpw").value=$("#gpw2").value="";hideGate();renderWho();route();refreshBell();
    toast(r.status==="pending"?"Logged in. Your authority account is waiting for administrator approval, so you can look but not make changes.":"Logged in as "+r.username);
  }catch(e){$("#gerr").textContent=e.message;}
  b.disabled=false;b.textContent=gMode==="login"?"Log in":gRole==="authority"?"Send request":"Create account";
};

/* ---------- start ---------- */
(async function(){
  try{S.meta=await api("/api/meta");}catch(e){document.body.insertAdjacentHTML("afterbegin",'<div class="note bad" style="margin:80px 20px">The server did not answer. Start it with <code>python app.py</code>.</div>');return;}
  if(S.token){try{S.user=(await api("/api/me")).user;}catch(e){}if(!S.user){S.token="";sessionStorage.removeItem("tok");}}
  renderWho();if(!S.user&&!sessionStorage.getItem("guest"))showGate();initPanel();initMap();await refreshPub();route();refreshBell();
  setInterval(refreshPub,120000);setInterval(refreshBell,60000);
  setInterval(async()=>{if(!S.token)return;try{const u=(await api("/api/me")).user;if(u&&S.user&&(u.role!==S.user.role||u.status!==S.user.status)){S.user=u;renderWho();route();toast(u.status==="active"&&u.account_role==="authority"?"An administrator approved your account.":"Your account was changed by an administrator.");}}catch(e){}},45000);
})();
