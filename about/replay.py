"""Processing replay: plays back the stored outcome of each payment (file order) entering the matching engine.

The engine runs the whole batch at once; this animation does not re-run it. It replays the recorded result
so the audience can watch matched records and exceptions accumulate.
"""
import json

COLORS = {"matched": "#22c55e", "amount_mismatch": "#ef4444", "missing": "#f87171", "referred": "#f59e0b",
          "settlement_mismatch": "#dc2626"}
LABELS = {"matched": "Matched", "amount_mismatch": "Amount mismatch", "missing": "Missing in bank",
          "referred": "Referred to a person", "settlement_mismatch": "Failed settlement"}
MATCHED = {"exact", "tolerant", "fuzzy_id", "settlement"}

TEMPLATE = r"""<!doctype html><html><head><meta charset="utf-8"><style>
*{box-sizing:border-box}html,body{margin:0;background:#0b1220;color:#e2e8f0;font-family:Segoe UI,Arial,sans-serif;font-size:13px}
#wrap{height:__H__px;background:#0b1220;border:1px solid #1e2a44;border-radius:12px;display:flex;flex-direction:column;overflow:hidden}
#bar{display:flex;gap:8px;align-items:center;padding:8px 10px;background:#0f1b33;border-bottom:1px solid #1e2a44;flex-wrap:wrap}
button{background:#13213d;color:#e2e8f0;border:1px solid #2a3b5e;border-radius:8px;padding:5px 12px;cursor:pointer}
button:hover,button.on{border-color:#38bdf8;background:#17294d}
#prog{flex:1;min-width:120px;height:8px;background:#1e2a44;border-radius:6px;overflow:hidden}#pb{height:100%;width:0;background:#38bdf8}
#main{flex:1;display:flex;min-height:0}svg{flex:1;min-width:0}
#side{width:300px;border-left:1px solid #1e2a44;background:#0f1b33;padding:10px;overflow:auto}
#side h4{margin:0 0 6px;color:#7dd3fc;font-size:12px;text-transform:uppercase;letter-spacing:.05em}
.tk{display:flex;justify-content:space-between;gap:6px;padding:2px 0;font-size:11.5px;border-bottom:1px solid #16233f}
.tk b{font-weight:600}.note{color:#94a3b8;font-size:11.5px;line-height:1.45;margin-top:8px}
text{fill:#e2e8f0;font-family:Segoe UI,Arial,sans-serif}
</style></head><body><div id="wrap"><div id="bar"><button id="play">Pause</button><button id="restart">Restart</button>
<span>Speed</span><button class="sp" data-r="8">Slow</button><button class="sp on" data-r="40">Normal</button><button class="sp" data-r="200">Fast</button>
<div id="prog"><div id="pb"></div></div><span id="cnt">0 / 0</span></div>
<div id="main"><svg id="svg" viewBox="0 0 1000 440" preserveAspectRatio="xMidYMid meet"></svg>
<div id="side"><h4>Just processed</h4><div id="tick"></div><h4 style="margin-top:12px">Match rate over the replay</h4>
<svg id="spark" viewBox="0 0 270 70" style="width:100%;height:70px;background:#0b1220;border:1px solid #1e2a44;border-radius:8px"></svg>
<div class="note" id="note"></div></div></div></div>
<script>
const D = __DATA__; const NS='http://www.w3.org/2000/svg'; const $=id=>document.getElementById(id);
const svg=$('svg'); const N=D.items.length; let i=0, acc=0, playing=true, rate=40, last=null;
const mk=(t,a,p)=>{const e=document.createElementNS(NS,t);for(const k in a)e.setAttribute(k,a[k]);if(p)p.appendChild(e);return e;};
const buckets=D.buckets; const ENG={x:400,y:150,w:200,h:140}; const BX=770, BW=210, BH=46;
buckets.forEach((b,k)=>{b.y=30+k*(Math.min(64,340/buckets.length)+8); b.h=Math.min(56,330/buckets.length); b.n=0;});
mk('rect',{x:20,y:150,width:130,height:140,rx:12,fill:'#0f1b33',stroke:'#38bdf8','stroke-width':2},svg);
mk('text',{x:85,y:200,'text-anchor':'middle','font-size':13,'font-weight':700},svg).textContent='Payments';
mk('text',{x:85,y:220,'text-anchor':'middle','font-size':11,fill:'#94a3b8'},svg).textContent='file order';
const left=mk('text',{x:85,y:246,'text-anchor':'middle','font-size':12,fill:'#7dd3fc'},svg);
mk('rect',{x:ENG.x,y:ENG.y,width:ENG.w,height:ENG.h,rx:14,fill:'#13213d',stroke:'#38bdf8','stroke-width':2.5},svg);
mk('text',{x:500,y:205,'text-anchor':'middle','font-size':15,'font-weight':700},svg).textContent='Matching engine';
mk('text',{x:500,y:226,'text-anchor':'middle','font-size':11,fill:'#94a3b8'},svg).textContent='propose, then verify';
const eng=mk('circle',{cx:500,cy:262,r:6,fill:'#38bdf8'},svg);
mk('line',{x1:150,y1:220,x2:ENG.x,y2:220,stroke:'#38bdf8','stroke-width':2,'stroke-dasharray':'5 5'},svg);
buckets.forEach(b=>{mk('line',{x1:600,y1:220,x2:BX,y2:b.y+b.h/2,stroke:b.color,'stroke-width':1.6,'stroke-dasharray':'4 4',opacity:.7},svg);
  b.rect=mk('rect',{x:BX,y:b.y,width:BW,height:b.h,rx:10,fill:'#0f1b33',stroke:b.color,'stroke-width':2},svg);
  mk('text',{x:BX+12,y:b.y+18,'font-size':12,'font-weight':700},svg).textContent=b.label;
  b.num=mk('text',{x:BX+BW-12,y:b.y+18,'text-anchor':'end','font-size':15,'font-weight':700,fill:b.color},svg);
  b.sub=mk('text',{x:BX+12,y:b.y+b.h-8,'font-size':10.5,fill:'#94a3b8'},svg); b.sub.textContent=b.detail||'';
  b.num.textContent='0'; });
const gT=mk('g',{},svg); const toks=[]; const subs={};
function spawn(){ const it=D.items[i]; const b=buckets.find(x=>x.key===it.b);
  const c=mk('circle',{r:6,fill:b.color,cx:150,cy:220},gT); toks.push({el:c,b,t:0,it,idx:i}); i++; left.textContent=(N-i)+' waiting'; }
function arrive(t){ t.b.n++; t.b.num.textContent=t.b.n; subs[t.b.key]=subs[t.b.key]||{}; subs[t.b.key][t.it.o]=(subs[t.b.key][t.it.o]||0)+1;
  if(t.b.key==='matched'){ t.b.sub.textContent=Object.entries(subs.matched).map(([k,v])=>k+' '+v).join('  '); }
  done++; if(t.it.b==='matched') matched++; hist.push(100*matched/done);
  const row=document.createElement('div'); row.className='tk'; row.innerHTML='<span>'+t.it.id+'</span><b style="color:'+t.b.color+'">'+t.it.o+'</b>';
  $('tick').prepend(row); while($('tick').children.length>9) $('tick').removeChild($('tick').lastChild);
  $('cnt').textContent=done+' / '+N; $('pb').style.width=(100*done/N)+'%'; spark(); }
let done=0, matched=0, hist=[];
function spark(){ const s=$('spark'); s.innerHTML=''; if(hist.length<2) return; const pts=hist.filter((_,k)=>k%Math.ceil(hist.length/120)===0||k===hist.length-1);
  const p=pts.map((v,k)=>(k/(pts.length-1)*260+5)+','+(65-v*0.6)).join(' ');
  mk('polyline',{points:p,fill:'none',stroke:'#22c55e','stroke-width':2},s); const t=mk('text',{x:8,y:12,'font-size':10,fill:'#94a3b8'},s); t.textContent=hist[hist.length-1].toFixed(1)+'% matched so far'; }
function frame(ts){ if(last===null) last=ts; const dt=Math.min((ts-last)/1000,0.1); last=ts;
  if(playing){ acc+=dt*rate; while(acc>=1&&i<N){acc-=1;spawn();} toks.forEach(t=>t.t+=dt); }
  for(let k=toks.length-1;k>=0;k--){ const t=toks[k]; const p=Math.min(t.t/1.5,1);
    if(p<0.45){ const q=p/0.45; t.el.setAttribute('cx',150+(ENG.x-150)*q); t.el.setAttribute('cy',220); }
    else if(p<0.55){ t.el.setAttribute('cx',ENG.x+ENG.w*((p-0.45)/0.1)*0.5); t.el.setAttribute('cy',220); }
    else { const q=(p-0.55)/0.45, x0=600, y0=220, x1=BX+10, y1=t.b.y+t.b.h/2; t.el.setAttribute('cx',x0+(x1-x0)*q); t.el.setAttribute('cy',y0+(y1-y0)*q); }
    if(p>=1){ arrive(t); t.el.remove(); toks.splice(k,1); } }
  eng.setAttribute('r',6+(toks.length>0?2*Math.sin(ts/120):0));
  if(done===N&&N>0) $('note').textContent='Replay finished: '+N+' payments processed. Counts above are the recorded outcomes of these payments.';
  requestAnimationFrame(frame); }
$('note').textContent=D.note;
$('cnt').textContent='0 / '+N; left.textContent=N+' waiting';
$('play').addEventListener('click',()=>{playing=!playing;$('play').textContent=playing?'Pause':'Play';});
$('restart').addEventListener('click',()=>{toks.forEach(t=>t.el.remove());toks.length=0;i=0;acc=0;done=0;matched=0;hist=[];playing=true;$('play').textContent='Pause';
  buckets.forEach(b=>{b.n=0;b.num.textContent='0';b.sub.textContent=b.detail||'';});for(const k in subs)delete subs[k];$('tick').innerHTML='';$('pb').style.width='0';$('cnt').textContent='0 / '+N;left.textContent=N+' waiting';spark();$('note').textContent=D.note;});
document.querySelectorAll('.sp').forEach(b=>b.addEventListener('click',()=>{document.querySelectorAll('.sp').forEach(x=>x.classList.remove('on'));b.classList.add('on');rate=+b.dataset.r;}));
window.__replay={state:()=>({done,matched,i,N,counts:Object.fromEntries(buckets.map(b=>[b.key,b.n]))}),setRate:r=>{rate=r;}};
requestAnimationFrame(frame);
</script></body></html>"""


def build_html(items, height=470, note=""):
    """items: list of (payment_id, outcome). Returns the HTML for components.html."""
    order = ["matched", "amount_mismatch", "missing", "referred", "settlement_mismatch"]
    rows = [dict(id=p, o=o, b=("matched" if o in MATCHED else o)) for p, o in items]
    present = [k for k in order if any(r["b"] == k for r in rows)]
    buckets = [dict(key=k, label=LABELS[k], color=COLORS[k], detail="") for k in present]
    data = dict(items=rows, buckets=buckets, note=note)
    return TEMPLATE.replace("__H__", str(int(height))).replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
