// Real templates + synthetic data. Visual QA only, not a backend E2E test.
const fs=require('node:fs');const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const {executablePath}=require('./browser.cjs');
(async()=>{const root=path.resolve(__dirname,'..');const executable=executablePath();
const browser=await chromium.launch({headless:true,...(executable?{executablePath:executable}:{}),args:process.platform==='darwin'?['--no-sandbox','--single-process']:[]});
const results=[];
const page=await browser.newPage({viewport:{width:390,height:900},deviceScaleFactor:1});
for(const width of [390,1280]){await page.setViewportSize({width,height:900});
for(const name of ['login','today','day','written','trainer','tutor','pupil','pupil-day','reviews','help']){
await page.goto('file://'+path.join(root,'qa/previews',name+'.html'));await page.screenshot({path:path.join(root,'qa/screenshots',`preview-${name}-${width}.png`),fullPage:name==='login'||name==='today'||name==='trainer'||name==='reviews'||name==='help'});
const overflow=await page.evaluate(()=>({width:window.innerWidth,scroll:document.documentElement.scrollWidth,over:[...document.querySelectorAll('main *,aside *')].filter(el=>{const b=el.getBoundingClientRect();return b.width>0&&(b.right>innerWidth+1||b.left< -1)&&getComputedStyle(el).position!=='absolute'&&!el.closest('.table-wrap,.section-tabs,.chart-wrap,.hero-decoration')}).slice(0,8).map(el=>({tag:el.tagName,cls:el.className}))}));results.push({name,width,...overflow});
}
for(const [name,selector,label] of [['written','#section-2','written-rule'],['written','#2026-12-w2-d1-t2','written-task'],['pupil','#progress','progress-chart'],['pupil-day','#2026-12-w1-d1-t5-iи','text-review'],['pupil-day','#photos-2026-12-w1-d1-t6','photos']]){
 await page.goto('file://'+path.join(root,'qa/previews',name+'.html'));await page.locator(`[id="${selector.slice(1)}"]`).evaluate(el=>el.scrollIntoView({block:'start',behavior:'instant'}));await page.locator('img').evaluateAll(async images=>{await Promise.all(images.map(image=>{image.loading='eager';return image.decode().catch(()=>{})}))});await page.screenshot({path:path.join(root,'qa/screenshots',`preview-${label}-${width}.png`)});
}
}await browser.close();fs.writeFileSync(path.join(root,'qa/preview-layout-results.json'),JSON.stringify(results,null,2));console.log(JSON.stringify(results));if(results.some(x=>x.scroll>x.width))process.exitCode=1;
})().catch(error=>{console.error(error);process.exit(1)});
