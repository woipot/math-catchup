
const contentLimit=987;
let errors=[];
function newPage(source, continuation) {
  const page=document.createElement('section'); page.className='page day-page'; page.dataset.day=source.dataset.day;
  const content=document.createElement('div'); content.className='page-content';
  content.innerHTML=source.querySelector(continuation?'template.continued':'template.first').innerHTML;
  page.append(content); document.body.append(page); return [page,content];
}
for (const source of document.querySelectorAll('.source-day')) {
  const units=[...source.querySelectorAll(':scope > .unit')];
  const min=Number(source.dataset.min||2), max=Number(source.dataset.max||3);
  // Measure each contiguous range in the real page; margins and headers included.
  const heights=new Map();
  function height(a,b,continued) {
    const key=a+':'+b+':'+continued;
    if(heights.has(key))return heights.get(key);
    const [p,c]=newPage(source,continued);
    for(const u of units.slice(a,b))c.append(u.cloneNode(true));
    const h=c.offsetHeight;p.remove();heights.set(key,h);return h;
  }
  let best=null;
  for(let count=min;count<=max&&!best;count++) {
    function search(a,left,cuts,hs) {
      if(left===0) {
        if(a!==units.length)return;
        const score=Math.max(...hs)-Math.min(...hs);
        if(!best||score<best.score)best={cuts,score};return;
      }
      for(let b=a+1;b<=units.length-left+1;b++) {
        const h=height(a,b,a>0);if(h>contentLimit)break;
        search(b,left-1,[...cuts,b],[...hs,h]);
      }
    }
    search(0,count,[],[]);
  }
  let count=0;
  if(!best) {errors.push('Cannot fit whole tasks: day '+source.dataset.day);best={cuts:[units.length]};}
  let start=0;
  for(const end of best.cuts) {
    const [p,c]=newPage(source,count>0);count++;
    for(const u of units.slice(start,end))c.append(u);start=end;
  }
  if (count<Number(source.dataset.min||2) || count>Number(source.dataset.max||3)) errors.push('Day '+source.dataset.day+' has '+count+' pages');
}
const sourceAnswers=document.querySelector('.source-answers');
if (sourceAnswers) {
  let content;
  const units=[];
  for (const day of [...sourceAnswers.children]) {
    let pending='';
    for (const child of [...day.children]) {
      if (child.matches('h2,.answer-bonus')) { pending+=child.outerHTML; continue; }
      const unit=document.createElement('div');unit.className='unit';unit.innerHTML=pending;pending='';unit.append(child);units.push(unit);
    }
  }
  for (const unit of units) {
    if (!content) { const p=document.createElement('section'); p.className='page answers new-answers'; content=document.createElement('div');content.className='page-content';p.append(content);document.body.append(p); }
    content.append(unit);
    if (content.offsetHeight>contentLimit) { unit.remove(); content=null; const p=document.createElement('section'); p.className='page answers new-answers';content=document.createElement('div');content.className='page-content';p.append(content);content.append(unit);document.body.append(p); }
  }
  sourceAnswers.remove();
}
document.querySelectorAll('.source-day').forEach(x=>x.remove());
const pages=[...document.querySelectorAll('.page')];
const report=[];
pages.forEach((page,i)=>{
  const content=page.querySelector('.page-content');
  const footer=document.createElement('footer');footer.className='footer';
  footer.innerHTML='<span>Декабрь · Неделя 1'+(page.dataset.day?' · День '+page.dataset.day:'')+'</span><span>'+String(i+1).padStart(2,'0')+' / '+String(pages.length).padStart(2,'0')+'</span>';page.append(footer);
  const pr=page.getBoundingClientRect(),fr=footer.getBoundingClientRect(),cr=content.getBoundingClientRect();
  if(cr.bottom>fr.top-5) errors.push('Footer overlap on page '+(i+1));
  for(const e of page.querySelectorAll('.item,.rule,.example,.answer-row,.tutor,svg,table')) {
    const r=e.getBoundingClientRect();
    if (r.left<pr.left-1 || r.right>pr.right+1 || r.bottom>fr.top) errors.push('Element outside content on page '+(i+1)+': '+e.className);
    if (e.clientWidth && e.scrollWidth>e.clientWidth+2) errors.push('Horizontal text overflow on page '+(i+1)+': '+e.className);
  }
  if(i>0 && cr.height<260) errors.push('Nearly empty page '+(i+1));
  report.push({page:i+1,day:page.dataset.day||null,height:Math.round(cr.height),tasks:[...page.querySelectorAll('[data-task]')].map(x=>Number(x.dataset.task)),units:[...page.querySelectorAll('.unit')].map(x=>({task:x.querySelector('[data-task]')?.dataset.task,height:Math.round(x.getBoundingClientRect().height)}))});
});
document.getElementById('layout-report').textContent=JSON.stringify({pages:report,errors});
document.documentElement.dataset.ready='true';
