// Shuts the open definition, if there is one. Set by the definitions code and used by the section router below.
let closeDefinition=()=>{};
{
const PHONE=typeof matchMedia==='function'?matchMedia('(max-width:519.98px)'):{matches:false};
const touch=e=>e.pointerType==='touch'||e.pointerType==='pen';
const on=(t,f,o)=>{if(typeof addEventListener==='function')addEventListener(t,f,o);};
// Chart readouts. Mouse: follows the pointer. Touch and pen: tap or drag sideways across a chart;
// the readout is pinned above the chart (never under the finger) and stays until a tap elsewhere, a scroll or a view change.
const tip=document.getElementById('tip');
let owner=null,lit=null;
function fill(t,src){tip.textContent=t;if(src){const s=document.createElement('span');s.className='ts';s.textContent=src;tip.appendChild(s);}}
function mark(svg,el){
 const xh=svg.querySelector('.xh');
 if(xh&&el.dataset.x){xh.setAttribute('x1',el.dataset.x);xh.setAttribute('x2',el.dataset.x);xh.style.opacity=1;}
 if(lit){lit.classList.remove('on');lit=null;}
 if(el.dataset.i!==undefined){const b=svg.querySelector('.bar[data-i="'+el.dataset.i+'"]');if(b){b.classList.add('on');svg.classList.add('has-on');lit=b;}}
 owner=svg;}
function unmark(svg){const xh=svg.querySelector('.xh');if(xh)xh.style.opacity=0;svg.classList.remove('has-on');if(lit){lit.classList.remove('on');lit=null;}}
function hide(){tip.style.opacity=0;if(owner){unmark(owner);owner=null;}}
// No source here: it is listed under the section, and a long title would cover the chart being read
function atPointer(e,svg,el){fill(el.dataset.tip);tip.style.opacity=1;
 const w=tip.offsetWidth;let x=e.clientX+14;if(x+w>innerWidth-8)x=e.clientX-w-14;tip.style.left=Math.max(8,x)+'px';tip.style.top=Math.max(8,e.clientY-tip.offsetHeight-10)+'px';mark(svg,el);}
function pinned(svg,el,src){fill(el.dataset.tip,src);tip.style.opacity=1;
 const r=svg.getBoundingClientRect(),vb=svg.viewBox.baseVal,er=el.getBoundingClientRect();
 const cx=el.dataset.x?r.left+(+el.dataset.x)*r.width/vb.width:er.left+er.width/2;
 const w=tip.offsetWidth,h=tip.offsetHeight;
 tip.style.left=Math.max(8,Math.min(cx-w/2,innerWidth-w-8))+'px';
 tip.style.top=Math.max(8,r.top-h-6)+'px';mark(svg,el);}
document.querySelectorAll('svg.chart').forEach(svg=>{
 const fig=svg.closest('figure');const src=fig?fig.dataset.src:'';
 svg.querySelectorAll('[data-tip]').forEach(el=>{
  el.addEventListener('pointermove',e=>{if(!touch(e))atPointer(e,svg,el);});
  el.addEventListener('pointerleave',e=>{if(!touch(e))hide();});
  el.addEventListener('pointerdown',e=>{if(!touch(e))return;
   if(el.hasPointerCapture&&el.hasPointerCapture(e.pointerId))el.releasePointerCapture(e.pointerId);pinned(svg,el,src);});
  el.addEventListener('pointerenter',e=>{if(touch(e)&&e.buttons)pinned(svg,el,src);});
 });
 svg.addEventListener('pointercancel',()=>hide());
});
document.addEventListener('pointerdown',e=>{if(touch(e)&&owner&&!(e.target.closest&&e.target.closest('svg.chart [data-tip]')))hide();},true);
on('scroll',()=>{if(owner)hide();},{passive:true});
document.querySelectorAll('figure .seg').forEach(seg=>{
 const fig=seg.closest('figure');
 seg.querySelectorAll('button').forEach(b=>b.addEventListener('click',()=>{
  seg.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',x===b?'true':'false'));
  fig.querySelectorAll('.view').forEach(v=>{v.hidden=v.dataset.v!==b.dataset.v;});
  hide();
 }));
});
// Definitions: each term button opens its popover. Native popovers handle Esc and tapping outside.
// Browsers without the Popover API get the same behaviour from the fallback below.
// The pop up is placed in page coordinates under its term (above it when there is no room below), so it scrolls with the text.
const NATIVE=typeof HTMLElement!=='undefined'&&Object.prototype.hasOwnProperty.call(HTMLElement.prototype,'popover');
const terms=document.querySelectorAll('button.term');
let openPop=null;
function place(b,p){
 const nav=document.querySelector('nav.tabs'),top=nav?nav.offsetHeight+8:12; // the tab bar covers the top of the window
 const r=b.getBoundingClientRect();
 p.style.maxHeight=(innerHeight-top-r.height-20)+'px'; // so the term and its whole card fit below the tab bar
 const w=p.offsetWidth,h=p.offsetHeight,vw=document.documentElement.clientWidth;
 const x=Math.max(12,Math.min(r.left,vw-w-12));let y=r.bottom+8,shift=0;
 if(y+h>innerHeight-12){if(r.top-h-8>=top)y=r.top-h-8;else shift=Math.min(y+h-(innerHeight-12),r.top-top);}
 p.style.left=(x+scrollX)+'px';p.style.top=(y+scrollY)+'px';
 // with no room above or below, scroll just enough to show the whole definition and keep the term in view
 if(shift>0)scrollBy({top:shift,behavior:'instant'});}
function sync(p,open){terms.forEach(t=>{if(t.getAttribute('aria-controls')===p.id)t.setAttribute('aria-expanded',open?'true':'false');});}
function shut(p){p.classList.remove('open');sync(p,false);if(openPop===p)openPop=null;}
terms.forEach(b=>{
 const p=document.getElementById(b.getAttribute('aria-controls'));if(!p)return;
 if(NATIVE){
  b.addEventListener('click',()=>{p._from=b;});
  if(!p._wired){p._wired=true;p.addEventListener('toggle',e=>{const o=e.newState==='open';sync(p,o);if(o){hide();if(p._from)place(p._from,p);}});}
 }else{
  b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();
   const was=p.classList.contains('open');if(openPop&&openPop!==p)shut(openPop);
   if(was){shut(p);return;}p.classList.add('open');p._from=b;openPop=p;sync(p,true);hide();place(b,p);});
 }
});
if(!NATIVE){
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&openPop){const p=openPop;shut(p);if(p._from)p._from.focus();}});
 // the close button has popovertarget, which only native popovers act on; here it shuts the open definition
 document.addEventListener('click',e=>{if(!openPop)return;const c=e.target.closest&&e.target.closest('.gclose');
  if(c||!openPop.contains(e.target)){const p=openPop;shut(p);if(c&&p._from)p._from.focus();}});
}
const shown=()=>NATIVE?document.querySelector('.gpop:popover-open'):openPop;
closeDefinition=()=>{const p=shown();if(p)NATIVE?p.hidePopover():shut(p);};
// keep an open pop up in place when the phone rotates or the window is resized
on('resize',()=>{const p=shown();if(p&&p._from)place(p._from,p);});
    }
// Section pages. Without this script every section shows, one after another
(function(){var d=document,de=d.documentElement,nav=d.querySelector('nav.tabs');if(!nav||!('hidden' in de))return;
var bar=nav.querySelector('.tabsin'),mast=d.querySelector('.mast'),panels=[].slice.call(d.querySelectorAll('section.panel')),links=[].slice.call(nav.querySelectorAll('a'));
de.classList.add('tabbed');
var more=d.createElement('button');more.type='button';more.className='tabsmore';more.tabIndex=-1;more.setAttribute('aria-hidden','true');more.textContent='\u203a';nav.appendChild(more);
more.addEventListener('click',function(){bar.scrollBy({left:bar.clientWidth*0.7,behavior:'smooth'})});
function edges(){nav.classList.toggle('scrolled',bar.scrollLeft>2);nav.classList.toggle('atend',bar.scrollLeft+bar.clientWidth>=bar.scrollWidth-2)}
bar.addEventListener('scroll',edges,{passive:true});addEventListener('resize',edges);
function panelOf(el){while(el&&!(el.classList&&el.classList.contains('panel')))el=el.parentNode;return el}
// a link's or the address's fragment as an id; one that is not valid percent-encoding is taken as it is, so a mistyped
// address still opens the page
function idOf(h){try{return decodeURIComponent(h)}catch(e){return h}}
function show(p){panels.forEach(function(x){x.hidden=x!==p});
 links.forEach(function(a){if(a.getAttribute('href')!=='#'+p.id){a.removeAttribute('aria-current');return}
  a.setAttribute('aria-current','page');var l=a.offsetLeft-bar.offsetLeft,r=l+a.offsetWidth;
  if(l<bar.scrollLeft+20||r>bar.scrollLeft+bar.clientWidth-40)bar.scrollLeft=Math.max(0,l-(bar.clientWidth-a.offsetWidth)/2)});edges()}
function route(moved){closeDefinition();var id=idOf(location.hash.slice(1)),t=id?d.getElementById(id):null,p=t?panelOf(t):null;
 if(t&&!p){if(moved)return;t=null} // something outside the sections, such as a definition
 p=p||panels[0];show(p);
 if(moved&&!(t&&t!==p)){var h=p.querySelector('h2');if(h){h.setAttribute('tabindex','-1');h.focus({preventScroll:true})}}
 if(t&&t!==p){t.scrollIntoView();return}
 if(moved){var top=p.getBoundingClientRect().top+scrollY-nav.offsetHeight-16;if(scrollY>top)scrollTo(0,top)}}
d.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href^="#"]');if(!a||e.metaKey||e.ctrlKey||e.shiftKey)return;
 var t=d.getElementById(idOf(a.getAttribute('href').slice(1)));if(!t||!t.classList.contains('panel'))return;
 e.preventDefault();if(location.hash!=='#'+t.id)history.pushState(null,'','#'+t.id);route(true)});
addEventListener('popstate',function(){route(true)});addEventListener('hashchange',function(){route(true)});
route(false)})();
// Compare: the reader picks up to three indicators and sees them over time. Indicators in different units get
// separate charts that share the time axis, so no chart has two scales. Every value comes from the JSON the build
// writes from the same series as the rest of the page. Names are set with textContent, never as markup.
(function(){
var root=document.getElementById('cmp'),blob=document.getElementById('cmp-data');if(!root||!blob)return;
var D=JSON.parse(blob.textContent),S={},SRC=D.sources,NS='http://www.w3.org/2000/svg',MINUS='\u2212';
var MON=['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
var plot=root.querySelector('.cmp-plot'),read=root.querySelector('.cmp-read'),title=document.getElementById('cmp-t'),range=document.getElementById('cmp-r');
var places=[].slice.call(root.querySelectorAll('.cmp-choose')),drops=[].slice.call(root.querySelectorAll('.cmp-drop')),picked=[],years=5,width=0,state=null;
var phone=typeof matchMedia==='function'?matchMedia('(max-width:519.98px)'):{matches:false};
function next(p){if(p.indexOf('-Q')>0){var y=+p.slice(0,4),q=+p.slice(-1);return q===4?(y+1)+'-Q1':y+'-Q'+(q+1)}
 var y2=+p.slice(0,4),m=+p.slice(5);return m===12?(y2+1)+'-01':y2+'-'+(m<9?'0':'')+(m+1)}
function tOf(p){var y=+p.slice(0,4);return p.indexOf('-Q')>0?y+(3*p.slice(-1)-1.5)/12:y+(p.slice(5)-0.5)/12}
function full(p){return p.indexOf('-Q')>0?MON[p.slice(-1)*3-1]+' '+p.slice(0,4)+' quarter':MON[p.slice(5)-1]+' '+p.slice(0,4)}
// a period with the series' note on it, such as 'December 2026 (preliminary estimate)'
function fulln(s,p){return full(p)+(s.nt&&s.nt[p]?' ('+s.nt[p]+')':'')}
function short(p){return p.indexOf('-Q')>0?MON[p.slice(-1)*3-1]+' '+p.slice(0,4):MON[p.slice(5)-1]+' '+p.slice(0,4)}
function grp(n,d){var s=Math.abs(n).toFixed(d).split('.');s[0]=s[0].replace(/\B(?=(\d{3})+(?!\d))/g,',');return s.join('.')}
function sign(v,d){return v<0&&+Math.abs(v).toFixed(d)!==0?MINUS:''}
// as the report's own tables print a value (story.value), with a sign for negative amounts
function fmt(s,v){var a=Math.abs(v);
 if(s.u==='%')return sign(v,s.d)+grp(v,s.d)+'%';
 if(s.u==='$m')return sign(v,0)+(a>=1000?'$'+grp(a/1000,1)+' billion':'$'+grp(a,0)+' million');
 if(s.u==='persons')return a>=1e6?(a/1e6).toFixed(2)+' million':grp(a,0);
 if(s.u==='rate')return 'US$'+v.toFixed(2);
 return sign(v,s.d)+grp(v,s.d)}
// shorter, for axis ticks, with as many decimals as the gridline step needs
function dec(x){return (String(+x.toFixed(6)).split('.')[1]||'').length}
function brief(u,v,step){var a=Math.abs(v),m=v<0?MINUS:'';
 if(u==='$m'&&step>=100)return m+'$'+grp(a/1000,dec(step/1000))+'b';
 if(u==='$m')return m+'$'+grp(a,dec(step))+'m';
 if(u==='persons'&&step>=1e4)return grp(a/1e6,dec(step/1e6))+'m';
 return m+grp(a,dec(step))+(u==='%'?'%':'')}
// the label at the end of each line, at the precision of the report's own figures
function endLab(s,v){var a=Math.abs(v);
 if(s.u==='$m')return sign(v,0)+(a>=1000?'$'+grp(a/1000,1)+'b':'$'+grp(a,0)+'m');
 if(s.u==='persons')return a>=1e6?(a/1e6).toFixed(2)+'m':grp(a,0);
 if(s.u==='rate')return v.toFixed(2);
 return sign(v,s.d)+grp(v,s.d)+(s.u==='%'?'%':'')}
D.series.forEach(function(s){var p=s.s;s.pts=[];
 s.v.forEach(function(v){if(v!==null)s.pts.push({p:p,t:tOf(p),v:v});p=next(p)});S[s.k]=s});
// the picker: one topic at a time, or a search across all of them. picked[i] is the key of the indicator in place i,
// whose colour stays the same when another is taken off
var dlg=root.querySelector('.cmp-dlg'),list=root.querySelector('.cmp-list'),search=root.querySelector('.cmp-search'),
 topics=root.querySelector('.cmp-topics'),heading=root.querySelector('.cmp-dh'),count=root.querySelector('.cmp-count');
var coarse=typeof matchMedia==='function'&&matchMedia('(pointer:coarse)').matches,topic=null,place=0,tabs=[];
function make(tag,cls,text,parent){var e=document.createElement(tag);e.className=cls;if(text)e.textContent=text;if(tag==='button')e.type='button';if(parent)parent.appendChild(e);return e}
function words(t){return t.toLowerCase().replace(/[^a-z0-9$%]+/g,' ').trim().split(' ').filter(Boolean)}
D.series.forEach(function(s){s.words=words([s.n,s.f,s.o,s.t,s.x,s.b,SRC[s.src].p,SRC[s.src].t,SRC[s.src].h].join(' '))});
// every word typed must start a word that describes the indicator
function found(q){return D.series.filter(function(s){return q.every(function(w){return s.words.some(function(x){return x.indexOf(w)===0})})})}
function shut(){if(!dlg.open)return;if(dlg.close)dlg.close();else dlg.removeAttribute('open')}
function choose(k){picked[place]=k;shut();slots();draw()}
function option(s,text,parent){var b=make('button','cmp-opt',text,parent),at=picked.indexOf(s.k);b.dataset.k=s.k;
 if(at>=0){b.classList.add('s'+at);b.setAttribute('aria-pressed','true');if(at!==place){b.disabled=true;b.title='Already on the chart'}}
 b.addEventListener('click',function(){choose(s.k)})}
function fill(){var q=words(search.value),hits=q.length?found(q):D.series.filter(function(s){return s.t===topic});
 tabs.forEach(function(b){b.setAttribute('aria-pressed',!q.length&&b.textContent===topic?'true':'false')});
 list.textContent='';list.scrollTop=0;var last=null,rows=[],by={};
 hits.forEach(function(s){var id=s.t+'|'+s.f;if(!by[id]){by[id]=[];rows.push(by[id])}by[id].push(s)});
 rows.forEach(function(r){var s=r[0];if(q.length&&s.t!==last){make('div','cmp-sub',s.t,list);last=s.t}
  // a row with one version is one button; a search that narrows a row to one still says which it is
  if(D.series.filter(function(x){return x.t===s.t&&x.f===s.f}).length===1){option(s,s.f,list);return}
  var g=make('div','cmp-row2','',list);g.setAttribute('role','group');g.setAttribute('aria-label',s.f);
  if(r[0].o.indexOf('Over the')===0)r.sort(function(a,b){return a.o<b.o?1:-1}); // the year before the quarter, as in the report
  make('div','cmp-fam',s.f,g);var v=make('div','cmp-vers','',g);r.forEach(function(x){option(x,x.o,v)})});
 if(!hits.length)make('p','cmp-none','Nothing matches \u201c'+search.value.trim()+'\u201d. Try another word, or pick a topic.',list);
 count.textContent=q.length?hits.length+(hits.length===1?' indicator':' indicators'):''}
function open(i){place=i;var s=S[picked[i]];topic=s?s.t:topic||(S[picked.filter(Boolean)[0]]||{}).t;
 heading.textContent=s?'Change '+s.n:'Add an indicator';search.value='';fill();
 if(dlg.showModal)dlg.showModal();else dlg.setAttribute('open','');
 (coarse?heading:search).focus()} // on a touch screen, focusing the search would bring up the keyboard over the list
function slots(){var free=[0,1,2].filter(function(i){return !picked[i]})[0],n=picked.filter(Boolean).length;
 places.forEach(function(b,i){var s=S[picked[i]],box=b.parentNode;b.textContent='';if(box)box.hidden=!s&&i!==free;
  b.classList.toggle('add',!s);
  if(s){make('i','s'+i,'',b);make('span','',s.n,b);b.setAttribute('aria-label','Change '+s.n)}
  else{make('span','','+ Add an indicator',b);b.removeAttribute('aria-label')}
  drops[i].hidden=!s||n<2;if(s)drops[i].setAttribute('aria-label','Remove '+s.n)})}
D.topics.filter(function(t){return D.series.some(function(s){return s.t===t})}).forEach(function(t){var b=make('button','',t,topics);tabs.push(b);
 b.addEventListener('click',function(){topic=t;search.value='';fill()})});
places.forEach(function(b,i){picked[i]=D['default'][i]||null;b.addEventListener('click',function(){open(i)})});
drops.forEach(function(b,i){b.addEventListener('click',function(){picked[i]=null;slots();draw();places[picked.indexOf(null)].focus()})});
search.addEventListener('input',fill);
root.querySelector('.cmp-close').addEventListener('click',shut);
dlg.addEventListener('click',function(e){if(e.target===dlg)shut()});
addEventListener('popstate',shut);addEventListener('hashchange',shut); // or the back button leaves it over another section
slots();
[].forEach.call(root.querySelectorAll('.cmp-range button'),function(b){b.addEventListener('click',function(){
 years=+b.dataset.years;[].forEach.call(root.querySelectorAll('.cmp-range button'),function(x){x.setAttribute('aria-pressed',x===b?'true':'false')});draw()})});
function chosen(){var out=[];picked.forEach(function(k,i){if(S[k])out.push({s:S[k],c:i})});return out}
function nice(lo,hi){if(lo>hi){var x=lo;lo=hi;hi=x}var span=(hi-lo)||Math.abs(hi)||1,best=null;
 for(var e=-3;e<9;e++)[1,2,2.5,5].forEach(function(b){var st=b*Math.pow(10,e);if(span/st<=5&&(best===null||st<best))best=st});
 var a=[Math.floor(lo/best+1e-9)*best,Math.ceil(hi/best-1e-9)*best,best];if(a[0]===a[1]){a[0]-=best;a[1]+=best}return a}
// the width of a label at 14px, in the report's typeface: digits are 9.1px, and signs such as % and m wider
function wide(s){var w=0;String(s).split('').forEach(function(c){w+=/[%m]/.test(c)?14:/[.,]/.test(c)?5:9.2});return w}
function el(n,a,p){var x=document.createElementNS(NS,n);for(var k in a)x.setAttribute(k,a[k]);if(p)p.appendChild(x);return x}
function unitName(g,u,step){if(u==='%')return 'Per cent';if(u==='$m')return step>=100?'$ billion':'$ million';
 if(u==='persons')return step>=1e4?'Persons, million':'Persons';if(u==='rate')return 'US$ per A$';
 return 'Index'+(g.indexOf('=100')>0?', '+g.slice(6):'')}
// where the time axis is labelled, counting back from the latest: each 1 January, or on a span under two years, which may
// hold no 1 January, the periods of the indicator with the most figures
function timeMarks(picks,x0,x1,ph,pw,CW){var marks=[],most;
 if(x1-x0<2){picks.forEach(function(x){if(x.in.length>marks.length)marks=x.in});
  marks=marks.map(function(q){return {t:q.t,s:short(q.p)}});most=ph?3:5}
 else{for(var y=Math.ceil(x0);y<=Math.floor(x1);y++)marks.push({t:y,s:y});most=ph?4:6}
 var every=Math.max(1,x1-x0<2?Math.ceil((marks.length-1)/(most-1)):Math.ceil(marks.length/most));
 // further apart still where the chart is too narrow for that many
 if(marks.length>1){var gap=pw*(marks[marks.length-1].t-marks[0].t)/(marks.length-1)/(x1-x0),need=CW*String(marks[0].s).length+4;
  while(gap*every<need)every*=2}
 return marks.filter(function(m,i){return (marks.length-1-i)%every===0})}
function draw(){
 var picks=chosen();width=plot.clientWidth;if(!width||!picks.length)return;
 var last=Math.max.apply(null,picks.map(function(x){return x.s.pts[x.s.pts.length-1].t}));
 var first=Math.min.apply(null,picks.map(function(x){return x.s.pts[0].t}));
 var from=years?Math.max(first,last-years+1e-6):first;
 picks.forEach(function(x){x.in=x.s.pts.filter(function(q){return q.t>=from-1e-9})});
 // an indicator with no figure in the range shown is not drawn, but stays in the readout and the sources, saying so
 var all=picks;picks=picks.filter(function(x){return x.in.length});if(!picks.length)return;
 var x0=Math.min.apply(null,picks.map(function(x){return x.in[0].t})),x1=last;if(x1-x0<1/12){x0-=1/24;x1+=1/24}
 var gs=[],gi={};picks.forEach(function(x){if(!(x.s.g in gi)){gi[x.s.g]=gs.length;gs.push({g:x.s.g,u:x.s.u,lines:[]})}gs[gi[x.s.g]].lines.push(x)});
 var ph=phone.matches,H=gs.length>1?(ph?170:190):(ph?230:270),MT=10,MB=24,CW=8.8;
 var MR=14+Math.max.apply(null,picks.map(function(x){return wide(endLab(x.s,x.in[x.in.length-1].v))}));
 gs.forEach(function(g){var vs=[];g.lines.forEach(function(x){x.in.forEach(function(q){vs.push(q.v)})});
  g.ax=nice(Math.min.apply(null,vs),Math.max.apply(null,vs));g.ticks=[];
  for(var v=g.ax[0];v<=g.ax[1]+g.ax[2]/1e6;v+=g.ax[2])g.ticks.push(Math.round(v*1e6)/1e6);
  g.tl=g.ticks.map(function(v){return brief(g.u,v,g.ax[2])})});
 var ML=8+Math.max.apply(null,gs.map(function(g){return Math.max.apply(null,g.tl.map(wide))}));
 var pw=width-ML-MR,X=function(t){return ML+pw*(t-x0)/(x1-x0)};
 var marks=timeMarks(picks,x0,x1,ph,pw,CW);
 plot.textContent='';
 gs.forEach(function(g){
  var ph2=H-MT-MB,Y=function(v){return MT+ph2*(g.ax[1]-v)/(g.ax[1]-g.ax[0])};g.Y=Y;
  var wrap=document.createElement('div');wrap.className='cmp-panel';
  var head=document.createElement('div');head.className='cmp-unit';head.textContent=unitName(g.g,g.u,g.ax[2]);wrap.appendChild(head);
  var svg=el('svg',{viewBox:'0 0 '+width+' '+H,width:width,height:H,role:'img',class:'cmpsvg'},wrap);
  svg.setAttribute('aria-label',head.textContent+'. '+g.lines.map(function(x){var q=x.in[x.in.length-1];
   return x.s.n+', '+fmt(x.s,x.in[0].v)+' in '+full(x.in[0].p)+' and '+fmt(x.s,q.v)+' in '+fulln(x.s,q.p)}).join('. '));
  g.ticks.forEach(function(v,i){el('line',{class:'grid',x1:ML,x2:ML+pw,y1:Y(v),y2:Y(v)},svg);
   el('text',{class:'ytick',x:ML-6,y:Y(v)+4},svg).textContent=g.tl[i]});
  if(g.ax[0]<0&&g.ax[1]>0)el('line',{class:'axis',x1:ML,x2:ML+pw,y1:Y(0),y2:Y(0)},svg);
  marks.forEach(function(m){var x=X(m.t);el('line',{class:'xt',x1:x,x2:x,y1:MT+ph2,y2:MT+ph2+4},svg);
   el('text',{class:'xtick',x:Math.max(x,CW*String(m.s).length/2),y:H-6,'text-anchor':'middle'},svg).textContent=m.s});
  var ends=[];
  g.lines.forEach(function(x){var d='',prev=null;
   x.in.forEach(function(q){d+=(prev&&next(prev.p)===q.p?' L':'M')+X(q.t).toFixed(1)+','+Y(q.v).toFixed(1);prev=q});
   el('path',{class:'ln s'+x.c,d:d},svg);
   x.in.forEach(function(q,i){var a=x.in[i-1],b=x.in[i+1];  // a point with no neighbour on either side has no line to show it
    if(!(a&&next(a.p)===q.p)&&!(b&&next(q.p)===b.p))el('circle',{class:'dot s'+x.c,cx:X(q.t),cy:Y(q.v),r:2.5},svg)});
   var q=x.in[x.in.length-1];el('circle',{class:'dot s'+x.c,cx:X(q.t),cy:Y(q.v),r:3.5},svg);
   ends.push({y:Y(q.v),x:X(q.t),t:endLab(x.s,q.v)})});
  ends.sort(function(a,b){return a.y-b.y});for(var i=1;i<ends.length;i++)if(ends[i].y-ends[i-1].y<14)ends[i].y=ends[i-1].y+14;
  // pushed below the scale, a label would run into the dates under it, so the lowest stays on the last gridline
  for(var low=MT+ph2-4,j=ends.length-1;j>=0&&ends[j].y>low;j--,low-=14)ends[j].y=low;
  ends.forEach(function(e){el('text',{class:'endlab',x:ML+pw+8,y:e.y+4},svg).textContent=e.t});
  g.xh=el('line',{class:'xh',x1:0,x2:0,y1:MT,y2:MT+ph2},svg);g.marks=g.lines.map(function(x){return el('circle',{class:'mk s'+x.c,r:4.5,cx:-9,cy:-9},svg)});
  plot.appendChild(wrap)});
 var ts={};picks.forEach(function(x){x.in.forEach(function(q){ts[q.t.toFixed(4)]=q.t})});
 state={picks:all,gs:gs,X:X,x0:x0,x1:x1,ML:ML,pw:pw,targets:Object.keys(ts).map(function(k){return ts[k]}).sort(function(a,b){return a-b}),at:-1};
 title.textContent=picks.map(function(x){return x.s.n}).join(' vs ');
 range.textContent=short(picks.map(function(x){return x.in[0]}).sort(function(a,b){return a.t-b.t})[0].p)+' to '+
  short(picks.map(function(x){return x.in[x.in.length-1]}).sort(function(a,b){return b.t-a.t})[0].p);
 readout(-1);table(picks);sources(all)}
// the value of each indicator in the period that contains time T, or its latest value when T is -1
function at(x,T){if(!x.in.length)return null;if(T<0)return x.in[x.in.length-1];var half=x.s.s.indexOf('-Q')>0?1/8:1/24,best=null;
 x.in.forEach(function(q){if(Math.abs(q.t-T)<=half+1e-6&&(!best||Math.abs(q.t-T)<Math.abs(best.t-T)))best=q});return best}
function readout(i){if(!state)return;state.at=i;var T=i<0?-1:state.targets[i];read.textContent='';
 var cap=document.createElement('div');cap.className='cmp-cap';cap.textContent=i<0?'Latest':'At the date marked';read.appendChild(cap);
 state.picks.forEach(function(x){var q=at(x,T),row=document.createElement('div'),k=document.createElement('i'),b=document.createElement('b'),n=document.createElement('span');
  row.className='cmp-row';k.className='s'+x.c;b.textContent=q?fmt(x.s,q.v):x.in.length?'No figure':'No figure in this range';
  n.textContent=x.s.n+(q?', '+fulln(x.s,q.p):'');
  row.appendChild(k);row.appendChild(b);row.appendChild(n);read.appendChild(row)});
 state.gs.forEach(function(g){g.xh.style.opacity=i<0?0:1;if(i>=0){var x=state.X(T);g.xh.setAttribute('x1',x);g.xh.setAttribute('x2',x)}
  g.lines.forEach(function(x,j){var q=i<0?null:at(x,T),m=g.marks[j];
   if(q){m.setAttribute('cx',state.X(q.t));m.setAttribute('cy',g.Y(q.v));m.style.opacity=1}else m.style.opacity=0})})}
function nearest(clientX){var svg=plot.querySelector('svg');if(!svg||!state)return -1;var r=svg.getBoundingClientRect();
 var T=state.x0+(clientX-r.left-state.ML)/state.pw*(state.x1-state.x0),b=0;
 state.targets.forEach(function(t,i){if(Math.abs(t-T)<Math.abs(state.targets[b]-T))b=i});return b}
function table(picks){var box=root.querySelector('.cmp-tbl div'),rows={},keys=[];box.textContent='';
 picks.forEach(function(x,c){x.in.forEach(function(q){if(!rows[q.p]){rows[q.p]={t:q.t,v:{}};keys.push(q.p)}rows[q.p].v[c]=fmt(x.s,q.v)+(x.s.nt&&x.s.nt[q.p]?' ('+x.s.nt[q.p]+')':'')})});
 keys.sort(function(a,b){return rows[b].t-rows[a].t});
 var t=document.createElement('table'),hr=t.createTHead().insertRow(),tb=t.createTBody();
 ['Date'].concat(picks.map(function(x){return x.s.n})).forEach(function(h){var th=document.createElement('th');th.textContent=h;hr.appendChild(th)});
 keys.forEach(function(p){var tr=tb.insertRow();tr.insertCell().textContent=full(p);picks.forEach(function(x,c){tr.insertCell().textContent=rows[p].v[c]||''})});
 box.appendChild(t)}
function sources(picks){var box=root.querySelector('.cmp-src'),seen={};box.textContent='';
 picks.forEach(function(x){var p=document.createElement('p'),k=document.createElement('i');k.className='s'+x.c;p.appendChild(k);
  p.appendChild(document.createTextNode(x.s.n+': '+x.s.b+'. '));
  var a=document.createElement('a'),src=SRC[x.s.src];a.href=src.u;a.textContent=src.p+', '+src.t;p.appendChild(a);box.appendChild(p)})}
var touchHeld=false;
plot.addEventListener('pointermove',function(e){if(e.pointerType==='mouse'||touchHeld)readout(nearest(e.clientX))});
plot.addEventListener('pointerdown',function(e){if(e.pointerType!=='mouse'){touchHeld=true;readout(nearest(e.clientX))}});
plot.addEventListener('pointerup',function(){touchHeld=false});
plot.addEventListener('pointercancel',function(){touchHeld=false});
plot.addEventListener('pointerleave',function(e){if(e.pointerType==='mouse')readout(-1)});
document.addEventListener('pointerdown',function(e){if(state&&state.at>=0&&!plot.contains(e.target))readout(-1)});
plot.addEventListener('focus',function(){read.setAttribute('aria-live','polite')});
plot.addEventListener('blur',function(){read.setAttribute('aria-live','off')});read.setAttribute('aria-live','off');
plot.addEventListener('keydown',function(e){if(!state)return;var n=state.targets.length,i=state.at;
 if(e.key==='ArrowRight')i=i<0?n-1:Math.min(n-1,i+1);else if(e.key==='ArrowLeft')i=i<0?n-1:Math.max(0,i-1);
 else if(e.key==='Home')i=0;else if(e.key==='End')i=n-1;else if(e.key==='Escape')i=-1;else return;e.preventDefault();readout(i)});
if(typeof ResizeObserver==='function')new ResizeObserver(function(){if(plot.clientWidth&&plot.clientWidth!==width)draw()}).observe(plot);
else addEventListener('resize',draw);
// the section starts hidden behind its tab, so draw it once it is shown
addEventListener('hashchange',function(){setTimeout(draw)});addEventListener('popstate',function(){setTimeout(draw)});
document.addEventListener('click',function(e){if(e.target.closest&&e.target.closest('a[href="#compare"]'))setTimeout(draw)});
draw()})();
