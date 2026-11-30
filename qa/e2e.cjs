// Requires a running app with `python -m app.cli create-demo` in a fresh local volume.
const assert=require('node:assert/strict');const fs=require('node:fs');const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const {executablePath}=require('./browser.cjs');
const root=path.resolve(__dirname,'..');const text=fs.readFileSync(path.join(root,'.local-test-credentials'),'utf8');
const tutorPassword=text.match(/tutor: qa_tutor\npassword: (.+)/)?.[1];const studentPassword=text.match(/student: qa_student\npassword: (.+)/)?.[1];
if(!tutorPassword||!studentPassword)throw new Error('Create local demo credentials first');
const base=process.env.BASE_URL||'http://localhost:8410';const day='2026-12-w1-d1';
const scrollChecks=[];
(async()=>{const browser=await chromium.launch({headless:true,executablePath:executablePath(),args:process.platform==='darwin'?['--no-sandbox','--single-process']:[]});const context=await browser.newContext({viewport:{width:390,height:900}});const page=await context.newPage();const failures=[];page.on('pageerror',error=>failures.push(error.message));
async function login(account,password){await page.goto(base+'/login');await page.locator('[name="login"]').fill(account);await page.locator('[name="password"]').fill(password);await Promise.all([page.waitForURL(url=>!url.pathname.includes('login')),page.getByRole('button',{name:'Войти',exact:true}).click()])}
async function shot(name){for(const width of [390,1280]){await page.setViewportSize({width,height:900});await page.screenshot({path:path.join(root,'qa/screenshots',`live-${name}-${width}.png`),fullPage:false});assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`overflow ${name} ${width}`)}}
async function answer(id,values){
 const form=page.locator(`[id="${id}"] .answer-form`);const inputs=form.locator('[name="value"]');
 for(let n=0;n<values.length;n++)await inputs.nth(n).fill(values[n]);
 // Capture after Playwright has scrolled the button into view, at actual submit.
 await form.evaluate(el=>el.addEventListener('submit',()=>{el.dataset.submitScroll=String(window.scrollY)},{once:true}));
 await form.getByRole('button').click();
 await page.waitForFunction(id=>{const f=document.getElementById(id)?.querySelector('.answer-form');return f&&(f.dataset.done==='true'||f.querySelector('button')?.disabled===false)},id);
 await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
 const check=await form.evaluate(el=>({before:Number(el.dataset.submitScroll),after:window.scrollY,width:innerWidth,focused:el.contains(document.activeElement)&&(document.activeElement.matches('[name="value"]')||document.activeElement.classList.contains('answer-status'))}));
 assert.ok(Math.abs(check.after-check.before)<=1,`scroll jump ${id}: ${JSON.stringify(check)}`);
 assert.equal(check.focused,true,`answer focus ${id}`);scrollChecks.push({id,...check});return form;
}
await login('qa_student',studentPassword);await shot('today');await page.goto(base+'/day/'+day);await shot('day');
await page.goto(base+'/trainer/'+day+'-t1');await page.getByRole('button',{name:'Старт',exact:true}).click();await shot('trainer');
for(let a=2;a<=9;a++)for(let b=2;b<=9;b++)await page.locator(`[data-item="${day}-t1-i${a}x${b}"]`).fill(a===2&&b===2?'0':String(a*b));
await page.getByRole('button',{name:'Проверить таблицу',exact:true}).click();await page.waitForFunction(()=>document.querySelector('[data-item$="i3x3"]').disabled);await page.locator(`[data-item="${day}-t1-i2x2"]`).fill('4');await page.getByRole('button',{name:'Проверить исправления',exact:true}).click();await page.locator('#trainer-result').waitFor({state:'visible'});assert.match(await page.locator('#result-stats').innerText(),/1 ошибок/);
await page.goto(base+'/day/'+day);await page.setViewportSize({width:390,height:900});await answer(day+'-t2-iа',['3','5','15','5','3','15']);await answer(day+'-t6-iа',['8']);await answer(day+'-t6-iб',['0']);await page.setViewportSize({width:1280,height:900});await answer(day+'-t6-iб',['1']);assert.match(await page.locator(`[id="${day}-t6-iб"] .solution`).innerText(),/7/);
await answer(day+'-t5-iи',['Никакое число при умножении на ноль не даст пять.']);
const photoForm=page.locator(`[id="${day}-t6"] .photo-form`);await page.locator(`[id="${day}-t6"] details`).evaluate(el=>el.open=true);await photoForm.locator('input[type="file"]').setInputFiles(path.join(root,'qa/fixture-solution.jpg'));await Promise.all([page.waitForNavigation(),photoForm.getByRole('button',{name:'Загрузить фото',exact:true}).click()]);assert.equal(await page.locator(`[id="${day}-t6"] .photo-gallery img`).count(),1);
await page.locator('.feeling-options label').filter({hasText:'Нормально'}).click();await page.locator('[name="reflection"]').fill('Проверка: было трудно делить.');await page.locator('[name="minutes"]').fill('60');await Promise.all([page.waitForURL('**/today'),page.getByRole('button',{name:'Сдать день',exact:true}).click()]);await shot('submitted');
await page.locator('form[action="/logout"] button:visible').click();await login('qa_tutor',tutorPassword);await shot('tutor');await page.locator('.pupil-card').first().click();const pupilURL=page.url();await page.locator('#progress').scrollIntoViewIfNeeded();await shot('progress');
const pupilPath=new URL(pupilURL).pathname;await page.goto(base+pupilPath+'/day/'+day);assert.match(await page.locator('.submission-summary').innerText(),/60 мин/);assert.equal(await page.locator('.tutor-photos img').count(),1);const manual=page.locator(`[id="${day}-t5-iи"] .mark-form`);await manual.locator('[name="correct"]').selectOption('1');await manual.locator('[name="comment"]').fill('Верно. Ноль не превращается в пять.');await Promise.all([page.waitForNavigation(),manual.getByRole('button').click()]);await page.locator(`[id="${day}-t5-iи"]`).scrollIntoViewIfNeeded();await shot('manual-review');
await page.locator('form[action="/logout"] button:visible').click();await login('qa_student',studentPassword);await page.goto(base+'/day/'+day);assert.match(await page.locator(`[id="${day}-t5-iи"] .tutor-comment`).innerText(),/Ноль не превращается/);
assert.deepEqual(failures,[]);await browser.close();fs.writeFileSync(path.join(root,'qa/e2e-result.json'),JSON.stringify({passed:true,checked:['student login','warmup + first error','two attempts','answer scroll + focus','photo','day submission','tutor journal + graph','manual marking','student feedback'],scrollChecks,screenshots:[390,1280]},null,2));console.log('E2E passed');})().catch(error=>{console.error(error);process.exit(1)});
