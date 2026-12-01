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
 canvas{width:100%;display:block;border:1px solid #e6e6ea;border-radius:6px;margin-bottom:6px}
 .btn{font-size:12px;border:1px solid #ccc;background:#fafafa;border-radius:5px;padding:1px 7px;cursor:pointer}
 .btn.on{background:#ff4b4b;color:#fff;border-color:#ff4b4b}
</style>"""

JS = """<script>
const CFG = __CFG__;
const T = CFG.txt;
const host = document.getElementById('nz');
host.innerHTML = `<div class="hd"><b>${T.power}</b><span class="big" id="pv">—</span><span class="st" id="st">${T.wait}</span>
 <span style="flex:1"></span>${[30,120,600].map(s=>`<button class="btn" data-s="${s}">${s<120?s+' s':(s/60)+' min'}</button>`).join('')}</div>
 <canvas id="cp" height="170"></canvas><div class="hd"><b>${T.spec}</b><span class="st" id="rf"></span></div>
 <canvas id="cs" height="130"></canvas><canvas id="cw" height="130"></canvas>`;
let span = 120; const btns = host.querySelectorAll('.btn');
function setSpan(s){span=s;btns.forEach(b=>b.classList.toggle('on',+b.dataset.s===s));}
btns.forEach(b=>b.onclick=()=>setSpan(+b.dataset.s)); setSpan(120);
const hist = [], MAXH = 6000; let last = null, lastT = 0, wfRows = [];
const es = new EventSource(`http://127.0.0.1:${CFG.port}/stream`);
es.onmessage = e => { const d = JSON.parse(e.data); last = d; lastT = Date.now();
  hist.push([d.t, d.p, d.r]); if (hist.length > MAXH) hist.shift(); wfRows.push(d.spec); };
es.onerror = () => { document.getElementById('st').textContent = T.nolink; };
function fit(c){ const r = c.getBoundingClientRect(), dpr = window.devicePixelRatio||1;
  const w = Math.round(r.width*dpr), h = Math.round(c.height_css*dpr);
  if (c.width!==w || c.height!==h){ c.width=w; c.height=h; } return [w,h,dpr]; }
['cp','cs','cw'].forEach(id=>{const c=document.getElementById(id); c.height_css=+c.getAttribute('height'); c.style.height=c.height_css+'px';});
function axes(g,w,h,dpr,x0,x1,y0,y1,fx,fy,L){ g.fillStyle='#fff';g.fillRect(0,0,w,h);
  g.strokeStyle='#eee';g.fillStyle='#777';g.font=(11*dpr)+'px sans-serif';g.lineWidth=1;
  for(let i=0;i<=4;i++){const y=L.t+(h-L.t-L.b)*i/4; g.beginPath();g.moveTo(L.l,y);g.lineTo(w-L.r,y);g.stroke();
    g.fillText(fy(y1-(y1-y0)*i/4),2,y+4*dpr);}
  for(let i=0;i<=5;i++){const x=L.l+(w-L.l-L.r)*i/5; g.fillText(fx(x0+(x1-x0)*i/5),x-20*dpr,h-4*dpr);} }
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
const VMIN=0.05, VMAX=0.95;                       // only the usable IF (±45 % of the sample rate)
let v0=VMIN, v1=VMAX, sel=null, pan=null, wfImg=null;           // zoom (fraction of the spectrum shown) and drag selection
const cs=document.getElementById('cs'), cw=document.getElementById('cw');
function binAt(ev,c){ const r=c.getBoundingClientRect(), L=58, R=8; const fr=Math.min(1,Math.max(0,(ev.clientX-r.left-L)/(r.width-L-R)));
  return v0+(v1-v0)*fr; }                         // fraction 0..1 of the whole spectrum
function zoom(ev){ ev.preventDefault(); const f=binAt(ev,ev.currentTarget), k=ev.deltaY<0?0.8:1.25;
  let a=f-(f-v0)*k, b=f+(v1-f)*k; if(b-a>=VMAX-VMIN){a=VMIN;b=VMAX;} if(a<VMIN){b+=VMIN-a;a=VMIN;} if(b>VMAX){a-=b-VMAX;b=VMAX;} v0=Math.max(VMIN,a); v1=Math.min(VMAX,b); }
[cs,cw].forEach(c=>{ c.addEventListener('wheel',zoom,{passive:false});
  c.addEventListener('dblclick',()=>{v0=VMIN;v1=VMAX;});
  c.addEventListener('mousedown',ev=>{ if(ev.button!==0) return;
    if(c===cw){ pan={x:ev.clientX,v0,v1,w:c.getBoundingClientRect().width-66}; c.style.cursor='grabbing'; ev.preventDefault(); return; }
    sel={a:binAt(ev,c),b:binAt(ev,c)}; });
  c.addEventListener('mousemove',ev=>{ if(sel&&c===cs) sel.b=binAt(ev,c); });
  c.addEventListener('contextmenu',ev=>{ ev.preventDefault(); if(!last) return; const f=binAt(ev,c), d=last;
    fetch(`http://127.0.0.1:${CFG.port}/set?notch=${Math.round((f-0.5)*d.fs)}:${Math.round(Math.max(3*d.fs/d.spec.length,(v1-v0)*d.fs/200))}`); }); });
window.addEventListener('mousemove',ev=>{ if(!pan) return; const span=pan.v1-pan.v0; let a=pan.v0-(ev.clientX-pan.x)/Math.max(50,pan.w)*span;
  a=Math.max(VMIN,Math.min(VMAX-span,a)); v0=a; v1=a+span; });
cw.style.cursor='grab';
function centreAt(f){ if(!last) return; f=Math.max(VMIN,Math.min(VMAX,f));
  fetch(`http://127.0.0.1:${CFG.port}/set?off=${Math.round((f-0.5)*last.fs)}&bw=${Math.round(last.bw)}`); }
window.addEventListener('mouseup',ev=>{ if(pan){ const moved=Math.abs(ev.clientX-pan.x); pan=null; cw.style.cursor='grab';
    if(moved<4) centreAt(binAt(ev,cw)); return; } if(!sel||!last){sel=null;return;} const d=last, a=Math.max(VMIN,Math.min(sel.a,sel.b)), b=Math.min(VMAX,Math.max(sel.a,sel.b)); sel=null;
  if((b-a)*d.fs<2000){ centreAt((a+b)/2); return; }
  fetch(`http://127.0.0.1:${CFG.port}/set?off=${Math.round(((a+b)/2-0.5)*d.fs)}&bw=${Math.round((b-a)*d.fs)}`); });
function drawSpec(){ if(!last) return; const d=last, n=d.spec.length; const c=cs, g=c.getContext('2d');
  const [w,h,dpr]=fit(c); const L={l:58*dpr,r:8*dpr,t:6*dpr,b:18*dpr};
  const i0=Math.floor(v0*(n-1)), i1=Math.max(i0+2,Math.ceil(v1*(n-1))), vis=d.spec.slice(i0,i1+1), s=vis.slice().sort((a,b)=>a-b);
  const y0=s[Math.floor(s.length*0.02)]-1, y1=s[s.length-1]+1;
  axes(g,w,h,dpr,rfOf(d,i0,n),rfOf(d,i1,n),y0,y1,f=>f.toFixed(4),y=>y.toFixed(1),L);
  const X=i=>L.l+(w-L.l-L.r)*(i-i0)/(i1-i0), Y=y=>L.t+(h-L.t-L.b)*(y1-y)/(y1-y0), B=hz=>(hz+d.fs/2)/d.fs*(n-1);
  const band=(lo,hi,col)=>{ const xa=Math.max(L.l,X(lo)), xb=Math.min(w-L.r,X(hi)); if(xb>xa){ g.fillStyle=col; g.fillRect(xa,L.t,xb-xa,h-L.t-L.b);} };
  band(B(d.off-d.bw/2),B(d.off+d.bw/2),'rgba(245,133,24,.15)');
  band(B(-d.dc),B(d.dc),'rgba(120,120,120,.25)');
  (d.notch||[]).forEach(([c0,w0])=>band(B(c0-w0/2),B(c0+w0/2),'rgba(224,49,49,.30)'));
  if(sel){ band(Math.min(sel.a,sel.b)*(n-1),Math.max(sel.a,sel.b)*(n-1),'rgba(76,120,168,.25)'); }
  g.strokeStyle='#4c78a8';g.lineWidth=1*dpr;g.beginPath(); for(let i=i0;i<=i1;i++){ i>i0?g.lineTo(X(i),Y(d.spec[i])):g.moveTo(X(i),Y(d.spec[i])); } g.stroke();
  document.getElementById('rf').textContent = `${T.band} ${rfOf(d,B(d.off-d.bw/2),n).toFixed(4)} – ${rfOf(d,B(d.off+d.bw/2),n).toFixed(4)} MHz RF · ${CFG.trv} · ${T.help}`;
  const med=s[Math.floor(s.length/2)]; drawWf(d,med-6,med+14,i0,i1); }
function col(v){ v=Math.max(0,Math.min(1,v)); const r=Math.round(255*Math.min(1,Math.max(0,1.6*v-0.5))), gg=Math.round(255*Math.min(1,Math.max(0,1.8*v-0.3))),
  b=Math.round(255*Math.max(0,Math.min(1,v<0.4?0.35+1.6*v:1.6-1.6*v))); return [r,gg,b]; }
let wfZoom='';
function drawWf(d,y0,y1,i0,i1){ const c=cw, g=c.getContext('2d'); const [w,h]=fit(c);
  const z=i0+':'+i1; if(!wfImg||wfImg.width!==w||wfImg.height!==h||z!==wfZoom){ wfImg=g.createImageData(w,h); for(let i=3;i<wfImg.data.length;i+=4) wfImg.data[i]=255; wfZoom=z; }
  const rows=wfRows.splice(0); const D=wfImg.data, stride=w*4, Lp=Math.round(58*(window.devicePixelRatio||1)), Rp=Math.round(8*(window.devicePixelRatio||1));
  for(const sp of rows){ D.copyWithin(stride,0,D.length-stride);
    for(let x=0;x<w;x++){ const fr=(x-Lp)/(w-Lp-Rp); if(fr<0||fr>1){ D[x*4]=D[x*4+1]=D[x*4+2]=255; continue; }
      const v=(sp[Math.round(i0+fr*(i1-i0))]-y0)/(y1-y0); const [r,gg,b]=col(v); D[x*4]=r;D[x*4+1]=gg;D[x*4+2]=b;D[x*4+3]=255; } }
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
                   "now": i18n.tr("adesso"),
                   "help": i18n.tr("rotella = zoom, doppio clic = tutto, trascina sullo spettro = banda di misura, clic = centra la banda lì, trascina sul waterfall = sposta la vista, clic destro = notch su una spuria")}}
    return CSS + "<div id='nz'></div>" + JS.replace("__CFG__", json.dumps(cfg))
