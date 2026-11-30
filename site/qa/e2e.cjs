// Each invocation resets only qa_student through the private CLI; no public reset API.
const assert=require('node:assert/strict');
const fs=require('node:fs');const path=require('node:path');const {execFileSync}=require('node:child_process');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');const {executablePath}=require('./browser.cjs');
const root=path.resolve(__dirname,'..');const fixturePath=path.join(root,'qa/e2e-fixture.json');
if(process.env.QA_LOCAL==='1'){
 execFileSync(process.env.QA_PYTHON||path.join(root,'.venv/bin/python'),['-m','app.cli','reset-demo','--fixture-file',fixturePath],{cwd:path.resolve(root,'..'),stdio:'inherit'});
}else{
 execFileSync('docker',['compose','exec','-T','site','python','-m','app.cli','reset-demo','--credentials-file','/data/.local-test-credentials','--fixture-file','/data/.qa-e2e-fixture.json'],{cwd:path.resolve(root,'..'),stdio:'inherit'});
 execFileSync('docker',['compose','cp','site:/data/.qa-e2e-fixture.json',fixturePath],{cwd:path.resolve(root,'..'),stdio:'inherit'});
}
const fixture=JSON.parse(fs.readFileSync(fixturePath,'utf8'));
const credentials=fs.readFileSync(path.join(root,'.local-test-credentials'),'utf8');
const passwords={tutor:credentials.match(/tutor: qa_tutor\npassword: (.+)/)?.[1],student:credentials.match(/student: qa_student\npassword: (.+)/)?.[1]};
assert.ok(passwords.student&&passwords.tutor,'Create demo credentials first');
const base=process.env.BASE_URL||'http://localhost:8410';const screenshots=[];const scrollChecks=[];
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:executablePath(),args:['--disable-gpu']});
 try{
 const context=await browser.newContext({viewport:{width:390,height:900}});const page=await context.newPage();const failures=[];
 page.on('pageerror',error=>failures.push(error.message));
 async function login(role){await page.goto(base+'/login');await page.locator('[name="login"]').fill('qa_'+role);await page.locator('[name="password"]').fill(passwords[role]);await Promise.all([page.waitForURL(url=>!url.pathname.includes('login')),page.getByRole('button',{name:'Войти',exact:true}).click()])}
 async function logout(){await Promise.all([page.waitForURL('**/login'),page.locator('form[action="/logout"] button:visible').click()])}
 async function shot(name){for(const width of [390,1280]){await page.setViewportSize({width,height:900});const file=`live-${name}-${width}.png`;if(name==='table-task')await page.locator('.exercise-table').first().evaluate(el=>{el.closest('.task').scrollIntoView({block:'start',behavior:'instant'});window.scrollBy({top:-90,behavior:'instant'});el.closest('.table-scroll').scrollLeft=0});await page.locator('img').evaluateAll(async images=>Promise.all(images.map(img=>{img.loading='eager';return img.decode().catch(()=>{})})));await page.evaluate(async()=>{await document.fonts.ready;await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))});if(['theory','table-task','paper-theory'].includes(name)&&width===390){fs.mkdirSync(path.join(root,'qa/previews'),{recursive:true});fs.writeFileSync(path.join(root,'qa/previews','v3-'+name+'.html'),(await page.content()).replace('<head>','<head><base href="http://localhost:8410">'))}await page.screenshot({path:path.join(root,'qa/screenshots',file),fullPage:['scheduled-reviews','theory','paper-theory'].includes(name)});screenshots.push(file);assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),`overflow ${name} ${width}`)}await page.setViewportSize({width:390,height:900})}
 async function warmup(day){
  await page.goto(base+'/day/'+day.id);await shot(day===fixture.site?'warmup':'paper-warmup');
  for(const task of day.warmups){
   await page.locator('#trainer-start').click();
   if(task.table){
    for(const item of task.items)await page.locator(`[data-item="${item.id}"]`).fill(item===task.items[0]?'0':item.expected[0]);
    await page.locator('#table-check').click();
    await page.waitForFunction(id=>[...document.querySelectorAll('[data-item]')].filter(x=>x.dataset.item!==id).every(x=>x.disabled),task.items[0].id);
    await page.locator(`[data-item="${task.items[0].id}"]`).fill(task.items[0].expected[0]);await page.locator('#table-check').click();
   }else{
    for(const item of task.items){await page.locator('#trainer-input').fill(item.expected[0]);await page.locator('#trainer-answer button').click();await page.waitForFunction(id=>JSON.parse(document.getElementById('trainer-items').textContent).findIndex(x=>x.id===id)<Number((document.getElementById('trainer-counter').textContent||'0').split('/')[0])-1||!document.getElementById('trainer-result').hidden,item.id)}
   }
   await page.locator('#trainer-result').waitFor({state:'visible'});
   await page.locator('#trainer-result a').click();
  }
  await page.locator('[data-lesson-step="mode"]').waitFor();
 }
 async function answer(item,values){const form=page.locator(`[id="${item.id}"] .answer-form`);for(const [n,value]of values.entries())await page.locator(`[id="${item.id}"] [name="value"]`).nth(n).fill(value);await form.evaluate(el=>el.addEventListener('submit',()=>el.dataset.before=String(scrollY),{once:true}));await form.getByRole('button').click();await page.waitForFunction(id=>document.getElementById(id)?.querySelector('.answer-form')?.dataset.done==='true',item.id);const check=await form.evaluate(el=>({before:Number(el.dataset.before),after:scrollY}));assert.ok(Math.abs(check.before-check.after)<=1,JSON.stringify(check));scrollChecks.push(check)}
 async function submit(reflection){await page.locator('.feeling-options label').filter({hasText:'Нормально'}).click();await page.locator('[name="reflection"]').fill(reflection);await page.locator('[name="minutes"]').fill('45');await Promise.all([page.waitForURL('**/today'),page.getByRole('button',{name:'Сдать день',exact:true}).click()])}
 await login('student');await shot('today');await warmup(fixture.site);await shot('mode');
 await page.locator('button[name="mode"][value="site"]').click();
 const site=fixture.site;let answered=false;
 for(let block=0;block<site.sections.length;block++){
  await page.locator('[data-lesson-step="lesson"]').waitFor();
  assert.equal(await page.locator('.lesson-section').count(),1);
  if(await page.locator(`[id="${site.item.id}"]`).count()){
   const fields=page.locator(`[id="${site.item.id}"] .answer-form [name="value"]`);
   for(const [n,value]of site.item.expected.entries())await fields.nth(n).fill(value);
   await page.getByRole('link',{name:'сменить режим',exact:true}).click();await page.locator('button[name="mode"][value="paper"]').click();
   await page.getByRole('link',{name:'сменить режим',exact:true}).click();await page.locator('button[name="mode"][value="site"]').click();
   await page.goto(`${base}/day/${site.id}?step=lesson&block=${block}`);
   for(const [n,value]of site.item.expected.entries())assert.equal(await fields.nth(n).inputValue(),value,'draft survives paper/site switch');
   await answer(site.item,site.item.expected);answered=true;
  }
  if(site.tableItem && await page.locator(`[id="${site.tableItem.id}"]`).count()){await answer(site.tableItem,site.tableItem.expected);await shot('table-task')}
  const theory=site.sections[block]==='Теория';await shot(theory?'theory':'site-block-'+block);await page.getByRole('link',{name:theory?'Прочитал, к заданиям':'Дальше',exact:true}).click();
 }
 assert.ok(answered);await page.locator('[data-lesson-step="submit"]').waitFor();await shot('site-submit');await submit('E2E: сайт, один блок за раз.');
 await warmup(fixture.paper);await page.locator('button[name="mode"][value="paper"]').click();await shot('paper');await page.getByText('Теория дня',{exact:true}).click();await shot('paper-theory');
 assert.equal(await page.locator('.answer-form').count(),0);
 await page.getByRole('link',{name:'Дальше — сдать день',exact:true}).click();assert.ok(await page.getByRole('button',{name:'Сдать день',exact:true}).isDisabled());await shot('paper-photo-required');
 await page.getByRole('link',{name:'Загрузить фото',exact:true}).click();
 const photos=page.locator('#paper-photos .photo-form');await photos.locator('input[type="file"]').setInputFiles(path.join(root,'qa/fixture-solution.jpg'));await Promise.all([page.waitForNavigation(),photos.getByRole('button',{name:'Загрузить фото',exact:true}).click()]);
 assert.equal(await page.locator('#paper-photos .photo-gallery img').count(),1);await shot('paper-photos');await page.getByRole('link',{name:'Дальше — сдать день',exact:true}).click();await submit('E2E: бумага, прошу проверить.');await logout();
 await login('tutor');await shot('pending-paper');const paper=fixture.paper;await page.locator(`#pending-paper a[href$="/day/${paper.id}"]`).click();
 const gallery=page.locator('#day-photos');await gallery.waitFor();assert.equal(await gallery.locator('img').count(),1);await gallery.locator('a').click();await page.getByRole('button',{name:'Повернуть ↻',exact:true}).click();assert.match(await page.locator('#photo-large').getAttribute('style'),/90deg/);await shot('photo-viewer');await page.getByRole('button',{name:'Закрыть',exact:true}).click();
 for(const [n,task]of paper.paperTasks.entries()){
  const form=page.locator(`[id="${task.id}"] .paper-mark-form`);await form.locator('[name="comment"]').fill(n===0?'E2E: проверь обратным действием.':'E2E: проверено.');await Promise.all([page.waitForNavigation(),form.locator(`button[value="${n===0?'wrong':'correct'}"]`).click()]);
 }
 await shot('paper-reviewed');await page.goto(`${base}/tutor/student/${fixture.student_id}`);assert.match(await page.locator('#progress').innerText(),/Бумага, проверка репетитора/);
 await page.goto(base+'/tutor');assert.equal(await page.locator(`#pending-paper a[href$="/day/${paper.id}"]`).count(),0);await logout();
 await login('student');await page.goto(base+'/day/'+paper.id);assert.match(await page.locator('.paper-feedback').innerText(),/проверь обратным действием/);await shot('paper-feedback');
 await page.goto(base+'/reviews');
 for(const id of paper.paperTasks[0].items)assert.equal(await page.locator(`[data-review-item="${id}"]`).count(),1,'wrong paper item is scheduled for the student');
 for(const task of paper.paperTasks.slice(1))for(const id of task.items)assert.equal(await page.locator(`[data-review-item="${id}"]`).count(),0,'correct paper item is not scheduled');
 assert.equal(await page.locator('#upcoming-reviews .answer-form').count(),0,'future reviews open on their due date');await shot('scheduled-reviews');
 assert.deepEqual(failures,[]);fs.writeFileSync(path.join(root,'qa/e2e-result.json'),JSON.stringify({passed:true,resetDemo:true,days:[site.id,paper.id],checked:['student scheduled reviews','warmup','mode','one block per screen','online answer scroll','site submit','paper photo required','upload','paper submit','pending list','photo rotate','paper marks','accuracy source','student feedback'],screenshots,scrollChecks},null,2));console.log('E2E passed');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1});
