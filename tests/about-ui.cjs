const {chromium}=require('playwright');
const fs=require('fs'),http=require('http'),assert=require('assert'),path=require('path');
(async()=>{
const root=path.join(__dirname,'../web');
const screenshots=path.join(__dirname,'../ui-checks');fs.mkdirSync(screenshots,{recursive:true});
const server=http.createServer((req,res)=>{if(['/heartbeat','/invalidate'].includes(req.url)){res.setHeader('Content-Type','application/json');return res.end('{"ok":true}')}const name=req.url==='/'?'index.html':req.url.slice(1);res.setHeader('Content-Type',name.endsWith('.js')?'text/javascript':name.endsWith('.css')?'text/css':'text/html');const file=path.join(root,name);if(!fs.existsSync(file)){res.statusCode=404;return res.end()}res.end(fs.readFileSync(file));});
await new Promise(r=>server.listen(0,'127.0.0.1',r));
const browser=await chromium.launch({headless:true,...(process.env.CHROMIUM_PATH?{executablePath:process.env.CHROMIUM_PATH}:{channel:'chrome'})});
try{
const page=await browser.newPage({viewport:{width:1366,height:900}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
await page.goto(`http://127.0.0.1:${server.address().port}/`);
assert(await page.locator('#studentDataFile').count()===1);
assert(await page.locator('#accommodationDataFile').count()===1);
assert(await page.locator('#bagrutAccommodation').count()===1);
assert(!(await page.locator('#bagrutAccommodation').isChecked()));
for(const screen of ['databaseScreen','mainScreen','roomMapScreen','seatingScreen']){
 await page.evaluate(id=>document.querySelectorAll('main').forEach(e=>e.hidden=e.id!==id),screen);
 assert(await page.locator('#about').isVisible());
 assert(await page.locator('#appIcon').evaluate(img=>img.complete&&img.naturalWidth>0));
 assert(await page.locator('.journey').isVisible());
 if(screen==='mainScreen'){const rules=await page.locator('#settings details[data-high-school]').innerText();assert(rules.includes('במצב רגיל אין ערבוב 3 ומב״ר'));assert(!rules.includes('3א'));assert(rules.includes('3 עם מב״ר נספרים יחד'));assert(await page.locator('.schedule-table thead').innerText().then(t=>t.includes('מב״ר')));for(const id of ['start-3a','start-3','start-4','start-5'])assert(await page.locator('#'+id).inputValue()==='09:45');}
 assert(!(await page.locator('body').innerText()).includes('40.0.0'));
 assert(!(await page.locator('body').innerText()).includes('אסי וינברגר'));
 await page.locator('#about').click();assert(await page.locator('#aboutDialog').isVisible());
 assert((await page.locator('#aboutDialog').innerText()).includes('40.0.0'));
 assert((await page.locator('#aboutDialog').innerText()).includes('אסי וינברגר ואייל שיף'));
 await page.keyboard.press('Escape');assert(!(await page.locator('#aboutDialog').isVisible()));assert(await page.locator('#about').evaluate(e=>e===document.activeElement));
}
await page.evaluate(()=>document.querySelectorAll('main').forEach(e=>e.hidden=e.id!=='databaseScreen'));
await page.screenshot({path:path.join(screenshots,'v40-main.png'),fullPage:true});
await page.locator('#about').click();await page.screenshot({path:path.join(screenshots,'v40-about.png')});
await page.locator('#closeAbout').click();assert(!(await page.locator('#aboutDialog').isVisible()));
await page.locator('#about').click();await page.mouse.click(5,5);assert(!(await page.locator('#aboutDialog').isVisible()));
await page.locator('#skipDatabase').click();assert(await page.locator('#mainScreen').isVisible());assert(await page.locator('[data-journey="mainScreen"]').getAttribute('aria-current')==='step');await page.locator('input[name=grade][value="י׳"]').check();assert(await page.locator('#chooseClasslist').isEnabled());await page.locator('#singleDesk').selectOption('yes');assert((await page.locator('#singleDeskInfo').innerText()).includes('3 ומב״ר נחשבים סוג אחד'));
await page.setViewportSize({width:390,height:844});await page.locator('#about').click();
const b=await page.locator('#aboutDialog').boundingBox();assert(b.x>=0&&b.x+b.width<=390);assert(await page.locator('#closeAbout').isVisible());
await page.screenshot({path:path.join(screenshots,'v40-about-mobile.png')});
await page.evaluate(()=>{localStorage.removeItem('exam-room-schedule-v9');localStorage.setItem('exam-room-schedule-v8',JSON.stringify({'3a':{start:'10:25',duration:100},3:{start:'08:45',duration:100},4:{start:'08:45',duration:160},5:{start:'10:35',duration:130}}))});
await page.reload();assert(await page.locator('#start-3a').inputValue()==='09:45');assert(await page.locator('#start-3').inputValue()==='09:45');
await page.evaluate(()=>{localStorage.removeItem('exam-room-schedule-v9');localStorage.setItem('exam-room-schedule-v8',JSON.stringify({'3a':{start:'10:25',duration:100},3:{start:'08:45',duration:100},4:{start:'11:15',duration:160},5:{start:'10:35',duration:130}}))});
await page.reload();assert(await page.locator('#start-4').inputValue()==='11:15');assert(await page.locator('#start-5').inputValue()==='09:45');
await page.locator('#schoolType').selectOption('middle');
assert(!(await page.locator('#accommodationDataField').isVisible()));
assert(!(await page.locator('#skipDatabase').isEnabled()));
await page.locator('#middleGrade').selectOption('ז');
await page.locator('#skipDatabase').click();
assert(await page.locator('#middleGradeDisplay').innerText()==='ז׳');
assert(await page.locator('.schedule-table thead th').count()===2);
assert(await page.locator('#capacity').inputValue()==='34');
assert(await page.locator('#limit').inputValue()==='5');
assert(!(await page.locator('#normal').isVisible()));
await page.locator('#backToDatabase').click();
await page.locator('#middleGrade').selectOption('ט');
await page.locator('#skipDatabase').click();
assert(await page.locator('.schedule-table thead th').count()===6);
assert((await page.locator('#middleRules').innerText()).includes('א1 עם א2'));
await page.evaluate(()=>openExam({name:'בדיקה',updated:'12:00',students:[
 {name:'דנה כהן',class:'יא1',id:'123456789',active:true,room:2,physical:'121',extra:25,start:'08:45',end:'10:50',unit:'4',teacher:'מורה א'},
 {name:'דנה לוי',class:'יא2',id:'987654321',active:false,unit:'5',teacher:'מורה ב'}
]}));
await page.fill('#studentQuery','דנה');
assert.strictEqual(await page.locator('#matches button').count(),2);
await page.locator('#matches button').first().click();
assert((await page.innerText('#studentCard')).includes('10:50'));
await page.fill('#studentQuery','יא״2');
assert((await page.innerText('#studentCard')).includes('אינו משתתף'));
await page.fill('#studentQuery','45678');
assert((await page.innerText('#studentCard')).includes('25%'));
await page.keyboard.press('Escape');
assert.deepStrictEqual(errors,[]);console.log('About checks passed: four screens, hidden credits/version, Escape, close, backdrop, focus restoration, workflow controls, narrow viewport, no JS errors');
}finally{await browser.close();server.close()}
})().catch(e=>{console.error(e);process.exit(1)});
