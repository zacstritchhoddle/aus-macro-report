{
const PHONE=typeof matchMedia==='function'?matchMedia('(max-width:519.98px)'):{matches:false};
const touch=e=>e.pointerType==='touch'||e.pointerType==='pen';
const on=(t,f,o)=>{if(typeof addEventListener==='function')addEventListener(t,f,o);};
// Chart readouts. Mouse: follows the pointer, as before. Touch and pen: tap or drag sideways across a chart;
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
function atPointer(e,svg,el,src){fill(el.dataset.tip,src);tip.style.opacity=1;
 const x=Math.min(e.clientX+14,innerWidth-tip.offsetWidth-8);tip.style.left=Math.max(8,x)+'px';tip.style.top=Math.max(8,e.clientY-tip.offsetHeight-10)+'px';mark(svg,el);}
function pinned(svg,el,src){fill(el.dataset.tip,src);tip.style.opacity=1;
 const r=svg.getBoundingClientRect(),vb=svg.viewBox.baseVal,er=el.getBoundingClientRect();
 const cx=el.dataset.x?r.left+(+el.dataset.x)*r.width/vb.width:er.left+er.width/2;
 const w=tip.offsetWidth,h=tip.offsetHeight;
 tip.style.left=Math.max(8,Math.min(cx-w/2,innerWidth-w-8))+'px';
 tip.style.top=Math.max(8,r.top-h-6)+'px';mark(svg,el);}
document.querySelectorAll('svg.chart').forEach(svg=>{
 const fig=svg.closest('figure');const src=fig?fig.dataset.src:'';
 svg.querySelectorAll('[data-tip]').forEach(el=>{
  el.addEventListener('pointermove',e=>{if(!touch(e))atPointer(e,svg,el,src);});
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
 const r=b.getBoundingClientRect(),w=p.offsetWidth,h=p.offsetHeight,vw=document.documentElement.clientWidth;
 const x=Math.max(12,Math.min(r.left,vw-w-12));let y=r.bottom+8,shift=0;
 if(y+h>innerHeight-12){if(r.top-h-8>=12)y=r.top-h-8;else shift=Math.min(y+h-(innerHeight-12),r.top-12);}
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
// keep an open pop up in place when the phone rotates or the window is resized
on('resize',()=>{const p=NATIVE?document.querySelector('.gpop:popover-open'):openPop;if(p&&p._from)place(p._from,p);});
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
function show(p){panels.forEach(function(x){x.hidden=x!==p});
 links.forEach(function(a){if(a.getAttribute('href')!=='#'+p.id){a.removeAttribute('aria-current');return}
  a.setAttribute('aria-current','page');var l=a.offsetLeft-bar.offsetLeft,r=l+a.offsetWidth;
  if(l<bar.scrollLeft+20||r>bar.scrollLeft+bar.clientWidth-40)bar.scrollLeft=Math.max(0,l-(bar.clientWidth-a.offsetWidth)/2)});edges()}
function route(moved){var id=decodeURIComponent(location.hash.slice(1)),t=id?d.getElementById(id):null,p=t?panelOf(t):null;
 if(t&&!p)return;p=p||panels[0];show(p);
 if(moved&&!(t&&t!==p)){var h=p.querySelector('h2');if(h){h.setAttribute('tabindex','-1');h.focus({preventScroll:true})}}
 if(t&&t!==p){t.scrollIntoView();return}
 if(moved){var top=p.getBoundingClientRect().top+scrollY-nav.offsetHeight-16;if(scrollY>top)scrollTo(0,top)}}
d.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a[href^="#"]');if(!a||e.metaKey||e.ctrlKey||e.shiftKey)return;
 var t=d.getElementById(decodeURIComponent(a.getAttribute('href').slice(1)));if(!t||!t.classList.contains('panel'))return;
 e.preventDefault();if(location.hash!=='#'+t.id)history.pushState(null,'','#'+t.id);route(true)});
addEventListener('popstate',function(){route(true)});addEventListener('hashchange',function(){route(true)});
route(false)})();
