/* Nabd SPX: what economic releases and headlines usually mean for markets.
   EVENTS: [pattern, Arabic name, what it is (ar), what it is (en), effect if ABOVE forecast on [SPX, gold, dollar, oil]]
   (+1 up, -1 down, 0 little or unclear). These are typical first reactions, not certainties. */
(function(){
const EVENTS=[
 [/core\s*cpi|cpi.*core/i,'مؤشر أسعار المستهلك الأساسي','التضخم بدون الغذاء والطاقة، الأهم لقرار الفيدرالي.','Inflation excluding food and energy; the reading the Fed watches most.',[-1,-1,1,0]],
 [/\bcpi\b|consumer price/i,'مؤشر أسعار المستهلك (التضخم)','تغيّر أسعار سلة السلع والخدمات للمستهلك.','The change in prices consumers pay for goods and services.',[-1,-1,1,0]],
 [/core\s*pce|pce.*core/i,'نفقات الاستهلاك الشخصي الأساسية','مقياس التضخم المفضل لدى الفيدرالي.','The Fed\'s preferred inflation gauge.',[-1,-1,1,0]],
 [/\bpce\b|personal consumption/i,'مؤشر نفقات الاستهلاك الشخصي','تضخم إنفاق المستهلكين.','Inflation in consumer spending.',[-1,-1,1,0]],
 [/\bppi\b|producer price/i,'مؤشر أسعار المنتجين','أسعار الجملة، إشارة مبكرة للتضخم.','Wholesale prices; an early signal for inflation.',[-1,-1,1,0]],
 [/non.?farm|payrolls|\bnfp\b/i,'الوظائف غير الزراعية','عدد الوظائف الجديدة شهرياً، من أقوى محركات السوق.','New jobs added each month; one of the biggest market movers.',[1,-1,1,1]],
 [/adp/i,'تقرير ADP للتوظيف','تقدير القطاع الخاص للوظائف قبل التقرير الرسمي.','A private estimate of hiring ahead of the official report.',[1,-1,1,0]],
 [/unemployment rate/i,'معدل البطالة','نسبة الباحثين عن عمل من القوى العاملة.','The share of the labour force looking for work.',[-1,1,-1,-1]],
 [/jobless claims|initial claims|continuing claims/i,'طلبات إعانة البطالة','المتقدمون الجدد لإعانة البطالة أسبوعياً.','New weekly filings for unemployment benefits.',[-1,1,-1,-1]],
 [/jolts|job openings/i,'الوظائف الشاغرة (JOLTS)','عدد الوظائف المتاحة، يقيس قوة سوق العمل.','Open positions; a gauge of labour-market strength.',[1,-1,1,0]],
 [/average hourly earnings|wage/i,'متوسط الأجور بالساعة','نمو الأجور، يغذي التضخم.','Wage growth, which feeds inflation.',[-1,-1,1,0]],
 [/interest rate decision|fed funds|fomc rate|rate decision/i,'قرار الفائدة','قرار البنك المركزي بشأن سعر الفائدة.','The central bank\'s interest-rate decision.',[-1,-1,1,0]],
 [/fomc minutes|meeting minutes/i,'محضر اجتماع الفيدرالي','تفاصيل نقاشات الاجتماع الأخير.','Details of the last policy meeting.',[0,0,0,0]],
 [/press conference|speaks|speech|testif|remarks/i,'خطاب / مؤتمر صحفي','تصريحات قد تغيّر توقعات الفائدة.','Comments that can shift rate expectations.',[0,0,0,0]],
 [/beige book/i,'الكتاب البيج','تقرير الفيدرالي عن أوضاع الاقتصاد في المناطق.','The Fed\'s regional economic report.',[0,0,0,0]],
 [/gdp/i,'الناتج المحلي الإجمالي','نمو الاقتصاد ككل.','Growth of the whole economy.',[1,-1,1,1]],
 [/retail sales/i,'مبيعات التجزئة','إنفاق المستهلك، نحو ثلثي الاقتصاد.','Consumer spending, about two thirds of the economy.',[1,-1,1,1]],
 [/ism.*services|services pmi|non.?manufacturing/i,'مؤشر مديري المشتريات للخدمات','نشاط قطاع الخدمات؛ فوق 50 يعني توسعاً.','Service-sector activity; above 50 means expansion.',[1,-1,1,0]],
 [/ism.*manufactur|manufacturing pmi/i,'مؤشر مديري المشتريات الصناعي','نشاط المصانع؛ فوق 50 يعني توسعاً.','Factory activity; above 50 means expansion.',[1,-1,1,1]],
 [/empire state/i,'مؤشر نيويورك الصناعي','نشاط المصانع في نيويورك.','Factory activity in New York State.',[1,-1,1,0]],
 [/philadelphia|philly fed/i,'مؤشر فيلادلفيا الصناعي','نشاط المصانع في منطقة فيلادلفيا.','Factory activity in the Philadelphia region.',[1,-1,1,0]],
 [/industrial production/i,'الإنتاج الصناعي','إنتاج المصانع والمناجم والمرافق.','Output of factories, mines and utilities.',[1,0,1,1]],
 [/durable goods/i,'طلبيات السلع المعمرة','طلبات المعدات والسلع طويلة الأمد.','Orders for long-lasting goods and equipment.',[1,0,1,0]],
 [/consumer confidence/i,'ثقة المستهلك (كونفرنس بورد)','نظرة المستهلكين للاقتصاد.','How consumers see the economy.',[1,0,1,0]],
 [/sentiment|michigan/i,'ثقة المستهلك (ميشيغان)','نظرة المستهلكين وتوقعات التضخم.','Consumer outlook and inflation expectations.',[1,0,1,0]],
 [/housing starts|building permits/i,'بدايات الإسكان وتصاريح البناء','نشاط بناء المنازل الجديدة.','New home construction.',[1,0,1,0]],
 [/new home sales|existing home sales|pending home/i,'مبيعات المنازل','حركة سوق العقار السكني.','Activity in the housing market.',[1,0,1,0]],
 [/trade balance/i,'الميزان التجاري','الفرق بين الصادرات والواردات.','Exports minus imports.',[0,0,1,0]],
 [/crude oil inventor|eia crude|oil stocks/i,'مخزونات النفط الخام','تغيّر مخزون النفط الأسبوعي؛ ارتفاعه يضغط على النفط.','Weekly change in crude stocks; a build weighs on oil.',[0,0,0,-1]],
 [/natural gas storage/i,'مخزونات الغاز الطبيعي','تغيّر مخزون الغاز الأسبوعي.','Weekly change in gas storage.',[0,0,0,0]],
 [/rig count/i,'عدد منصات الحفر','منصات الحفر العاملة، مؤشر على الإنتاج المستقبلي.','Active drilling rigs; a pointer to future output.',[0,0,0,-1]]];

/* headline topics and direction words */
const TOPICS=[[/\bfed\b|fomc|powell|rate (cut|hike)|interest rate|central bank/i,'الفيدرالي','Fed'],[/inflation|\bcpi\b|\bpce\b|prices rose|price pressures/i,'التضخم','Inflation'],
 [/jobs|payroll|unemployment|jobless|hiring|layoff/i,'الوظائف','Jobs'],[/tariff|trade war|trade deal|export ban|sanction/i,'التجارة','Trade'],
 [/\boil\b|opec|crude|brent|wti/i,'النفط','Oil'],[/earnings|revenue|guidance|quarterly results|profit/i,'نتائج الشركات','Earnings'],
 [/treasury|yield|bond/i,'السندات','Bonds'],[/war|attack|missile|strike on|conflict|ceasefire/i,'جيوسياسي','Geopolitics'],
 [/s&p|nasdaq|dow|stocks|wall street|equities/i,'الأسهم','Stocks']];
const UP=/\b(rate cut|cuts rates|beats?|tops|surges?|soars?|rall(y|ies)|jumps?|gains?|rises?|climbs?|higher|record high|rebounds?|ceasefire|deal reached)\b/i;
const DOWN=/\b(rate hike|hikes rates|miss(es)?|plunges?|slumps?|tumbles?|falls?|drops?|sinks?|sell-?off|slides?|lower|eases?|cools?|escalat\w*|recession|default|attack|tariffs? (on|raised))\b/i;
/* where a rise is bad for stocks (inflation, unemployment, yields, oil), word direction is flipped */
const INV=/inflation|\bcpi\b|\bpce\b|price pressures|unemployment|jobless|yields?|oil prices?/i;
const ALWAYS_DOWN=/rate hike|hikes rates|recession|default|attack|escalat|tariffs? (on|raised)/i,ALWAYS_UP=/rate cut|cuts rates|ceasefire|deal reached|record high/i;

const N=window.N;
window.NEWSKB={
 match:name=>{const r=EVENTS.find(e=>e[0].test(name||''));return r?{ar:r[1],dar:r[2],den:r[3],fx:r[4],speech:/press conference|speaks|speech|testif|remarks/i.test(name)}:null},
 /* effect of a released number on each asset: +1 up, -1 down, 0 none */
 result:(fx,actual,forecast)=>{if(actual==null||forecast==null||actual===forecast)return null;const s=actual>forecast?1:-1;return fx.map(v=>v*s)},
 headline:(title,sentiment)=>{const topic=TOPICS.find(t=>t[0].test(title||''));let dir=0,m;
  if(sentiment==='POSITIVE')dir=1;else if(sentiment==='NEGATIVE')dir=-1;
  else if((m=(title||'').match(/\b(stocks|s&p 500|s&p|nasdaq|dow|wall street|equities|futures)\s+(\w+)/i))&&(UP.test(m[2])||DOWN.test(m[2])))dir=UP.test(m[2])?1:-1;
  else if(ALWAYS_DOWN.test(title)&&!ALWAYS_UP.test(title))dir=-1;else if(ALWAYS_UP.test(title)&&!ALWAYS_DOWN.test(title))dir=1;
  else{if(UP.test(title)&&!DOWN.test(title))dir=1;else if(DOWN.test(title)&&!UP.test(title))dir=-1;if(INV.test(title))dir=-dir}
  return {topic:topic?[topic[1],topic[2]]:null,dir}}
};
})();
