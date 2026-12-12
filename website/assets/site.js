/* Nabd SPX: shared header, footer, language, clocks and market calendar */
(function(){
const H=document.documentElement;
const N=window.N={};
N.L=(ar,en)=>`<span class="ar">${ar}</span><span class="en">${en}</span>`;
N.f2=n=>Number(n).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
N.f0=n=>Math.round(n).toLocaleString('en-US');
N.sg=(n,d=2)=>(n>=0?'+':'−')+Math.abs(n).toLocaleString('en-US',{minimumFractionDigits:d,maximumFractionDigits:d});
N.esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
N.lang=()=>H.lang;

/* language */
N.setLang=l=>{H.lang=l;H.dir=l==='ar'?'rtl':'ltr';H.classList.remove('l-ar','l-en');H.classList.add('l-'+l);try{localStorage.setItem('nabd-lang',l)}catch(e){}document.dispatchEvent(new Event('langchange'))};
let saved='ar';try{saved=localStorage.getItem('nabd-lang')||'ar'}catch(e){}
N.setLang(saved);

/* NYSE calendar: full closures and 1:00 pm ET early closes */
N.HOLIDAYS=[
 ['2026-01-01',0,'رأس السنة الميلادية',"New Year's Day"],['2026-01-19',0,'يوم مارتن لوثر كينغ','Martin Luther King Jr. Day'],['2026-02-16',0,'يوم الرؤساء',"Presidents' Day"],
 ['2026-04-03',0,'الجمعة العظيمة','Good Friday'],['2026-05-25',0,'يوم الذكرى','Memorial Day'],['2026-06-19',0,'يوم جونتينث','Juneteenth'],
 ['2026-07-03',0,'يوم الاستقلال (بديل)','Independence Day (observed)'],['2026-09-07',0,'عيد العمال','Labor Day'],['2026-11-26',0,'عيد الشكر','Thanksgiving Day'],
 ['2026-11-27',1,'إغلاق مبكر بعد عيد الشكر','Early close after Thanksgiving'],['2026-12-24',1,'إغلاق مبكر ليلة الميلاد','Early close, Christmas Eve'],['2026-12-25',0,'عيد الميلاد','Christmas Day'],
 ['2027-01-01',0,'رأس السنة الميلادية',"New Year's Day"],['2027-01-18',0,'يوم مارتن لوثر كينغ','Martin Luther King Jr. Day'],['2027-02-15',0,'يوم الرؤساء',"Presidents' Day"],
 ['2027-03-26',0,'الجمعة العظيمة','Good Friday'],['2027-05-31',0,'يوم الذكرى','Memorial Day'],['2027-06-18',0,'يوم جونتينث (بديل)','Juneteenth (observed)'],
 ['2027-07-05',0,'يوم الاستقلال (بديل)','Independence Day (observed)'],['2027-09-06',0,'عيد العمال','Labor Day'],['2027-11-25',0,'عيد الشكر','Thanksgiving Day'],
 ['2027-11-26',1,'إغلاق مبكر بعد عيد الشكر','Early close after Thanksgiving'],['2027-12-24',0,'عيد الميلاد (بديل)','Christmas Day (observed)']];

/* New York wall-clock parts for any instant */
N.nyParts=(d=new Date())=>{const p={};new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hour12:false,weekday:'short'}).formatToParts(d).forEach(x=>p[x.type]=x.value);
 return {date:`${p.year}-${p.month}-${p.day}`,h:+p.hour%24,m:+p.minute,s:+p.second,wd:p.weekday}};
N.session=(d=new Date())=>{const p=N.nyParts(d),hol=N.HOLIDAYS.find(x=>x[0]===p.date);const mins=p.h*60+p.m;const close=hol&&hol[1]?13*60:16*60;
 const weekend=p.wd==='Sat'||p.wd==='Sun';const full=hol&&!hol[1];
 const open=!weekend&&!full&&mins>=570&&mins<close;return {open,mins,close,hol,weekend,p}};
N.nyInstant=(date,hm)=>{const [h,mi]=hm.split(':').map(Number);let t=Date.UTC(+date.slice(0,4),+date.slice(5,7)-1,+date.slice(8,10),h+5,mi);for(let k=0;k<2;k++){const p=N.nyParts(new Date(t));const diff=(p.h*60+p.m)-(h*60+mi)+(p.date!==date?(p.date>date?1440:-1440):0);t-=diff*60000}return new Date(t)};
N.lastSession=()=>{const s=N.session();let d=new Date(s.p.date+'T12:00:00Z');if(s.open||(!s.weekend&&!(s.hol&&!s.hol[1])&&s.mins>=570))return s.p.date;
 for(let i=0;i<10;i++){d.setUTCDate(d.getUTCDate()-1);const k=d.toISOString().slice(0,10),wd=d.getUTCDay(),h=N.HOLIDAYS.find(x=>x[0]===k);if(wd&&wd<6&&!(h&&!h[1]))return k}return s.p.date};
N.clock=(tz,d=new Date())=>d.toLocaleTimeString('en-GB',{timeZone:tz,hour:'2-digit',minute:'2-digit',second:'2-digit'});

/* nav */
const NAV=[['index.html','الرئيسية','Home'],['dashboard.html','لوحة الرصد','Monitor'],['gamma.html','منحنى الجاما','Gamma curve'],['heatmap.html','الخريطة الحرارية','Heat map'],
 ['news.html','التقويم الاقتصادي','Calendar'],['holidays.html','إجازات السوق','Holidays'],['academy.html','الأكاديمية','Academy'],['contact.html','تواصل','Contact']];
const here=(location.pathname.split('/').pop()||'index.html');
const LOGO='<svg viewBox="0 0 40 40" aria-hidden="true"><rect width="40" height="40" rx="9" fill="#2f7fd8"/><path d="M5 23h8l3-9 5 15 4-12 2 6h8" fill="none" stroke="#fff" stroke-width="2.6" stroke-linejoin="round" stroke-linecap="round"/><circle cx="35" cy="23" r="2.4" fill="#ff5a63"/></svg>';
const brand=`<a class="logo" href="index.html">${LOGO}<span>${N.L('نبض','Nabd')} <span class="ltr">SPX</span></span></a>`;
const hdr=document.getElementById('hdr');
if(hdr){hdr.innerHTML=`<div class="wrap nav">${brand}
 <nav class="links" id="links" aria-label="Main">${NAV.map(([h,a,e])=>`<a href="${h}"${h===here?' aria-current="page"':''}>${N.L(a,e)}</a>`).join('')}</nav>
 <div class="hact"><span class="mkt" id="mkt"><i></i><span id="mktt"></span></span>
 <button class="ib" id="lang" aria-label="Language">${N.L('EN','عربي')}</button>
 <a class="btn signin" href="account.html">${N.L('دخول','Sign in')}</a>
 <a class="btn pri" href="account.html#join">${N.L('ابدأ مجاناً','Start free')}</a>
 <button class="ib menu" id="menu" aria-label="Menu" aria-expanded="false">☰</button></div></div>
 <div class="tape" aria-label="Market tape"><div class="row" id="tape"></div></div>`;
 document.getElementById('lang').onclick=()=>N.setLang(H.lang==='ar'?'en':'ar');
 const mb=document.getElementById('menu'),ln=document.getElementById('links');
 mb.onclick=()=>{const o=ln.classList.toggle('open');mb.setAttribute('aria-expanded',o);mb.textContent=o?'✕':'☰'};
 const tick=()=>{const s=N.session();const el=document.getElementById('mkt');el.classList.toggle('open',s.open);
  document.getElementById('mktt').innerHTML=(s.open?N.L('السوق مفتوح','Market open'):N.L('السوق مغلق','Market closed'))+` · <span class="ltr">NY ${N.clock('America/New_York').slice(0,5)}</span>`};
 tick();setInterval(tick,1000);
 if(/^https?:$/.test(location.protocol))fetch('api/me',{credentials:'same-origin'}).then(r=>r.ok?r.json():null).then(d=>{if(!d||!d.user)return;N.user=d.user;
  hdr.querySelectorAll('.hact a.btn').forEach(a=>a.remove());const w=document.createElement('span');w.className='hdr-user';
  w.innerHTML=`<span class="hu-name">${N.esc(d.user.name)} · ${N.esc(d.user.plan)}${d.user.admin?' · admin':''}</span>${d.user.admin?`<a class="ib hu-src" href="account.html#source" title="Market data source">${N.L('المصدر','Source')}</a>`:''}<button class="ib" id="logout">${N.L('خروج','Sign out')}</button>`;
  hdr.querySelector('.hact').insertBefore(w,document.getElementById('menu'));
  document.getElementById('logout').onclick=()=>fetch('api/logout',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:'{}'}).then(()=>location.href='account.html')}).catch(()=>{});
}
const ftr=document.getElementById('ftr');
if(ftr){const col=(t,items)=>`<div><h4>${t}</h4><ul>${items.map(([h,a,e])=>`<li><a href="${h}">${N.L(a,e)}</a></li>`).join('')}</ul></div>`;
 ftr.innerHTML=`<div class="wrap"><div class="fg"><div>${brand}<p class="mute" style="margin-top:12px">${N.L('منصة عربية لتحليل مؤشر S&amp;P 500 عبر الجاما وتدفّق الخيارات والسيولة.','An Arabic-first platform for reading the S&amp;P 500 through gamma, options flow and liquidity.')}</p></div>
 ${col(N.L('الأدوات','Tools'),NAV.slice(1,4))}${col(N.L('السوق','Market'),NAV.slice(4,6).concat([NAV[6]]))}${col(N.L('الحساب','Account'),[['account.html','الدخول وإنشاء حساب','Sign in and join'],['index.html#plans','الاشتراكات','Plans'],['contact.html','تواصل معنا','Contact us']])}</div>
 <p class="disc">${N.L('إخلاء مسؤولية: المحتوى لأغراض تعليمية واسترشادية فقط وليس توصية بالشراء أو البيع. تداول الخيارات والعقود الآجلة عالي المخاطر.','Disclaimer: content is for education and guidance only and is not a recommendation to buy or sell. Options and futures trading is high risk.')}<span class="simnote"> ${N.L('البيانات في هذا العرض مُحاكاة.','Data in this demo is simulated.')}</span> · © <span class="ltr">${new Date().getFullYear()}</span> Nabd SPX</p></div>`}
})();
