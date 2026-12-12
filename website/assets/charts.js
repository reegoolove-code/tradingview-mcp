/* Nabd SPX shared charts (SVG, drawn at the element's width) */
(function(){
const N=window.N,M=window.MKT;
const CH=window.CH={};
let tip;const T=()=>tip||(tip=Object.assign(document.body.appendChild(document.createElement('div')),{className:'tip'}));
CH.tipShow=(e,txt)=>{const t=T();t.textContent=txt;t.style.display='block';const x=Math.min(innerWidth-t.offsetWidth-8,e.clientX+14);t.style.left=x+'px';t.style.top=(e.clientY+18)+'px'};
CH.tipHide=()=>{if(tip)tip.style.display='none'};

/* candles + VWAP + gamma/value levels + volume profile */
CH.price=(svg,m,lv,tf=5)=>{
 const W=svg.clientWidth,H=svg.clientHeight;if(!W)return;
 const bars=[];for(let i=0;i<m.bars.length;i+=tf){const s=m.bars.slice(i,i+tf);bars.push({t:s[0].t,o:s[0].o,c:s[s.length-1].c,h:Math.max(...s.map(b=>b.h)),l:Math.min(...s.map(b=>b.l))})}
 const sm=W<520,padR=sm?92:Math.min(150,Math.max(128,W*.22)),padL=6,padT=12,padB=22,plotW=W-padR-padL;
 const S=lv.S;
 const L=[[lv.call,sm?'Call':'Call wall','var(--up)',1],[lv.vah,'VAH','var(--dim)',0],[lv.poc,'POC','var(--gold)',0],[lv.flip,sm?'Flip':'Gamma flip','var(--ink)',1],[lv.val,'VAL','var(--dim)',0],[lv.put,sm?'Put':'Put wall','var(--dn)',1]];
 const lo=Math.min(lv.lo,lv.put,lv.flip)-m.C.step*2,hi=Math.max(lv.hi,lv.call)+m.C.step*2;
 const y=v=>padT+(hi-v)/(hi-lo)*(H-padT-padB);
 const bw=plotW/Math.max(bars.length,78/tf*5),x=i=>padL+i*bw+bw/2;
 let g='';const gs=m.C.big/2;
 for(let v=Math.ceil(lo/gs)*gs;v<=hi;v+=gs)g+=`<line x1="${padL}" x2="${padL+plotW}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${padL+2}" y="${y(v)-3}" font-size="10" fill="var(--dim)">${N.f0(v)}</text>`;
 g+=`<rect x="${padL}" y="${y(lv.call)}" width="${plotW}" height="${Math.max(0,y(lv.flip)-y(lv.call))}" fill="var(--up)" opacity=".05"/><rect x="${padL}" y="${y(lv.flip)}" width="${plotW}" height="${Math.max(0,y(lv.put)-y(lv.flip))}" fill="var(--dn)" opacity=".06"/>`;
 g+=`<rect x="${padL}" y="${y(lv.vah)}" width="${plotW}" height="${y(lv.val)-y(lv.vah)}" fill="var(--ink)" opacity=".04"/>`;
 const mx=Math.max(...lv.rows.map(r=>r[1])),pw=Math.min(90,padR*.6),hs=m.C.step/4;
 lv.rows.forEach(([k,v])=>{const w=v/mx*pw,va=k>=lv.val&&k<=lv.vah;g+=`<rect x="${padL+plotW-w}" y="${y(k+hs)}" width="${w}" height="${Math.max(1,y(k-hs)-y(k+hs)-.5)}" fill="${k===lv.poc?'var(--gold)':'var(--up)'}" opacity="${k===lv.poc?.75:va?.25:.12}"/>`});
 const used=[];
 L.forEach(([v,n,c,solid])=>{const yy=y(v);g+=`<line x1="${padL}" x2="${padL+plotW}" y1="${yy}" y2="${yy}" stroke="${c}" stroke-width="${solid?1.4:1}" stroke-dasharray="${/Call|Put/.test(n)?'':'4 4'}"/>`;
  let ly=yy;while(used.some(u=>Math.abs(u-ly)<15))ly+=15;used.push(ly);
  g+=`<path d="M${padL+plotW} ${yy}L${padL+plotW+9} ${ly}" stroke="${c}" fill="none"/><text x="${padL+plotW+12}" y="${ly+4}" font-size="${sm?11:12}" fill="${c}">${n} <tspan font-weight="700">${N.f0(v)}</tspan></text>`});
 g+=`<polyline points="${bars.map((b,i)=>`${x(i)},${y(lv.vw[Math.min(m.bars.length-1,b.t+tf-1)])}`).join(' ')}" fill="none" stroke="var(--vw)" stroke-width="1.6"/>`;
 g+=`<text x="${x(bars.length-1)-4}" y="${y(lv.vwap)+14}" font-size="11" text-anchor="end" fill="var(--vw)">VWAP</text>`;
 const cw=Math.max(1,bw*.62);
 bars.forEach((b,i)=>{const up=b.c>=b.o,c=up?'var(--up)':'var(--dn)',yo=y(b.o),yc=y(b.c);
  g+=`<line x1="${x(i)}" x2="${x(i)}" y1="${y(b.h)}" y2="${y(b.l)}" stroke="${c}"/><rect x="${x(i)-cw/2}" y="${Math.min(yo,yc)}" width="${cw}" height="${Math.max(1,Math.abs(yc-yo))}" fill="${up?'var(--s1)':c}" stroke="${c}"/>`});
 const yp=y(S);g+=`<line x1="${padL}" x2="${padL+plotW}" y1="${yp}" y2="${yp}" stroke="var(--ink)" stroke-dasharray="2 3" opacity=".5"/><rect x="${padL+plotW-64}" y="${yp-10}" width="62" height="20" rx="4" fill="var(--ink)"/><text x="${padL+plotW-33}" y="${yp+4}" font-size="12" text-anchor="middle" fill="var(--bg)" font-weight="700">${N.f2(S)}</text>`;
 for(let t=0;t<390;t+=60){const i=t/tf;g+=`<text x="${x(i)}" y="${H-6}" font-size="10" text-anchor="middle" fill="var(--dim)">${M.ttime(t)}</text>`}
 g+=`<line class="xh" x1="0" x2="0" y1="${padT}" y2="${H-padB}" stroke="var(--dim)" stroke-dasharray="3 3" visibility="hidden"/>`;
 svg.innerHTML=g;
 svg.onpointermove=e=>{const r=svg.getBoundingClientRect(),mx=e.clientX-r.left,i=Math.floor((mx-padL)/bw);const xh=svg.querySelector('.xh');
  if(i<0||i>=bars.length||mx>padL+plotW){CH.tipHide();xh.setAttribute('visibility','hidden');return}
  const b=bars[i];xh.setAttribute('x1',x(i));xh.setAttribute('x2',x(i));xh.setAttribute('visibility','visible');
  CH.tipShow(e,`${M.ttime(b.t)}  O ${N.f2(b.o)}  H ${N.f2(b.h)}  L ${N.f2(b.l)}  C ${N.f2(b.c)}`)};
 svg.onpointerleave=()=>{CH.tipHide();const xh=svg.querySelector('.xh');if(xh)xh.setAttribute('visibility','hidden')};
};

/* GEX profile curve: total dealer gamma vs hypothetical spot */
CH.curve=(svg,m,pr,S,opt={})=>{
 const W=svg.clientWidth,H=svg.clientHeight;if(!W)return;
 const pad={l:58,r:14,t:16,b:30},iw=W-pad.l-pad.r,ih=H-pad.t-pad.b;
 const xs=pr.pts.map(p=>p[0]),ys=pr.pts.map(p=>p[1]/1e9);const x0=xs[0],x1=xs[xs.length-1];
 const ymax=Math.max(...ys.map(Math.abs))*1.12;
 const x=v=>pad.l+(v-x0)/(x1-x0)*iw,y=v=>pad.t+(ymax-v)/(2*ymax)*ih;
 let g='';
 for(let k=-2;k<=2;k++){const v=ymax*k/2.24;g+=`<line x1="${pad.l}" x2="${W-pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${pad.l-6}" y="${y(v)+4}" font-size="10" text-anchor="end" fill="var(--dim)">${v>=0?'':'−'}$${Math.abs(v).toFixed(1)}bn</text>`}
 const st=m.C.big;for(let v=Math.ceil(x0/st)*st;v<=x1;v+=st)g+=`<line x1="${x(v)}" x2="${x(v)}" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--line)" opacity=".6"/><text x="${x(v)}" y="${H-10}" font-size="10" text-anchor="middle" fill="var(--dim)">${N.f0(v)}</text>`;
 const line=pr.pts.map(p=>`${x(p[0])},${y(p[1]/1e9)}`).join(' ');
 g+=`<defs><clipPath id="cpU"><rect x="0" y="0" width="${W}" height="${y(0)}"/></clipPath><clipPath id="cpD"><rect x="0" y="${y(0)}" width="${W}" height="${H}"/></clipPath></defs>`;
 const area=`M${x(x0)},${y(0)} L${line.replace(/ /g,' L')} L${x(x1)},${y(0)}Z`;
 g+=`<path d="${area}" fill="var(--up)" opacity=".28" clip-path="url(#cpU)"/><path d="${area}" fill="var(--dn)" opacity=".3" clip-path="url(#cpD)"/>`;
 g+=`<polyline points="${line}" fill="none" stroke="var(--ink)" stroke-width="1.8"/><line x1="${pad.l}" x2="${W-pad.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--mute)"/>`;
 if(pr.flip){g+=`<line x1="${x(pr.flip)}" x2="${x(pr.flip)}" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--gold)" stroke-dasharray="5 4" stroke-width="1.5"/><text x="${x(pr.flip)+5}" y="${pad.t+12}" font-size="12" fill="var(--gold)">Flip ${N.f0(pr.flip)}</text>`}
 g+=`<line x1="${x(S)}" x2="${x(S)}" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--ink)" stroke-width="1.5"/><circle cx="${x(S)}" cy="${y(M.total(m,S)/1e9)}" r="5" fill="var(--ink)"/><text x="${x(S)+(x(S)>W-140?-6:6)}" y="${H-pad.b-8}" font-size="12" font-weight="700" fill="var(--ink)" text-anchor="${x(S)>W-140?'end':'start'}">SPOT ${N.f2(S)}</text>`;
 if(opt.what!=null&&opt.what!==S&&opt.what>=x0&&opt.what<=x1){const w=opt.what,tw=M.total(m,w)/1e9;g+=`<line x1="${x(w)}" x2="${x(w)}" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--vw)" stroke-width="1.5" stroke-dasharray="3 3"/><circle cx="${x(w)}" cy="${y(tw)}" r="6" fill="none" stroke="var(--vw)" stroke-width="2"/><text x="${x(w)+(x(w)>W-150?-6:6)}" y="${pad.t+30}" font-size="12" font-weight="700" fill="var(--vw)" text-anchor="${x(w)>W-150?'end':'start'}">TEST ${N.f0(w)} · ${tw>=0?'+':'−'}$${Math.abs(tw).toFixed(2)}bn</text>`}
 if(W>=560)g+=`<text x="${pad.l+8}" y="${pad.t+14}" font-size="12" fill="var(--up)">+ GEX: dampened moves</text><text x="${pad.l+8}" y="${H-pad.b-10}" font-size="12" fill="var(--dn)">− GEX: faster moves</text>`;
 svg.innerHTML=g;
 svg.onpointermove=e=>{const r=svg.getBoundingClientRect(),v=x0+(e.clientX-r.left-pad.l)/iw*(x1-x0);if(v<x0||v>x1)return CH.tipHide();CH.tipShow(e,`${m.sym} ${N.f0(v)} → GEX ${(M.total(m,v)/1e9).toFixed(2)}bn per 1%`)};
 svg.onpointerleave=CH.tipHide;
};

/* per-strike GEX as HTML bars (puts left, calls right) */
CH.strikes=(el,m,S,mode='net',near=14)=>{const bs=M.byStrike(m,S);const ds=m.C.step*2;
 const rows=bs.filter(b=>Math.abs(b.K-S)<=near*ds&&Math.round(b.K/m.C.step)%2===0).sort((a,b)=>b.K-a.K);
 const val=b=>mode==='net'?[Math.min(0,b.net),Math.max(0,b.net)]:[b.p,b.c];
 const mx=Math.max(...rows.map(b=>Math.max(...val(b).map(Math.abs))));const curK=rows.reduce((a,b)=>Math.abs(b.K-S)<Math.abs(a.K-S)?b:a).K;
 el.innerHTML=rows.map(b=>{const [n,p]=val(b);return `<div class="sr${b.K===curK?' now':''}"><span class="sk">${N.f0(b.K)}</span><span class="sn">${n<0?`<i style="width:${-n/mx*100}%" title="${(n/1e6).toFixed(0)}M"></i>`:''}</span><span class="sp">${p>0?`<i style="width:${p/mx*100}%" title="${(p/1e6).toFixed(0)}M"></i>`:''}</span></div>`}).join('')};
/* net GEX by strike as vertical bars, biggest + and − strikes marked (overview cards) */
CH.bars=(svg,m,S,opt={})=>{
 const W=svg.clientWidth,H=svg.clientHeight;if(!W)return;
 const span=m.C.big*(opt.span||3),bs=M.byStrike(m,S,opt.T).filter(b=>Math.abs(b.K-S)<=span);if(!bs.length){svg.innerHTML='';return}
 const pad={l:8,r:8,t:26,b:22},iw=W-pad.l-pad.r,ih=H-pad.t-pad.b;
 const k0=bs[0].K,k1=bs[bs.length-1].K,ymax=Math.max(...bs.map(b=>Math.abs(b.net)))*1.18||1;
 const x=k=>pad.l+(k-k0+m.C.step/2)/(k1-k0+m.C.step)*iw,y=v=>pad.t+(ymax-v)/(2*ymax)*ih,bw=Math.max(1,iw/bs.length*.72);
 const hi=bs.reduce((a,b)=>b.net>a.net?b:a),lo=bs.reduce((a,b)=>b.net<a.net?b:a),tot=bs.reduce((a,b)=>a+b.net,0);
 let g=`<line x1="${pad.l}" x2="${W-pad.r}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line)"/>`;
 bs.forEach(b=>{const top=Math.min(y(0),y(b.net)),h=Math.max(1,Math.abs(y(b.net)-y(0)));g+=`<rect x="${x(b.K)-bw/2}" y="${top}" width="${bw}" height="${h}" rx="1" fill="${b.net>=0?'var(--up)':'var(--dn)'}" opacity="${b===hi||b===lo?1:.62}"><title>${N.f0(b.K)}: ${(b.net/1e6).toFixed(0)}M</title></rect>`});
 const st=m.C.big;for(let v=Math.ceil(k0/st)*st;v<=k1;v+=st)g+=`<text x="${x(v)}" y="${H-6}" font-size="10" text-anchor="middle" fill="var(--dim)">${N.f0(v)}</text>`;
 const lab=(b,c,up)=>{const yy=up?y(b.net)-6:y(b.net)+14,anc=x(b.K)<40?'start':x(b.K)>W-40?'end':'middle';return `<text x="${x(b.K)}" y="${yy}" font-size="11" font-weight="700" text-anchor="${anc}" fill="${c}">${N.f0(b.K)}</text>`};
 if(hi.net>0)g+=lab(hi,'var(--up)',true);if(lo.net<0)g+=lab(lo,'var(--dn)',false);
 g+=`<line x1="${x(S)}" x2="${x(S)}" y1="${pad.t-6}" y2="${H-pad.b}" stroke="var(--ink)" stroke-width="1.4"/>`;
 g+=`<text x="${W-pad.r}" y="14" font-size="12" text-anchor="end" fill="var(--ink)" font-weight="700">${N.f2(S)}</text>`;
 svg.innerHTML=g;return {hi,lo,tot}};

/* intraday: price with call wall / put wall / flip as they moved, and total GEX underneath */
CH.trend=(svg,m,ser)=>{
 const W=svg.clientWidth,H=svg.clientHeight;if(!W||ser.length<2)return;
 const pad={l:8,r:sm(W)?54:70,t:12,b:22},iw=W-pad.l-pad.r,h1=(H-pad.t-pad.b)*.64,gap=14,h2=H-pad.t-pad.b-h1-gap;
 function sm(w){return w<520}
 const vals=ser.flatMap(p=>[p.S,p.cw,p.pw,p.flip].filter(v=>v!=null)),lo=Math.min(...vals)-m.C.step,hi=Math.max(...vals)+m.C.step;
 const x=t=>pad.l+t/389*iw,y=v=>pad.t+(hi-v)/(hi-lo)*h1;
 const gHi=Math.max(0,...ser.map(p=>p.tot))*1.08,gLo=Math.min(0,...ser.map(p=>p.tot))*1.08,gR=(gHi-gLo)||1,y2=v=>pad.t+h1+gap+(gHi-v)/gR*h2;
 let g='';const gs=m.C.big/2;
 for(let v=Math.ceil(lo/gs)*gs;v<=hi;v+=gs)g+=`<line x1="${pad.l}" x2="${pad.l+iw}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)"/><text x="${pad.l+iw+6}" y="${y(v)+4}" font-size="10" fill="var(--dim)">${N.f0(v)}</text>`;
 const step=(k,c,dash)=>{let d='';ser.forEach((p,i)=>{if(p[k]==null)return;d+=(d?`H${x(p.t)}V${y(p[k])}`:`M${x(p.t)} ${y(p[k])}`)});return `<path d="${d}" fill="none" stroke="${c}" stroke-width="1.6" ${dash?'stroke-dasharray="5 4"':''}/>`};
 g+=step('cw','var(--up)')+step('pw','var(--dn)')+step('flip','var(--gold)',1);
 g+=`<polyline points="${ser.map(p=>`${x(p.t)},${y(p.S)}`).join(' ')}" fill="none" stroke="var(--ink)" stroke-width="1.8"/>`;
 const last=ser[ser.length-1];g+=`<circle cx="${x(last.t)}" cy="${y(last.S)}" r="4" fill="var(--ink)"/>`;
 const bw=Math.max(1,iw/ser.length*.7);
 g+=`<line x1="${pad.l}" x2="${pad.l+iw}" y1="${y2(0)}" y2="${y2(0)}" stroke="var(--line)"/><text x="${pad.l+iw+6}" y="${pad.t+h1+gap+10}" font-size="10" fill="var(--dim)">GEX</text>`;
 ser.forEach(p=>{g+=`<rect x="${x(p.t)-bw/2}" y="${Math.min(y2(0),y2(p.tot))}" width="${bw}" height="${Math.max(1,Math.abs(y2(p.tot)-y2(0)))}" fill="${p.tot>=0?'var(--up)':'var(--dn)'}" opacity=".7"/>`});
 for(let t=0;t<390;t+=60)g+=`<text x="${x(t)}" y="${H-6}" font-size="10" text-anchor="${t?'middle':'start'}" fill="var(--dim)">${M.ttime(t)}</text>`;
 g+=`<line class="xh" x1="0" x2="0" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--dim)" stroke-dasharray="3 3" visibility="hidden"/>`;
 svg.innerHTML=g;
 svg.onpointermove=e=>{const r=svg.getBoundingClientRect(),t=(e.clientX-r.left-pad.l)/iw*389;const xh=svg.querySelector('.xh');
  if(t<0||t>389){CH.tipHide();xh.setAttribute('visibility','hidden');return}
  const p=ser.reduce((a,b)=>Math.abs(b.t-t)<Math.abs(a.t-t)?b:a);xh.setAttribute('x1',x(p.t));xh.setAttribute('x2',x(p.t));xh.setAttribute('visibility','visible');
  CH.tipShow(e,`${M.ttime(p.t)}  ${N.f2(p.S)}  Call ${N.f0(p.cw)}  Put ${N.f0(p.pw)}  Flip ${p.flip?N.f0(p.flip):'—'}  GEX ${(p.tot/1e9).toFixed(2)}bn`)};
 svg.onpointerleave=()=>{CH.tipHide();const xh=svg.querySelector('.xh');if(xh)xh.setAttribute('visibility','hidden')};
};

/* live gamma by strike: smooth area of net dealer GEX ($M per 1%) with the price (ATM) marker */
CH.gline=(svg,rows,S,step)=>{
 const W=svg.clientWidth,H=svg.clientHeight;if(!W||!rows.length)return;
 const pad={l:46,r:12,t:18,b:26},iw=W-pad.l-pad.r,ih=H-pad.t-pad.b;
 const xs=rows.map(r=>r.K),ys=rows.map(r=>r.net/1e6),x0=xs[0],x1=xs[xs.length-1];
 let ymax=Math.max(...ys,0),ymin=Math.min(...ys,0);const span=(ymax-ymin)||1;ymax+=span*.1;ymin-=span*.06;
 const x=v=>pad.l+(v-x0)/((x1-x0)||1)*iw,y=v=>pad.t+(ymax-v)/(ymax-ymin)*ih;
 const fm=v=>{const a=Math.abs(v);return (v<0?'−':'')+(a>=1000?(a/1000).toFixed(a>=10000?0:1)+'B':a.toFixed(a>=10?0:1)+'M')};
 let g='';const ticks=5;
 for(let i=0;i<=ticks;i++){const v=ymin+(ymax-ymin)*i/ticks;g+=`<line x1="${pad.l}" x2="${W-pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="var(--line)" opacity=".7"/><text x="${pad.l-6}" y="${y(v)+4}" font-size="10" text-anchor="end" fill="var(--dim)">${fm(v)}</text>`}
 const every=Math.max(1,Math.ceil(rows.length/(W/46)));
 rows.forEach((r,i)=>{if(i%every)return;g+=`<line x1="${x(r.K)}" x2="${x(r.K)}" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--line)" opacity=".35"/><text x="${x(r.K)}" y="${H-8}" font-size="10" text-anchor="middle" fill="var(--dim)">${N.f0(r.K)}</text>`});
 const P=rows.map(r=>[x(r.K),y(r.net/1e6)]);
 let d=`M${P[0][0]},${P[0][1]}`;for(let i=0;i<P.length-1;i++){const p0=P[i-1]||P[i],p1=P[i],p2=P[i+1],p3=P[i+2]||p2;
  d+=`C${p1[0]+(p2[0]-p0[0])/6},${p1[1]+(p2[1]-p0[1])/6} ${p2[0]-(p3[0]-p1[0])/6},${p2[1]-(p3[1]-p1[1])/6} ${p2[0]},${p2[1]}`}
 const y0=y(0),area=`${d}L${P[P.length-1][0]},${y0}L${P[0][0]},${y0}Z`;
 g+=`<defs><linearGradient id="glU" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--up)" stop-opacity=".45"/><stop offset="1" stop-color="var(--up)" stop-opacity=".02"/></linearGradient>
  <clipPath id="glA"><rect x="0" y="0" width="${W}" height="${y0}"/></clipPath><clipPath id="glB"><rect x="0" y="${y0}" width="${W}" height="${H}"/></clipPath></defs>`;
 g+=`<path d="${area}" fill="url(#glU)" clip-path="url(#glA)"/><path d="${area}" fill="var(--dn)" opacity=".25" clip-path="url(#glB)"/>`;
 g+=`<path d="${d}" fill="none" stroke="var(--up)" stroke-width="2" clip-path="url(#glA)"/><path d="${d}" fill="none" stroke="var(--dn)" stroke-width="2" clip-path="url(#glB)"/>`;
 g+=`<line x1="${pad.l}" x2="${W-pad.r}" y1="${y0}" y2="${y0}" stroke="var(--dim)" stroke-dasharray="3 3"/>`;
 if(S>=x0&&S<=x1){const xa=x(S);g+=`<line x1="${xa}" x2="${xa}" y1="${pad.t}" y2="${H-pad.b}" stroke="var(--gold)" stroke-width="1.5"/><text x="${xa}" y="${pad.t-5}" font-size="11" text-anchor="middle" fill="var(--gold)" font-weight="700">ATM ${N.f0(S)}</text>`}
 g+=`<circle class="gdot" r="4" fill="var(--ink)" visibility="hidden"/>`;
 svg.innerHTML=g;
 svg.onpointermove=e=>{const b=svg.getBoundingClientRect(),mx=e.clientX-b.left;let i=Math.round((mx-pad.l)/iw*(rows.length-1));i=Math.max(0,Math.min(rows.length-1,i));
  const r=rows[i],c=svg.querySelector('.gdot');c.setAttribute('cx',x(r.K));c.setAttribute('cy',y(r.net/1e6));c.setAttribute('visibility','visible');
  CH.tipShow(e,`${N.f0(r.K)}  ·  net ${fm(r.net/1e6)}  ·  call ${fm(r.c/1e6)}  ·  put ${fm(r.p/1e6)}`)};
 svg.onpointerleave=()=>{CH.tipHide();const c=svg.querySelector('.gdot');if(c)c.setAttribute('visibility','hidden')};
};
})();
