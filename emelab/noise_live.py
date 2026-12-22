# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Ivan De Cesaris, IZ0JNY
"""Fast chart of the ☀️ Sun/Moon Noise tab, drawn in the browser (canvas) from the Server-Sent Events of
sdrconnect.LiveServer (127.0.0.1): band power at 10 points per second with the 1-s readings, spectrum and waterfall,
frequencies shown as RF (IF + transverter LO of the setup in use). Streamlit draws it once; it then updates by itself."""
from __future__ import annotations

import json

from emelab import i18n

CSS = """<style>
 body{margin:0;font-family:"Source Sans Pro",sans-serif;color:#31333f;background:#fff}
 .hd{display:flex;align-items:baseline;gap:14px;margin:2px 0}
 .hd b{font-size:15px}.big{font-size:30px;font-weight:700;font-variant-numeric:tabular-nums}
 .st{font-size:13px;opacity:.75}.ov{color:#e03131;font-weight:700}
 canvas{box-sizing:border-box;width:100%;display:block;border:1px solid #e6e6ea;border-radius:6px;margin-bottom:6px}
 .btn{font-size:12px;border:1px solid #ccc;background:#fafafa;border-radius:5px;padding:1px 7px;cursor:pointer}
 .zb{font-size:13px;border:1px solid #adb5bd;color:#343a40;background:#fff;border-radius:5px;height:24px;min-width:30px;cursor:pointer;padding:0 6px}
 .bwb{font-size:15px;font-weight:700;border:1px solid #b38f00;color:#8a6d00;background:#fff;border-radius:5px;width:26px;height:24px;cursor:pointer;padding:0;line-height:20px}
 .lgi{position:relative;cursor:help}.lgi .tipbox{display:none;position:absolute;right:0;top:18px;width:360px;white-space:normal;z-index:6;
   background:#fff;border:1px solid #aaa;border-radius:6px;padding:7px 9px;font-size:12px;line-height:1.4;color:#222;box-shadow:0 2px 8px rgba(0,0,0,.15)}
 .lgi:hover .tipbox{display:block}
 .btn.on{background:#ff4b4b;color:#fff;border-color:#ff4b4b}
</style>"""

JS = """<script>
const CFG = __CFG__;
const T = CFG.txt;
const host = document.getElementById('nz');
host.innerHTML = `<div class="hd"><b>${T.power}</b><span class="big" id="pv">—</span><span class="st" id="st">${T.wait}</span>
 <span style="flex:1"></span>${[30,120,600].map(s=>`<button class="btn" data-s="${s}">${s<120?s+' s':(s/60)+' min'}</button>`).join('')}</div>
 <canvas id="cp" height="170"></canvas><div class="hd" style="gap:10px"><b style="white-space:nowrap">${T.spec}</b><span class="big" id="rfc" style="white-space:nowrap"></span><span style="white-space:nowrap;align-self:center"><span class="st">${T.width}</span> <button class="bwb" data-d="down" title="${T.narrow}">−</button> <b id="bwv" style="font-size:20px;font-variant-numeric:tabular-nums;display:inline-block;min-width:76px;text-align:center"></b> <button class="bwb" data-d="up" title="${T.widen}">+</button></span><span style="white-space:nowrap;align-self:center;margin-left:4px">${[['l','◀',T.back],['o','🔍 −',''],['i','🔍 +',''],['r','↺',T.whole],['f','▶',T.fwd]].map(([k,t,h])=>`<button class="zb" data-z="${k}" title="${h}">${t}</button>`).join(' ')}</span><div class="lg" style="display:flex;gap:12px;font-size:12px;color:#444;margin-left:auto;align-self:center;white-space:nowrap"><span><i style="display:inline-block;width:14px;height:10px;background:rgba(255,224,80,.6);border-left:2px solid #e0b000;margin-right:5px"></i>${T.tband}</span><span><i style="display:inline-block;width:14px;height:10px;background:rgba(120,120,120,.35);margin-right:5px"></i>${T.tdc} <span class="lgi">ⓘ<span class="tipbox">${T.dcnote}</span></span></span><span><i style="display:inline-block;width:14px;height:10px;background:rgba(190,75,219,.45);border-left:2px solid #862e9c;margin-right:5px"></i>${T.tnotch}</span></div></div>
 <canvas id="cs" height="130"></canvas><canvas id="cw" height="130"></canvas><div class="st" id="rf" style="margin:4px 0 0 58px;font-size:12px;color:#555"></div><div id="cur" style="position:fixed;display:none;pointer-events:none;z-index:5;white-space:nowrap;font-size:12px;background:rgba(255,255,255,.92);border:1px solid #aaa;border-radius:4px;padding:1px 6px;color:#222"></div>`;
let span = 120; const btns = host.querySelectorAll('.btn');
function setSpan(s){span=s;btns.forEach(b=>b.classList.toggle('on',+b.dataset.s===s));}
btns.forEach(b=>b.onclick=()=>setSpan(+b.dataset.s)); setSpan(120);
const hist = [], MAXH = 6000; let last = null, lastT = 0, wfRows = [];
const es = new EventSource(`http://127.0.0.1:${CFG.port}/stream`);
es.onmessage = e => { const d = JSON.parse(e.data); last = d; lastT = Date.now(); setAllowed(d);
  hist.push([d.t, d.p, d.r]); if (hist.length > MAXH) hist.shift(); wfRows.push({s:d.spec,va:d.va??0,vb:d.vb??1,sf:d.sf}); };
es.onerror = () => { document.getElementById('st').textContent = T.nolink; };
function fit(c){ const r = c.getBoundingClientRect(), dpr = window.devicePixelRatio||1;
  const w = Math.round(r.width*dpr), h = Math.round(c.height_css*dpr);
  if (c.width!==w || c.height!==h){ c.width=w; c.height=h; } return [w,h,dpr]; }
['cp','cs','cw'].forEach(id=>{const c=document.getElementById(id); c.height_css=+c.getAttribute('height'); c.style.height=c.height_css+'px';});
function axes(g,w,h,dpr,x0,x1,y0,y1,fx,fy,L){ g.fillStyle='#fff';g.fillRect(0,0,w,h);
  g.strokeStyle='#eee';g.fillStyle='#777';g.font=(11*dpr)+'px sans-serif';g.lineWidth=1;
  for(let i=0;i<=4;i++){const y=L.t+(h-L.t-L.b)*i/4; g.beginPath();g.moveTo(L.l,y);g.lineTo(w-L.r,y);g.stroke();
    g.fillText(fy(y1-(y1-y0)*i/4),2,y+4*dpr);}
  for(let i=0;i<=5;i++){const x=L.l+(w-L.l-L.r)*i/5; const s=fx(x0+(x1-x0)*i/5); g.fillText(s,Math.min(x-20*dpr,w-g.measureText(s).width-4*dpr),h-4*dpr);} }
function rng(v){ let a=Infinity,b=-Infinity; for(const x of v){ if(x==null) continue; if(x<a)a=x; if(x>b)b=x; }
  if(!isFinite(a)) return [-1,0]; const p=Math.max((b-a)*0.12,0.01); return [a-p,b+p]; }
function drawPower(){ const c=document.getElementById('cp'), g=c.getContext('2d'); const [w,h,dpr]=fit(c);
  const L={l:58*dpr,r:8*dpr,t:6*dpr,b:18*dpr}; const tn = last? last.t : Date.now()/1000, t0=tn-span;
  const v = hist.filter(x=>x[0]>=t0); const [y0,y1]=rng(v.map(x=>x[1]).concat(v.map(x=>x[2])));
  axes(g,w,h,dpr,t0,tn,y0,y1,t=>new Date(t*1000).toISOString().substr(11,8),y=>y.toFixed(3),L);
  const X=t=>L.l+(w-L.l-L.r)*(t-t0)/span, Y=y=>L.t+(h-L.t-L.b)*(y1-y)/(y1-y0);
  for (const [k,col,lw] of [[1,'rgba(76,120,168,.55)',1],[2,'#f58518',2]]){ g.strokeStyle=col;g.lineWidth=lw*dpr;g.beginPath();
    let on=false; for(const x of v){ if(x[k]==null) continue; const px=X(x[0]),py=Y(x[k]); on?g.lineTo(px,py):g.moveTo(px,py); on=true; } g.stroke(); }
  if (last){ document.getElementById('pv').textContent = (last.r??last.p??NaN).toFixed(3)+' dBFS';
    const age=(Date.now()-lastT)/1000; const s=document.getElementById('st');
    s.innerHTML = last.ov? `<span class="ov">${T.ov}</span>` : (age>2? T.stale : `${T.live} · ${(last.demo?'DEMO':'')}`); } }
function rfOf(d,i,n){ return (d.fc - d.fs/2 + d.fs*(i+0.5)/n + CFG.lo)/1e6; }
let VMIN=0.05, VMAX=0.95;                         // allowed part: received span ∩ transverter IF (from the frames)
let v0=VMIN, v1=VMAX, sel=null, pan=null, mv=null, wfImg=null;           // zoom (fraction of the spectrum shown) and drag selection
function setAllowed(d){ if(!d.allow||!d.fs) return; const a=0.5+d.allow[0]/d.fs, b=0.5+d.allow[1]/d.fs;
  if(Math.abs(a-VMIN)<1e-6&&Math.abs(b-VMAX)<1e-6) return;
  VMIN=a; VMAX=b; const span=Math.min(v1-v0,VMAX-VMIN); v0=Math.max(VMIN,Math.min(VMAX-span,v0)); v1=v0+span; }
const cs=document.getElementById('cs'), cw=document.getElementById('cw');
host.querySelectorAll('.bwb').forEach(b=>b.onclick=()=>fetch(`http://127.0.0.1:${CFG.port}/set?bwstep=${b.dataset.d}`));   // round 1-2-5 widths (Ivan, 1/12)
// zoom and move with buttons, never with the mouse wheel (Ivan, 18/12)
function zoomBy(k){ const f=(v0+v1)/2; let a=f-(f-v0)*k, b=f+(v1-f)*k; if(b-a>=VMAX-VMIN){a=VMIN;b=VMAX;}
  if(a<VMIN){b+=VMIN-a;a=VMIN;} if(b>VMAX){a-=b-VMAX;b=VMAX;} v0=Math.max(VMIN,a); v1=Math.min(VMAX,b); }
function panBy(d){ const sp=v1-v0; let a=v0+d*sp/2; a=Math.max(VMIN,Math.min(VMAX-sp,a)); v0=a; v1=a+sp; }
host.querySelectorAll('.zb').forEach(b=>b.onclick=()=>{ const z=b.dataset.z;
  if(z==='i') zoomBy(0.5); else if(z==='o') zoomBy(2); else if(z==='l') panBy(-1); else if(z==='f') panBy(1); else {v0=VMIN;v1=VMAX;} });
function binAt(ev,c){ const r=c.getBoundingClientRect(), L=58, R=8; const fr=Math.min(1,Math.max(0,(ev.clientX-r.left-L)/(r.width-L-R)));
  return v0+(v1-v0)*fr; }                         // fraction 0..1 of the whole spectrum
function zoom(ev){ ev.preventDefault(); const f=binAt(ev,ev.currentTarget), k=ev.deltaY<0?0.8:1.25;
  let a=f-(f-v0)*k, b=f+(v1-f)*k; if(b-a>=VMAX-VMIN){a=VMIN;b=VMAX;} if(a<VMIN){b+=VMIN-a;a=VMIN;} if(b>VMAX){a-=b-VMAX;b=VMAX;} v0=Math.max(VMIN,a); v1=Math.min(VMAX,b); }
function edgeAt(ev){ if(!last) return null; const r=cw.getBoundingClientRect(), L=58, R=8, px=ev.clientX-r.left;   // band edge under the mouse (±6 px)
  const xOf=f=>L+(r.width-L-R)*(f-v0)/(v1-v0), F=hz=>0.5+hz/last.fs; let best=null, bd=7;
  const tryE=(f,fixed,notch)=>{ const dd=Math.abs(px-xOf(f)); if(dd<bd){ bd=dd; best={fixed,notch}; } };
  (last.notch||[]).forEach(([c0,w0])=>{ tryE(F(c0-w0/2),F(c0+w0/2),c0); tryE(F(c0+w0/2),F(c0-w0/2),c0); });   // yellow notch edges (Ivan, 1/12)
  const fa=F(last.off-last.bw/2), fb=F(last.off+last.bw/2); tryE(fa,fb); tryE(fb,fa); return best; }
function insideAt(ev){ if(!last) return null; const f=binAt(ev,cw), hz=(f-0.5)*last.fs;     // inside a notch or the band (to move it)
  const n=(last.notch||[]).find(([c0,w0])=>Math.abs(hz-c0)<=w0/2); if(n) return {notch:n[0],w:n[1]};
  if(Math.abs(hz-last.off)<=last.bw/2) return {band:true}; return null; }
function grabAt(ev){ const ins=insideAt(ev);      // a notch narrower than 14 px is moved from anywhere inside; wider ones have edges
  if(ins&&ins.notch!==undefined){ const r=cw.getBoundingClientRect(); if(ins.w/last.fs/(v1-v0)*(r.width-66)<14) return {move:ins}; }
  const ed=edgeAt(ev); if(ed) return {edge:ed}; return ins? {move:ins} : null; }
[cs,cw].forEach(c=>{
  c.addEventListener('dblclick',()=>{v0=VMIN;v1=VMAX;});
  c.addEventListener('mousedown',ev=>{ if(ev.button!==0) return;
    if(c===cw){ const gr=grabAt(ev), ed=gr&&gr.edge, ins=gr&&gr.move;      // band and notches live on the waterfall (Ivan, 1/12)
      if(ed){ sel={a:ed.fixed,b:binAt(ev,c),edge:true,notch:ed.notch}; ev.preventDefault(); return; }
      if(ins){ mv={...ins,f0:binAt(ev,c),f:binAt(ev,c),x:ev.clientX}; cw.style.cursor='move'; ev.preventDefault(); return; }   // drag a notch or the band to move it
      pan={x:ev.clientX,v0,v1,w:c.getBoundingClientRect().width-66}; c.style.cursor='grabbing'; ev.preventDefault(); return; }
    sel={a:binAt(ev,c),b:binAt(ev,c)}; });
  c.addEventListener('mousemove',ev=>{ if(sel&&(c===cs||sel.edge)) sel.b=binAt(ev,c);
    if(mv) mv.f=binAt(ev,cw);
    if(c===cw&&!pan){ const gr=(mv||sel)?null:grabAt(ev); cw.style.cursor=mv?'move':(sel&&sel.edge)||(gr&&gr.edge)?'ew-resize':(gr&&gr.move)?'move':'grab'; }
    if(last){ const f=binAt(ev,c), t=document.getElementById('cur');   // tooltip by the cursor: the layout never moves (Ivan, 1/12)
      t.textContent=((last.fc-last.fs/2+last.fs*f+CFG.lo)/1e6).toFixed(4)+' MHz'; t.style.display='block';
      const x=ev.clientX+14, w=t.offsetWidth; t.style.left=(x+w>window.innerWidth-4?ev.clientX-14-w:x)+'px';
      t.style.top=Math.max(0,ev.clientY-26)+'px'; } });
  c.addEventListener('mouseleave',()=>{ document.getElementById('cur').style.display='none'; });
  c.addEventListener('contextmenu',ev=>{ ev.preventDefault(); if(!last) return; const f=binAt(ev,c), d=last, hz=(f-0.5)*d.fs;
    const hit=(d.notch||[]).find(([c0,w0])=>Math.abs(hz-c0)<=Math.max(w0/2,(v1-v0)*d.fs/150));
    if(hit){ fetch(`http://127.0.0.1:${CFG.port}/set?unnotch=${Math.round(hit[0])}`); return; }
    fetch(`http://127.0.0.1:${CFG.port}/set?notch=${Math.round((f-0.5)*d.fs)}:${Math.round(Math.max(3*((d.vb??1)-(d.va??0))*d.fs/d.spec.length,(v1-v0)*d.fs/200))}`); }); });
window.addEventListener('mousemove',ev=>{ if(!pan) return; const span=pan.v1-pan.v0; let a=pan.v0-(ev.clientX-pan.x)/Math.max(50,pan.w)*span;
  a=Math.max(VMIN,Math.min(VMAX-span,a)); v0=a; v1=a+span; });
cw.style.cursor='grab';
let pend=null;                                   // what was just sent: drawn until the frames confirm it (no jump back)
function setBand(off,bw){ off=Math.round(off); bw=Math.round(bw); pend={band:true,off,bw,t:Date.now()};
  fetch(`http://127.0.0.1:${CFG.port}/set?off=${off}&bw=${bw}`); }
function setNotch(old,c,w){ old=Math.round(old); c=Math.round(c); w=Math.round(w); pend={notch:true,old,c,w,t:Date.now()};
  fetch(`http://127.0.0.1:${CFG.port}/set?renotch=${old}:${c}:${w}`); }
function eff(d){ if(!pend) return d; if(Date.now()-pend.t>2000){ pend=null; return d; }
  if(pend.band){ if(Math.abs(d.off-pend.off)<600&&Math.abs(d.bw-pend.bw)<600){ pend=null; return d; } return {...d,off:pend.off,bw:pend.bw}; }
  const ns=d.notch||[]; if(ns.some(([c0,w0])=>Math.abs(c0-pend.c)<2&&Math.abs(w0-Math.max(100,pend.w))<2)){ pend=null; return d; }
  return {...d,notch:ns.map(n=>Math.abs(n[0]-pend.old)<=1?[pend.c,pend.w]:n)}; }
function centreAt(f){ if(!last) return; f=Math.max(VMIN,Math.min(VMAX,f));
  setBand((f-0.5)*last.fs,last.bw); }
window.addEventListener('mouseup',ev=>{ if(mv){ const m=mv; mv=null; cw.style.cursor='grab'; if(!last) return; const d=last, dhz=(m.f-m.f0)*d.fs;
    if(Math.abs(ev.clientX-m.x)<4){ if(m.band) centreAt(binAt(ev,cw)); return; }      // a click, not a drag
    if(m.band){ setBand(d.off+dhz,d.bw); return; }
    setNotch(m.notch,m.notch+dhz,m.w); return; }
  if(pan){ const moved=Math.abs(ev.clientX-pan.x); pan=null; cw.style.cursor='grab';
    if(moved<4) centreAt(binAt(ev,cw)); return; } if(!sel||!last){sel=null;return;} const d=last, a=Math.max(VMIN,Math.min(sel.a,sel.b)), b=Math.min(VMAX,Math.max(sel.a,sel.b)), sel_edge=!!sel.edge, sel_notch=sel.notch; sel=null;
  if(sel_edge&&sel_notch!==undefined){ setNotch(sel_notch,((a+b)/2-0.5)*d.fs,Math.max(100,(b-a)*d.fs)); return; }
  if(sel_edge){ setBand(((a+b)/2-0.5)*d.fs,Math.max(1000,Math.round((b-a)*d.fs/1000)*1000)); return; }
  if((b-a)*d.fs<2000){ centreAt((a+b)/2); return; }
  setBand(((a+b)/2-0.5)*d.fs,Math.max(1000,Math.round((b-a)*d.fs/1000)*1000)); });
function rfF(d,f){ return (d.fc - d.fs/2 + d.fs*f + CFG.lo)/1e6; }      // RF (MHz) of a fraction of the spectrum
let viewSent='';
function sendView(){ const k=v0.toFixed(4)+':'+v1.toFixed(4); if(k===viewSent) return; viewSent=k;
  fetch(`http://127.0.0.1:${CFG.port}/set?view=${k}`).catch(()=>{}); }
setInterval(sendView,150);
function drawSpec(){ if(!last) return; const d=last, n=d.spec.length, va=d.va??0, vb=d.vb??1; const c=cs, g=c.getContext('2d');
  const [w,h,dpr]=fit(c); const L={l:58*dpr,r:8*dpr,t:6*dpr,b:18*dpr};
  const fr=i=>va+(vb-va)*(i+0.5)/n, vis=[];
  for(let i=0;i<n;i++){ const f=fr(i); if(f>=v0&&f<=v1) vis.push(d.spec[i]); }
  if(vis.length<2) return; const s=vis.slice().sort((a,b)=>a-b);
  const y0=s[Math.floor(s.length*0.02)]-1, y1=s[s.length-1]+1;
  axes(g,w,h,dpr,rfF(d,v0),rfF(d,v1),y0,y1,f=>f.toFixed(4),y=>y.toFixed(1),L);
  const X=f=>L.l+(w-L.l-L.r)*(f-v0)/(v1-v0), Y=y=>L.t+(h-L.t-L.b)*(y1-y)/(y1-y0), F=hz=>0.5+hz/d.fs;
  const band=(lo,hi,col)=>{ const xa=Math.max(L.l,X(lo)), xb=Math.min(w-L.r,X(hi)); if(xb>xa){ g.fillStyle=col; g.fillRect(xa,L.t,xb-xa,h-L.t-L.b);} };
  const vline=(f,col)=>{ const x=X(f); if(x<L.l||x>w-L.r) return; g.strokeStyle=col; g.lineWidth=1.5*dpr; g.beginPath(); g.moveTo(x,L.t); g.lineTo(x,h-L.b); g.stroke(); };
  // the measurement band, its centre and the grips are drawn on the waterfall (Ivan, 1/12)
  band(F(-d.dc),F(d.dc),'rgba(120,120,120,.25)');
  if(sel&&!sel.edge){ band(Math.min(sel.a,sel.b),Math.max(sel.a,sel.b),'rgba(76,120,168,.25)'); }
  g.strokeStyle='#4c78a8';g.lineWidth=1*dpr;g.beginPath(); let first=true;
  for(let i=0;i<n;i++){ const f=fr(i); if(f<v0||f>v1) continue; first?g.moveTo(X(f),Y(d.spec[i])):g.lineTo(X(f),Y(d.spec[i])); first=false; } g.stroke();
  document.getElementById('rfc').innerHTML = `<span style="font-size:13px;font-weight:400;opacity:.75">${T.centre}</span> ${rfF(d,F(d.off)).toFixed(4)} MHz`;
  const dcn=document.getElementById('dcn'); if(dcn) dcn.textContent='±'+(d.dc/1e3).toFixed(1);
  document.getElementById('bwv').textContent = (d.bw/1e3).toFixed(0)+' kHz';
  document.getElementById('rf').textContent = `${T.band} ${rfF(d,F(d.off-d.bw/2)).toFixed(4)} – ${rfF(d,F(d.off+d.bw/2)).toFixed(4)} MHz RF · ${CFG.trv} · ${T.help}`;
  const med=s[Math.floor(s.length/2)]; drawWf(med-6,med+14); wfBand(eff(d)); }
function wfBand(d){ const c=cw, g=c.getContext('2d'), w=c.width, h=c.height, dpr=window.devicePixelRatio||1;   // band on the waterfall
  const Lp=Math.round(58*dpr), Rp=Math.round(8*dpr), X=f=>Lp+(w-Lp-Rp)*(f-v0)/(v1-v0), F=hz=>0.5+hz/d.fs;
  let a=F(d.off-d.bw/2), b=F(d.off+d.bw/2); if(sel&&sel.edge&&sel.notch===undefined){ a=Math.min(sel.a,sel.b); b=Math.max(sel.a,sel.b); }
  if(mv&&mv.band){ a+=mv.f-mv.f0; b+=mv.f-mv.f0; }
  const xa=X(a), xb=X(b), xc=X((a+b)/2), in_=x=>x>=Lp&&x<=w-Rp;
  g.save(); g.beginPath(); g.rect(Lp,0,w-Lp-Rp,h); g.clip();
  const bx=Math.max(Lp,xa), bwid=Math.min(w-Rp,xb)-bx;          // whole window shaded orange, signals still visible (Ivan, 1/12)
  g.globalCompositeOperation='color'; g.fillStyle='#ffd400'; g.fillRect(bx,0,bwid,h);
  g.globalCompositeOperation='screen'; g.fillStyle='rgba(255,248,170,.85)'; g.fillRect(bx,0,bwid,h);   // measurement band: light yellow (Ivan, 1/12)
  g.globalCompositeOperation='source-over';
  g.strokeStyle='#e0b000'; g.lineWidth=1.5*dpr; [xa,xb].forEach(x=>{ if(in_(x)){ g.beginPath(); g.moveTo(x,0); g.lineTo(x,h); g.stroke(); } });
  g.strokeStyle='#a68400'; g.lineWidth=1.5*dpr; if(in_(xc)){ g.beginPath(); g.moveTo(xc,0); g.lineTo(xc,h); g.stroke(); }
  g.fillStyle='#ffd400'; g.strokeStyle='#7a5c00'; g.lineWidth=1*dpr;
  [xa,xb].forEach(x=>{ if(in_(x)){ g.fillRect(x-3*dpr,h/2-13*dpr,6*dpr,26*dpr); g.strokeRect(x-3*dpr,h/2-13*dpr,6*dpr,26*dpr); } });   // grips
  (d.notch||[]).forEach(([c0,w0])=>{ let na=F(c0-w0/2), nb=F(c0+w0/2);      // notches: yellow, grips at 1/4 height
    if(sel&&sel.edge&&sel.notch!==undefined&&Math.abs(sel.notch-c0)<1){ na=Math.min(sel.a,sel.b); nb=Math.max(sel.a,sel.b); }
    if(mv&&mv.notch!==undefined&&Math.abs(mv.notch-c0)<1){ na+=mv.f-mv.f0; nb+=mv.f-mv.f0; }
    const x0=Math.max(Lp,X(na)), x1=Math.min(w-Rp,X(nb)); if(x1<=x0) return;
    g.globalCompositeOperation='color'; g.fillStyle='#9c36b5'; g.fillRect(x0,0,x1-x0,h);
    g.globalCompositeOperation='screen'; g.fillStyle='rgba(215,170,240,.62)'; g.fillRect(x0,0,x1-x0,h); g.globalCompositeOperation='source-over';
    g.strokeStyle='#862e9c'; g.lineWidth=1.5*dpr; [X(na),X(nb)].forEach(x=>{ if(in_(x)){ g.beginPath(); g.moveTo(x,0); g.lineTo(x,h); g.stroke(); } });
    g.fillStyle='#cc5de8'; g.strokeStyle='#3d1150'; g.lineWidth=1*dpr;
    [X(na),X(nb)].forEach(x=>{ if(in_(x)){ g.fillRect(x-3*dpr,h/4-9*dpr,6*dpr,18*dpr); g.strokeRect(x-3*dpr,h/4-9*dpr,6*dpr,18*dpr); } }); });
  if(sel&&!sel.edge){ const pa=X(Math.min(sel.a,sel.b)), pb=X(Math.max(sel.a,sel.b)); g.fillStyle='rgba(255,255,255,.25)'; g.fillRect(pa,0,pb-pa,h); }
  g.restore(); }
function col(v){ v=Math.max(0,Math.min(1,v)); const r=Math.round(255*Math.min(1,Math.max(0,1.6*v-0.5))), gg=Math.round(255*Math.min(1,Math.max(0,1.8*v-0.3))),
  b=Math.round(255*Math.max(0,Math.min(1,v<0.4?0.35+1.6*v:1.6-1.6*v))); return [r,gg,b]; }
let wfZoom=''; const wfHist=[];                   // rows already shown, newest first: redrawn when the view changes
function wfRow(D,o,w,Lp,Rp,row,y0,y1){ const sp=row.s, n=sp.length, va=row.va, vb=row.vb;
  for(let x=0;x<w;x++){ const k=o+x*4; D[k+3]=255; const q=(x-Lp)/(w-Lp-Rp); if(q<0||q>1){ D[k]=D[k+1]=D[k+2]=255; continue; }
    const f=v0+(v1-v0)*q, i=Math.round((f-va)/(vb-va)*n-0.5);
    let v; if(i>=0&&i<n) v=sp[i]; else if(row.sf){ v=row.sf[Math.min(row.sf.length-1,Math.max(0,Math.floor(f*row.sf.length)))]; }   // outside the zoom of that row: its coarse whole-span row
    if(v===undefined){ D[k]=D[k+1]=D[k+2]=240; continue; }
    const [r,gg,b]=col((v-y0)/(y1-y0)); D[k]=r;D[k+1]=gg;D[k+2]=b; } }
function drawWf(y0,y1){ const c=cw, g=c.getContext('2d'); const [w,h]=fit(c);
  const dp=window.devicePixelRatio||1, Lp=Math.round(58*dp), Rp=Math.round(8*dp), stride=w*4;
  const rows=wfRows.splice(0); for(const r of rows){ wfHist.unshift(r); } if(wfHist.length>h) wfHist.length=h;
  const z=v0.toFixed(4)+':'+v1.toFixed(4);
  if(!wfImg||wfImg.width!==w||wfImg.height!==h||z!==wfZoom){ wfImg=g.createImageData(w,h); wfZoom=z; const D=wfImg.data;
    for(let i=0;i<D.length;i+=4){ D[i]=D[i+1]=D[i+2]=255; D[i+3]=255; }
    wfHist.forEach((r,y)=>wfRow(D,y*stride,w,Lp,Rp,r,y0,y1)); }
  else { const D=wfImg.data; for(let j=0;j<rows.length;j++){ D.copyWithin(stride,0,D.length-stride); wfRow(D,0,w,Lp,Rp,rows[j],y0,y1); } }
  g.putImageData(wfImg,0,0);
  const dpr=window.devicePixelRatio||1; g.fillStyle='#666'; g.font=(11*dpr)+'px sans-serif'; g.textAlign='right';
  g.fillText(T.now,Lp-6*dpr,12*dpr); g.fillText('−'+Math.round(h/10)+' s',Lp-6*dpr,h-4*dpr); }
function loop(){ try{ drawPower(); drawSpec(); }catch(e){} requestAnimationFrame(loop); }
requestAnimationFrame(loop);
</script>"""


def html(port: int, lo_hz: float, trv_label: str) -> str:
    cfg = {"port": int(port), "lo": float(lo_hz or 0), "trv": trv_label,
           "txt": {"power": i18n.tr("Potenza nella banda di misura"), "spec": i18n.tr("Spettro e waterfall"),
                   "wait": i18n.tr("in attesa dei dati…"), "nolink": i18n.tr("nessun collegamento con EMELab"),
                   "stale": i18n.tr("nessun dato da più di 2 s"), "live": i18n.tr("10 aggiornamenti al secondo"),
                   "ov": i18n.tr("SOVRACCARICO"), "band": i18n.tr("banda di misura"),
                   "now": i18n.tr("adesso"), "cursor": i18n.tr("cursore"), "centre": i18n.tr("centro banda di misura"),
                   "tband": i18n.tr("banda di misura"), "tdc": i18n.tr("centro RSP1A (escluso)"),
                   "tnotch": i18n.tr("notch (clic destro per togliere)"), "tprop": i18n.tr("banda proposta"),
                   "dcnote": i18n.tr("Al centro dell'RSP1A c'è sempre un picco finto (DC spike): è un difetto di tutti gli SDR, non un segnale vero. I <b id='dcn'></b> kHz attorno al centro vengono tolti dal calcolo della potenza. Si regola in «Parametri di misura» → «Esclusione attorno a 0 Hz»."),
                   "width": i18n.tr("larghezza"), "narrow": i18n.tr("stringi la banda"), "widen": i18n.tr("allarga la banda"),
                   "back": i18n.tr("indietro"), "fwd": i18n.tr("avanti"), "whole": i18n.tr("vista intera"),
                   "help": i18n.tr("🔍 − / 🔍 + e ◀ ▶ = zoom e sposta, doppio clic = tutto, trascina sullo spettro = banda di misura, trascina un bordo giallo o viola sul waterfall = stringi o allarga la banda o il notch, trascina dentro la banda o un notch = spostalo, clic = centra la banda lì, trascina sul waterfall = sposta la vista, clic destro = notch su una spuria (di nuovo per toglierlo)")}}
    return CSS + "<div id='nz'></div>" + JS.replace("__CFG__", json.dumps(cfg))
