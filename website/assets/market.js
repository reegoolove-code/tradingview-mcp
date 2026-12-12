/* Nabd SPX market engine.
   Prices and open interest are SIMULATED (seeded by date so every page agrees).
   The analytics are real: Black-Scholes gamma, dealer GEX = gamma x OI x 100 x S^2 x 1%,
   gamma flip from the GEX profile, call/put walls, VWAP, value area, expected move. */
(function(){
const N=window.N;
const SYM={SPX:{p0:6874.35,step:5,big:50,vol:0.75,name:'S&P 500'},NDX:{p0:24810.4,step:25,big:250,vol:3.1,name:'Nasdaq 100'},SPY:{p0:686.1,step:1,big:5,vol:0.075,name:'SPDR S&P 500 ETF'}};
const hash=s=>{let h=2166136261;for(const c of s){h^=c.charCodeAt(0);h=Math.imul(h,16777619)}return h>>>0};
const rng=seed=>{let s=seed>>>0;return()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296}};
const gauss=r=>{let u=0,v=0;while(!u)u=r();while(!v)v=r();return Math.sqrt(-2*Math.log(u))*Math.cos(2*Math.PI*v)};
const phi=x=>Math.exp(-x*x/2)/Math.sqrt(2*Math.PI);
const bsGamma=(S,K,T,v)=>{const st=v*Math.sqrt(T);const d1=(Math.log(S/K)+0.5*v*v*T)/st;return phi(d1)/(S*st)};

function make(sym){
 const C=SYM[sym]||SYM.SPX;const day=N.nyParts().date;const r=rng(hash(day+sym));
 const ses=N.session();const n=Math.max(30,Math.min(390,ses.open?ses.mins-570+1:390));
 const bars=[];let p=C.p0*(1+gauss(r)*0.002);const prev=p-gauss(r)*C.vol*6;const mag=C.p0*(1+0.004+r()*0.002);
 for(let i=0;i<n;i++){const o=p;let h=o,l=o;const drift=(i<60?0.04:i<200?0.07:-0.03)*C.vol;
  for(let k=0;k<4;k++){p+=gauss(r)*C.vol+drift/4+(mag-p)*0.0012;h=Math.max(h,p);l=Math.min(l,p)}
  bars.push({t:i,o,h:h+r()*C.vol*.5,l:l-r()*C.vol*.5,c:p,v:(900+r()*900)*(i<30||i>360?1.8:1)})}
 /* open interest by strike (deterministic for the day) */
 const center=Math.round(C.p0/C.big)*C.big;const strikes=[];
 for(let k=center-C.big*8;k<=center+C.big*8;k+=C.step)strikes.push(k);
 const oi=strikes.map(K=>{const rb=(K%C.big===0?3:K%(C.big/2)===0?1.6:1);
  const c=rb*(400+r()*500)*(1+2.6*Math.exp(-(((K-(center+C.big*1.5))/(C.big*1.6))**2)));
  const pu=rb*(400+r()*500)*(1+2.9*Math.exp(-(((K-(center-C.big*1.5))/(C.big*1.8))**2)));
  const near=Math.exp(-(((K-C.p0)/(C.big*1.2))**2));return {K,c,p:pu,vc:Math.round(c*(0.2+1.2*near)*r()),vp:Math.round(pu*(0.2+1.2*near)*r())}});
 const m={sym,C,bars,prev,oi,vix:15.8+gauss(r)*0.6,vixPrev:16.4,r,
  macro:[['VIX',15.8,16.4],['SPY',686.1,683.9],['DXY',98.62,98.73],['GOLD',4385.2,4370.1],['WTI',61.84,62.3],['US10Y',4.08,4.06],['ES1!',6905.8,6873.1],['NDX',24810.4,24706.9],['RUT',2512.7,2517.2]].map(([s,v,pv])=>({s,v:v*(1+gauss(r)*0.002),pv}))};
 return m;
}
const cache={};
const MKT=window.MKT={SYM,bsGamma,get:sym=>cache[sym]||(cache[sym]=make(sym))};

MKT.last=m=>m.bars[m.bars.length-1].c;
/* years to the 4:00 pm ET expiry (0DTE); next day if closed */
MKT.T=()=>{const s=N.session();const left=s.open?Math.max(5,s.close-s.mins):390;return left/(365*1440)+(s.open?0:0.6/365)};
MKT.Tm=m=>m.tYears||MKT.T();
MKT.iv=(m,K,S)=>{if(m.live){const o=m.oi.find(x=>x.K===K);const v=o&&((o.ivc&&o.ivp)?(o.ivc+o.ivp)/2:(o.ivc||o.ivp));if(v)return v}const b=m.vix/100;return Math.min(b*2.6,Math.max(b*0.6,b*(1+3.2*(S-K)/S)))};
/* per-strike dealer GEX in $ per 1% move. Dealers long calls / short puts convention */
MKT.byStrike=(m,S=MKT.last(m),T=MKT.Tm(m))=>m.oi.map(o=>{const iv=MKT.iv(m,o.K,S),ic=m.live&&o.ivc?o.ivc:iv,ip=m.live&&o.ivp?o.ivp:iv;const gc=o.c&&ic?bsGamma(S,o.K,T,ic)*o.c*100*S*S*0.01:0,gp=o.p&&ip?bsGamma(S,o.K,T,ip)*o.p*100*S*S*0.01:0;return {K:o.K,c:gc,p:-gp,net:gc-gp}});
const ncdf=x=>{const t=1/(1+0.2316419*Math.abs(x)),d=0.3989423*Math.exp(-x*x/2);const p=d*t*(0.3193815+t*(-0.3565638+t*(1.781478+t*(-1.821256+t*1.330274))));return x>0?1-p:p};
MKT.ncdf=ncdf;
MKT.optPrice=(m,o,call,S=MKT.last(m),T=MKT.Tm(m))=>{const mid=call?o.mc:o.mp;if(mid)return mid;const v=MKT.iv(m,o.K,S),st=v*Math.sqrt(T);if(!(st>0))return Math.max(0,call?S-o.K:o.K-S);
 const d1=(Math.log(S/o.K)+0.5*st*st)/st,d2=d1-st;return call?S*ncdf(d1)-o.K*ncdf(d2):o.K*ncdf(-d2)-S*ncdf(-d1)};
MKT.total=(m,S,T)=>MKT.byStrike(m,S,T).reduce((a,b)=>a+b.net,0);
MKT.profile=(m,T=MKT.Tm(m))=>{const S0=MKT.last(m),C=m.C,pts=[];const span=C.big*4;
 for(let s=S0-span;s<=S0+span;s+=span/60)pts.push([s,MKT.total(m,s,T)]);
 let flip=null;for(let i=1;i<pts.length;i++){if(Math.sign(pts[i][1])!==Math.sign(pts[i-1][1])){const [x0,y0]=pts[i-1],[x1,y1]=pts[i];const f=x0+(x1-x0)*(-y0/(y1-y0));if(flip===null||Math.abs(f-S0)<Math.abs(flip-S0))flip=f}}
 return {pts,flip}};
MKT.levels=m=>{const S=MKT.last(m),bs=MKT.byStrike(m,S);const cw=bs.reduce((a,b)=>b.c>a.c?b:a),pw=bs.reduce((a,b)=>b.p<a.p?b:a);
 const pr=MKT.profile(m);const net=bs.reduce((a,b)=>a+b.net,0);
 /* VWAP and value area from bars */
 let pv=0,vv=0;const vw=[];m.bars.forEach(b=>{const tp=(b.h+b.l+b.c)/3;pv+=tp*b.v;vv+=b.v;vw.push(pv/vv)});
 const step=m.C.step/2,prof={};m.bars.forEach(b=>{const k=Math.round(((b.h+b.l+b.c)/3)/step)*step;prof[k]=(prof[k]||0)+b.v});
 const rows=Object.entries(prof).map(([k,v])=>[+k,v]).sort((a,b)=>a[0]-b[0]);const poc=rows.reduce((a,b)=>b[1]>a[1]?b:a);
 let acc=poc[1],lo=rows.indexOf(poc),hi=lo;while(acc<vv*0.7&&(lo>0||hi<rows.length-1)){const d=lo>0?rows[lo-1][1]:-1,u=hi<rows.length-1?rows[hi+1][1]:-1;if(u>=d){hi++;acc+=u}else{lo--;acc+=d}}
 const em=S*m.vix/100*Math.sqrt(1/365);
 return {S,call:cw.K,put:pw.K,flip:pr.flip??S,net,vw,vwap:vw[vw.length-1],rows,poc:poc[0],vah:rows[hi][0],val:rows[lo][0],em,
  hi:Math.max(...m.bars.map(b=>b.h)),lo:Math.min(...m.bars.map(b=>b.l))}};
/* one live tick: called about once a second by pages */
MKT.tick=m=>{if(m.live)return;const b=m.bars[m.bars.length-1];if(!N.session().open)return;const C=m.C;
 if(Math.random()<1/45&&m.bars.length<390){m.bars.push({t:b.t+1,o:b.c,h:b.c,l:b.c,c:b.c,v:300})}
 const cur=m.bars[m.bars.length-1];cur.c+=gauss(Math.random)*C.vol*0.5;cur.h=Math.max(cur.h,cur.c);cur.l=Math.min(cur.l,cur.c);cur.v+=60+Math.random()*120;
 m.vix=Math.max(9,m.vix+gauss(Math.random)*0.015);m.macro.forEach(q=>q.v*=1+gauss(Math.random)*0.00012);m.macro[0].v=m.vix};
/* large option prints */
MKT.trade=(m,when=new Date())=>{const S=MKT.last(m),C=m.C,r=Math.random;const call=r()<0.52;const off=Math.round((gauss(r)*C.big*1.2)/C.step)*C.step;
 const K=Math.round(S/C.step)*C.step+off;const itm=call?K<S:K>S;const buy=r()<0.55;const size=Math.round((50+r()**3*2400)/10)*10;
 const T=MKT.T(),iv=MKT.iv(m,K,S);const intrinsic=Math.max(0,call?S-K:K-S);const prem=Math.max(0.05,intrinsic+S*iv*Math.sqrt(T)*0.4*Math.exp(-(((K-S)/(S*iv*Math.sqrt(T)*1.2+1e-9))**2)/2));
 const exp=r()<0.7?'0DTE':r()<0.6?'1DTE':'Weekly';const bull=(call&&buy)||(!call&&!buy);
 return {time:when,call,K,itm,buy,size,prem,notional:prem*size*100,exp,bull}};
MKT.tapeHTML=m=>{const S=MKT.last(m),ch=(S/m.prev-1)*100;const items=[[m.sym,S,ch]].concat(m.macro.map(q=>[q.s,q.v,(q.v/q.pv-1)*100]));
 const h=items.map(([s,v,c])=>`<span><b>${N.esc(s)}</b>${N.f2(v)}<em class="${c>=0?'up':'dn'}">${c>=0?'▲':'▼'} ${Math.abs(c).toFixed(2)}%</em></span>`).join('');return h+h};
/* ---- live server (Interactive Brokers) ----
   When the site is served by server/app.py, /api/state answers and the pages use real data.
   Anywhere else (for example the claude.ai preview) it fails and the labelled simulation runs. */
const fromServer=(j,into)=>{const m=into||{};Object.assign(m,{sym:j.sym,C:j.C,bars:j.bars,prev:j.prev||j.bars[0]?.o||0,oi:j.oi,vix:j.vix,vixPrev:j.vixPrev,
 macro:j.macro.filter(q=>q.s!==j.sym),tYears:j.tYears,expiry:j.expiry,live:true,delayed:!!j.delayed,delayMin:j.delayMin||0,
 trades:(j.trades||[]).map(t=>Object.assign({},t,{time:new Date(t.time)}))});return m};
const withTimeout=(p,ms)=>Promise.race([p,new Promise((_,r)=>setTimeout(()=>r(new Error('timeout')),ms))]);
MKT.live=false;MKT.liveSyms=[];MKT.server=false;
/* reload only when nobody is typing, so a form is never wiped */
const busy=()=>[...document.querySelectorAll('input,textarea')].some(e=>e===document.activeElement||(!/checkbox|radio|range|hidden|submit|button/.test(e.type)&&e.value!==e.defaultValue));
MKT.safeReload=()=>{if(busy())return setTimeout(MKT.safeReload,60000);location.reload()};
/* one self-healing WebSocket per live symbol: reconnects on close or silence */
const sockets={};
function openWS(sym){const s=sockets[sym]||(sockets[sym]={tries:0,last:Date.now(),ws:null});
 try{const ws=new WebSocket(new URL('ws',location.href).href.replace(/^http/,'ws'));s.ws=ws;
  ws.onopen=()=>{s.tries=0;s.last=Date.now();ws.send(JSON.stringify({sym}))};
  ws.onmessage=e=>{s.last=Date.now();try{const d=JSON.parse(e.data);if(d.bars&&d.bars.length)fromServer(d,cache[sym])}catch(_){}};
  ws.onclose=()=>{if(s.ws!==ws)return;s.ws=null;setTimeout(()=>openWS(sym),Math.min(10000,1000*2**s.tries++))};
 }catch(e){setTimeout(()=>openWS(sym),10000)}}
setInterval(()=>{for(const [sym,s] of Object.entries(sockets)){if(s.ws&&s.ws.readyState===1&&Date.now()-s.last>15000)s.ws.close()}},5000);
document.addEventListener('visibilitychange',()=>{if(document.hidden)return;for(const [sym,s] of Object.entries(sockets)){if(!s.ws||Date.now()-s.last>5000){s.ws&&s.ws.close();if(!s.ws)openWS(sym)}}});
async function status(){const st=await withTimeout(fetch('api/status',{credentials:'same-origin',cache:'no-store'}),2500);if(!st.ok)return null;return st.json()}
MKT.ready=(async()=>{
 if(!/^https?:$/.test(location.protocol))return;
 try{
  const s=await status();if(!s)return;MKT.server=true;if(!s.access)return;
  for(const sym of s.symbols||[]){const r=await withTimeout(fetch('api/state?sym='+sym,{credentials:'same-origin',cache:'no-store'}),4000);
   if(!r.ok)continue;const j=await r.json();if(j.waiting||!j.bars||!j.bars.length){MKT.waiting=j.delayMin||true;continue}
   cache[sym]=fromServer(j);MKT.liveSyms.push(sym);openWS(sym)}
  if(MKT.liveSyms.length){MKT.live=true;document.documentElement.classList.add('live');
   const m=cache[MKT.liveSyms[0]];if(m.delayed){const b=document.createElement('div');b.className='delaybar';b.innerHTML=N.L(`عرض متأخر ${m.delayMin} دقيقة. اشترك للبيانات اللحظية.`,`Delayed ${m.delayMin} minutes. Subscribe for real-time data.`);document.getElementById('hdr')?.after(b)}}
 }catch(e){}
})().then(()=>{
 /* keep watching the server: live data arriving, symbols changing after a source switch */
 if(MKT.server)setInterval(async()=>{try{const s=await status();if(!s||!s.access)return;
   const now=(s.symbols||[]).filter(x=>s.updated&&s.updated[x]).sort().join();
   if(!MKT.live&&now)MKT.safeReload();                                   // the feed came up after this page opened
   else if(MKT.live&&now&&now!==MKT.liveSyms.slice().sort().join())MKT.safeReload();  // a different source, different symbols
  }catch(e){}},15000);
 /* a new trading day: start fresh */
 const day0=N.nyParts().date;setInterval(()=>{if(N.nyParts().date!==day0)MKT.safeReload()},60000);
 if(MKT.live)return;
 const b=document.createElement('div');b.className='demobar';document.getElementById('hdr')?.after(b);
 const txt=()=>{b.innerHTML=N.L('عرض تجريبي: الأسعار مُحاكاة وليست بيانات سوق حقيقية.','Demo preview: prices are simulated, not real market data.')+(N.session().open?'':' '+N.L('السوق مغلق، والأرقام مجمّدة عند إغلاق آخر جلسة.','The market is closed; numbers are frozen at the last session close.'))};
 txt();setInterval(txt,30000);document.addEventListener('langchange',txt)});
MKT.ttime=t=>{const hh=9+Math.floor((30+t)/60),mm=(30+t)%60;return `${hh}:${String(mm).padStart(2,'0')}`};
})();
