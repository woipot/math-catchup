// Real templates + synthetic journal. Visual QA, separate from server E2E.
const fs=require('node:fs');const path=require('node:path');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');const {executablePath}=require('./browser.cjs');
(async()=>{
 const root=path.resolve(__dirname,'..');fs.mkdirSync(path.join(root,'qa/screenshots'),{recursive:true});
 const screens=JSON.parse(fs.readFileSync(path.join(root,'qa/preview-screens.json'),'utf8'));
 const executable=executablePath();const browser=await chromium.launch({headless:true,...(executable?{executablePath:executable}:{}),args:['--disable-gpu']});
 const results=[];
 try{
 const page=await browser.newPage({viewport:{width:390,height:900},deviceScaleFactor:1});
 for(const width of [390,1280]){
  await page.setViewportSize({width,height:900});
  for(const name of screens){
   await page.goto('file://'+path.join(root,'qa/previews',name+'.html'));
   await page.locator('img').evaluateAll(async images=>{await Promise.all(images.map(img=>{img.loading='eager';return img.decode().catch(()=>{})}))});
   const file=`preview-${name}-${width}.png`;await page.screenshot({path:path.join(root,'qa/screenshots',file),fullPage:true});
   const layout=await page.evaluate(()=>({width:innerWidth,scroll:document.documentElement.scrollWidth,step:document.querySelector('[data-lesson-step]')?.dataset.lessonStep,blocks:document.querySelectorAll('.lesson-section').length}));
   results.push({name,width,file,...layout});
   if(name==='pupil-day'){
    await page.locator('#day-photos a').first().click();
    await page.locator('#photo-large').evaluate(async img=>{await img.decode();if(!img.naturalWidth)throw new Error('Photo preview did not load')});
    await page.locator('#photo-rotate').click();
    await page.screenshot({path:path.join(root,'qa/screenshots',`preview-photo-rotate-${width}.png`)});await page.locator('#photo-close').click();
   }
  }
 }
 }finally{await browser.close()}
 fs.writeFileSync(path.join(root,'qa/preview-layout-results.json'),JSON.stringify(results,null,2));
 console.log(JSON.stringify(results));if(results.some(x=>x.scroll>x.width||x.blocks>1))process.exitCode=1;
})().catch(error=>{console.error(error);process.exitCode=1});
