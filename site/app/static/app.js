'use strict';
const csrf=document.querySelector('meta[name="csrf-token"]')?.content||'';
const answerControls=form=>[...form.elements].filter(el=>el.name==='value');
const toast=(message)=>{const el=document.getElementById('toast');el.textContent=message;el.hidden=false;clearTimeout(el._timer);el._timer=setTimeout(()=>el.hidden=true,5500)};
async function api(url,payload){const response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify(payload||{}),credentials:'same-origin'});let data;try{data=await response.json()}catch{throw new Error('Не удалось сохранить. Обнови страницу и проверь результат.')};if(!response.ok)throw new Error(typeof data.detail==='string'?data.detail:'Проверь заполненные поля');return data}
for(const el of document.querySelectorAll('[data-autosubmit]'))el.addEventListener('change',()=>el.form.submit());
for(const form of document.querySelectorAll('.answer-form')){
 if(form.dataset.done==='true')for(const input of answerControls(form))input.disabled=true;
 form.addEventListener('submit',async(event)=>{
  event.preventDefault();const button=form.querySelector('button');if(button.disabled)return;button.disabled=true;
  // Cancel a pending smooth focus scroll before the request yields to the browser.
  window.scrollTo({left:window.scrollX,top:window.scrollY,behavior:'instant'});
  const status=form.querySelector('.answer-status');const solution=form.querySelector('.solution');let position;
  try{const data=await api(form.dataset.endpoint,{values:answerControls(form).map(el=>el.value.trim())});
   position={left:window.scrollX,top:window.scrollY};
   const manual=data.correct===null;status.className='answer-status '+(data.correct===true||data.correct===1?'good':data.correct===false||data.correct===0?'bad':'');
   status.textContent=manual?'Сохранено · проверит репетитор':data.correct?'✓ Верно':data.done?'✗ Вернёмся к этому примеру':'✗ Попробуй ещё раз';
   if(data.solution){solution.textContent='Правильный ответ: '+data.solution;solution.hidden=false}
   if(data.done){form.dataset.done='true';button.textContent='Сохранено';for(const input of answerControls(form))input.disabled=true;if(data.due)status.textContent+=' · повтор '+data.due}
   else button.textContent='Попробовать ещё';
  }catch(error){position={left:window.scrollX,top:window.scrollY};status.textContent=error.message;status.className='answer-status bad'}finally{
   button.disabled=form.dataset.done==='true';status.tabIndex=-1;
   if(form.contains(document.activeElement)||document.activeElement===document.body){
    const next=form.dataset.done==='true'?status:answerControls(form).find(el=>!el.disabled);
    (next||status).focus({preventScroll:true});
   }
   // Feedback can resize the card and move the browser's scroll anchor.
   // Flush that layout before restoring the position captured at response time.
   form.getBoundingClientRect();window.scrollTo({...position,behavior:'instant'});
  }
 });
}
async function compress(file){
 if(!['image/jpeg','image/png','image/webp'].includes(file.type))throw new Error('Подходят JPEG, PNG и WebP');
 if(file.size>8*1024*1024)throw new Error('Фото больше 8 МБ. Выбери меньший файл.');
 const bitmap=await createImageBitmap(file,{imageOrientation:'from-image'});const ratio=Math.min(1,1600/Math.max(bitmap.width,bitmap.height));
 const canvas=document.createElement('canvas');canvas.width=Math.max(1,Math.round(bitmap.width*ratio));canvas.height=Math.max(1,Math.round(bitmap.height*ratio));const context=canvas.getContext('2d');context.fillStyle='#fff';context.fillRect(0,0,canvas.width,canvas.height);context.drawImage(bitmap,0,0,canvas.width,canvas.height);bitmap.close();
 const blob=await new Promise((resolve,reject)=>canvas.toBlob(b=>b?resolve(b):reject(new Error('Не удалось уменьшить фото')),'image/jpeg',.85));return blob;
}
for(const form of document.querySelectorAll('.photo-form'))form.addEventListener('submit',async(event)=>{
 event.preventDefault();const button=form.querySelector('button');const status=form.querySelector('.upload-status');button.disabled=true;
 try{const files=[...form.querySelector('input[type="file"]').files];if(!files.length||files.length>Number(form.dataset.limit||3))throw new Error('Выбери от 1 до '+(form.dataset.limit||3)+' фото');status.textContent='Уменьшаем и сохраняем фото…';const payload=new FormData();for(const [index,file]of files.entries())payload.append('photos',await compress(file),'solution-'+index+'.jpg');const response=await fetch(form.action,{method:'POST',headers:{'X-CSRF-Token':csrf},body:payload});const data=await response.json();if(!response.ok)throw new Error(data.detail||'Не удалось загрузить фото');sessionStorage.setItem('photo-saved','1');location.reload()}catch(error){status.textContent=error.message;button.disabled=false}
});
if(sessionStorage.getItem('photo-saved')){sessionStorage.removeItem('photo-saved');toast('Фото решения сохранены')}
const chat=document.getElementById('chat-form');
if(chat)chat.addEventListener('submit',async(event)=>{
 event.preventDefault();const input=document.getElementById('chat-input');const button=chat.querySelector('button');const status=document.getElementById('chat-status');const message=input.value.trim();if(!message)return;button.disabled=true;status.textContent='Думаю… это может занять до минуты';
 const append=(role,text)=>{const messages=document.getElementById('chat-messages');const bubble=document.createElement('div');bubble.className='chat-message '+role;const who=document.createElement('strong');who.textContent=role==='user'?'Ты':'Помощник';const p=document.createElement('p');p.textContent=text;bubble.append(who,p);messages.append(bubble);messages.scrollTop=messages.scrollHeight};
 try{const result=await api(chat.dataset.endpoint,{message});append('user',message);append('assistant',result.message);input.value='';status.textContent=''}catch(error){status.textContent=error.message}finally{button.disabled=false}
});
const trainer=document.getElementById('trainer');
if(trainer){
 const items=JSON.parse(document.getElementById('trainer-items').textContent);const states=JSON.parse(document.getElementById('trainer-states').textContent);const table=trainer.dataset.table==='true';const tid=trainer.dataset.taskId;let timerInterval=null;let current=null;let busy=false;
 const clock=(start)=>{const render=()=>{const sec=Math.max(0,Math.floor((Date.now()-Date.parse(start))/1000));document.getElementById('timer').textContent=String(Math.floor(sec/60)).padStart(2,'0')+':'+String(sec%60).padStart(2,'0')};render();timerInterval=setInterval(render,1000)};
 const status=document.getElementById('trainer-status');
 const setCurrent=()=>{current=items.find(i=>!states[i.id]?.done);if(!current){finish();return}document.getElementById('trainer-expression').textContent=current.text;document.getElementById('trainer-counter').textContent=(items.indexOf(current)+1)+' / '+items.length;const input=document.getElementById('trainer-input');input.value='';input.focus()};
 const updateCell=(el)=>{const st=states[el.dataset.item];if(st?.count){el.classList.toggle('correct',st.correct===1);el.classList.toggle('incorrect',st.correct===0);el.value=st.value?.[0]||'';el.disabled=!!st.done;el.title=st.solution?'Правильный ответ: '+st.solution:st.correct===0?'Есть ошибка. Исправь и проверь ещё раз.':''}};
 async function finish(){
  if(busy)return;busy=true;
  try{const result=await api('/api/trainer/'+tid+'/finish');clearInterval(timerInterval);document.getElementById('trainer-active').hidden=true;document.getElementById('trainer-result').hidden=false;document.getElementById('timer').textContent=String(Math.floor(result.seconds/60)).padStart(2,'0')+':'+String(result.seconds%60).padStart(2,'0');document.getElementById('result-stats').textContent=Math.floor(result.seconds/60)+' мин '+result.seconds%60+' сек · '+result.errors+' ошибок с первой попытки';const breakdown=document.getElementById('error-breakdown');breakdown.replaceChildren();for(const item of items){const st=states[item.id];if(st?.count>1||st?.correct===0){const p=document.createElement('p');p.textContent=item.text+' — '+(st.correct===1?'исправлено самостоятельно ✓':'правильный ответ: '+st.solution);breakdown.append(p)}}if(!breakdown.children.length)breakdown.textContent='Все примеры верны с первой попытки. Отлично!'}catch(error){status.textContent=error.message}finally{busy=false}
 }
 document.getElementById('trainer-start').addEventListener('click',async()=>{
  const button=document.getElementById('trainer-start');button.disabled=true;
  try{const run=await api('/api/trainer/'+tid+'/start');document.querySelector('.trainer-intro').hidden=true;document.getElementById('trainer-active').hidden=false;if(run.finished){await finish();return}clock(run.started);if(table){for(const el of trainer.querySelectorAll('[data-item]'))updateCell(el);const next=trainer.querySelector('[data-item]:not(:disabled)');if(next)next.focus();else finish()}else setCurrent()}catch(error){toast(error.message);button.disabled=false}
 });
 if(!table)document.getElementById('trainer-answer').addEventListener('submit',async(event)=>{
  event.preventDefault();if(busy||!current)return;busy=true;const button=event.currentTarget.querySelector('button');button.disabled=true;
  try{const result=await api('/api/item/'+current.id,{values:[document.getElementById('trainer-input').value.trim()]});states[current.id]=result;status.className=result.correct===1?'good':'bad';status.textContent=result.correct===1?'✓ Верно':result.done?'✗ Разберём в конце':'✗ Попробуй ещё раз';busy=false;if(result.done)setCurrent();else{document.getElementById('trainer-input').select();document.getElementById('trainer-input').focus()}}catch(error){status.textContent=error.message}finally{busy=false;button.disabled=false}
 });
 if(table){
  const inputs=[...trainer.querySelectorAll('[data-item]')];
  for(const [index,el]of inputs.entries())el.addEventListener('keydown',(event)=>{if(event.key==='Enter'){event.preventDefault();const next=inputs.slice(index+1).find(x=>!x.disabled);if(next)next.focus();else document.getElementById('table-check').focus()}});
  document.getElementById('table-check').addEventListener('click',async()=>{
   if(busy)return;const pending=inputs.filter(el=>!el.disabled);if(pending.some(el=>!el.value.trim())){toast('Сначала заполни все пустые клетки');pending.find(el=>!el.value.trim()).focus();return}busy=true;const button=document.getElementById('table-check');button.disabled=true;
   try{for(const el of pending){states[el.dataset.item]=await api('/api/item/'+el.dataset.item,{values:[el.value.trim()]});updateCell(el)}document.getElementById('trainer-counter').textContent=inputs.filter(el=>el.disabled).length+' / 64';const next=inputs.find(el=>!el.disabled);busy=false;if(next){status.textContent='Исправь отмеченные клетки. Осталась одна попытка.';next.focus();next.select();button.textContent='Проверить исправления'}else await finish()}catch(error){status.textContent=error.message}finally{busy=false;button.disabled=false}
  });
 }
}

// Keep unfinished input through block navigation and paper/site switches in this tab.
for(const form of document.querySelectorAll('.answer-form,[data-submission]')){
 const day=document.querySelector('[data-day-id]')?.dataset.dayId||'';
 const key='lesson-draft:'+document.body.dataset.userId+':'+day+':'+(form.dataset.endpoint||'submission');
 const controls=[...form.elements].filter(el=>el.matches('input:not([type="hidden"]),textarea,select'));
 try{const saved=JSON.parse(sessionStorage.getItem(key)||'null');if(saved&&form.dataset.done!=='true')controls.forEach((el,n)=>{if(saved[n]!==undefined){if(el.type==='radio')el.checked=saved[n];else el.value=saved[n]}})}catch{}
 const save=()=>{try{if(form.dataset.done==='true')sessionStorage.removeItem(key);else sessionStorage.setItem(key,JSON.stringify(controls.map(el=>el.type==='radio'?el.checked:el.value)))}catch{}};
 for(const control of controls){control.addEventListener('input',save);control.addEventListener('change',save)}window.addEventListener('pagehide',save);
}
document.getElementById('help-open')?.addEventListener('click',()=>{const path=document.getElementById('help-task').value;if(path)location.href=path;else toast('Сначала выбери номер задания')});
const viewer=document.getElementById('photo-viewer');let photoAngle=0;
for(const link of document.querySelectorAll('.photo-gallery a'))link.addEventListener('click',event=>{if(!viewer)return;event.preventDefault();const img=document.getElementById('photo-large');img.src=link.href;img.style.transform='';photoAngle=0;viewer.showModal()});
document.getElementById('photo-rotate')?.addEventListener('click',()=>{photoAngle=(photoAngle+90)%360;document.getElementById('photo-large').style.transform='rotate('+photoAngle+'deg)'});
document.getElementById('photo-close')?.addEventListener('click',()=>viewer.close());
