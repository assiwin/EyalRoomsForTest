const $=id=>document.getElementById(id),token=document.querySelector('meta[name=app-token]').content;
let loaded=false,busy=false,pdfBusy=false,matrixPdfBusy=false,schedulePdfBusy=false,teacherReportsBusy=false,seatingBusy=false,databaseBusy=false,databaseBaseSelected=false,filename='',baseTotal=null,result=null,pollTimer=null,uploadEpoch=0,pdfInfo=null,matrixPdfInfo=null,teacherReportsInfo=null,seatingInfo=null,examSchedule=null,savedRoomLabels={},databaseReady=false;
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

// Native dialog keeps keyboard focus inside and supports Escape to close.
$('about').onclick=()=>{if(!$('aboutDialog').open)$('aboutDialog').showModal()};
$('closeAbout').onclick=()=>$('aboutDialog').close();
$('aboutDialog').addEventListener('click',event=>{
  const bounds=$('aboutDialog').getBoundingClientRect();
  if(event.target===$('aboutDialog')&&(event.clientX<bounds.left||event.clientX>bounds.right||event.clientY<bounds.top||event.clientY>bounds.bottom))$('aboutDialog').close();
});
$('aboutDialog').addEventListener('close',()=>$('about').focus({preventScroll:true}));

function setJourney(screenId){
  const steps=[...document.querySelectorAll('[data-journey]')],current=steps.findIndex(step=>step.dataset.journey===screenId);
  steps.forEach((step,index)=>{step.classList.toggle('is-complete',index<current);step.classList.toggle('is-current',index===current);if(index===current)step.setAttribute('aria-current','step');else step.removeAttribute('aria-current')});
}
setJourney('databaseScreen');

const highScheduleLevels=['3a','3','4','5'],scheduleExtras=[0,25,33,50];
const middleSchedules={ז:{ז:'שכבה ז׳'},ח:{מדעית:'מדעית',מוגברת:'מוגברת',א:'הקבצה א׳',ב:'הקבצה ב׳'},ט:{מדעית:'מדעית',מוגברת:'מוגברת',א1:'הקבצה א1',א2:'הקבצה א2',ב:'הקבצה ב׳'}};
const highScheduleTable=$('scheduleWrap').innerHTML;
const middleMode=()=>$('schoolType').value==='middle';
const middleGrade=()=>middleMode()?$('middleGrade').value:null;
const scheduleKey=()=>middleGrade()?`exam-room-schedule-v35-${middleGrade()}`:'exam-room-schedule-v9';
const scheduleLevels=()=>middleGrade()?Object.keys(middleSchedules[middleGrade()]):highScheduleLevels;
const unitLabel=()=>middleGrade()==='ז'?'כיתה':middleGrade()?'הקבצה':'יחידות';
const scheduleDefaults={'3a':{start:'09:45',duration:100},3:{start:'09:45',duration:100},4:{start:'09:45',duration:160},5:{start:'09:45',duration:130}};
function scheduleEnd(start,duration,extra){
  if(!/^\d{2}:\d{2}$/.test(start)||!Number.isInteger(duration)||duration<1)return '—';
  const [hours,minutes]=start.split(':').map(Number),total=hours*60+minutes+duration+Math.floor(duration*extra/100);
  return String(Math.floor(total/60)%24).padStart(2,'0')+':'+String(total%60).padStart(2,'0');
}
function readSchedule(){
  const value={};
  for(const level of scheduleLevels())value[level]={start:$('start-'+level).value,duration:Number($('duration-'+level).value)};
  return value;
}
function applySchedule(value){
  for(const level of scheduleLevels()){const row=value?.[level]||scheduleDefaults[level]||scheduleDefaults[3];$('start-'+level).value=row.start;$('duration-'+level).value=row.duration}
  updateSchedule();
}
function updateSchedule(){
  const value=readSchedule(),valid=$('scheduleForm').checkValidity();
  for(const level of scheduleLevels())for(const extra of scheduleExtras)$('end-'+level+'-'+extra).textContent=scheduleEnd(value[level].start,value[level].duration,extra);
  examSchedule=valid?value:null;
  if(valid){localStorage.setItem(scheduleKey(),JSON.stringify(value));$('scheduleSaveStatus').textContent='הזמנים נשמרו במחשב.'}
  else $('scheduleSaveStatus').textContent='יש להשלים שעת התחלה ומשך תקינים לכל רמה.';
  controls();
}
$('scheduleForm').oninput=updateSchedule;
$('resetSchedule').onclick=()=>{if(!middleMode())localStorage.removeItem('exam-room-schedule-v8');localStorage.removeItem(scheduleKey());applySchedule(middleMode()?null:scheduleDefaults)};
$('makeSchedulePdf').onclick=async()=>{
  if(!$('scheduleForm').reportValidity())return;
  try{schedulePdfBusy=true;controls();$('scheduleSaveStatus').textContent='מפיק PDF של זמני הבחינה…';const info=await api('/schedule-pdf',examPayload());$('scheduleSaveStatus').textContent=`נוצר ${info.filename}. תיקיית הפלט נפתחה.`}
  catch(e){error(e.message);$('scheduleSaveStatus').textContent='הפקת קובץ זמני הבחינה נכשלה.'}
  finally{schedulePdfBusy=false;controls()}
};
function loadSchedule(){
  try{
    const saved=JSON.parse(localStorage.getItem(scheduleKey()));
    const prior=middleMode()?null:JSON.parse(localStorage.getItem('exam-room-schedule-v8'));
    const value=saved||prior;
    if(value&&!middleMode())for(const level of highScheduleLevels){
      if(value[level]?.start===({'3a':'10:25',3:'08:45',4:'08:45',5:'10:35'})[level])value[level].start='09:45';
    }
    applySchedule(value);
  }catch{applySchedule(null)}
}
function showSchedule(){
  const grade=middleGrade();
  if(!grade){$('scheduleWrap').innerHTML=highScheduleTable;loadSchedule();return}
  const titles=middleSchedules[grade],levels=Object.keys(titles);
  const cells=(fn)=>levels.map(level=>`<td>${fn(level)}</td>`).join('');
  const endings=['סיום ללא תוספת','תוספת 25%','תוספת 33%','תוספת 50%'];
  $('scheduleWrap').innerHTML=`<table class="schedule-table">
    <thead><tr><th>נתון</th>${levels.map(level=>`<th>${titles[level]}</th>`).join('')}</tr></thead>
    <tbody><tr class="schedule-input-row"><th>שעת התחלה</th>${cells(level=>`<input id="start-${level}" type="time" required aria-label="שעת התחלה ${titles[level]}">`)}</tr>
    <tr class="schedule-input-row"><th>משך בדקות</th>${cells(level=>`<input id="duration-${level}" type="number" min="1" max="600" required aria-label="משך ${titles[level]}">`)}</tr>
    ${scheduleExtras.map((extra,index)=>`<tr><th>${endings[index]}</th>${cells(level=>`<span id="end-${level}-${extra}">—</span>`)}</tr>`).join('')}</tbody></table>`;
  loadSchedule();
}

async function api(path,body,raw=false){
  const headers={'X-App-Token':token};
  if(raw)headers['X-Filename']=encodeURIComponent(filename);else headers['Content-Type']='application/json';
  const r=await fetch(path,{method:body===undefined?'GET':'POST',headers,body:body===undefined?undefined:raw?body:JSON.stringify(body)});
  if(!r.ok){let message='הפעולה נכשלה';try{message=(await r.json()).error||message}catch{}throw Error(message)}
  return r.json();
}

function fileToBase64(file){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onerror=()=>reject(Error('קריאת הקובץ נכשלה.'));reader.onload=()=>resolve(String(reader.result).split(',',2)[1]);reader.readAsDataURL(file)})}
function databaseControls(){
  const ready=!middleMode()||!!middleGrade();
  const input=$('studentDataFile').files[0]||(!middleMode()&&$('accommodationDataFile').files[0]);
  $('processDatabase').disabled=databaseBusy||!databaseBaseSelected||!input||!ready;
  $('chooseDatabaseBase').disabled=databaseBusy||!ready;
  $('skipDatabase').disabled=databaseBusy||!ready;
  $('schoolType').disabled=databaseBusy;
  $('middleGrade').disabled=databaseBusy;
}
function setSchoolMode(){
  const middle=middleMode();
  $('middleGradeField').hidden=!middle;
  $('accommodationDataField').hidden=middle;
  $('bagrutAccommodationField').hidden=middle;
  $('studentDataTitle').textContent=middle?'קובץ תלמידים והתאמות':'קובץ נתוני תלמידים';
  $('studentDataHelp').textContent=middle?'בחרו קובץ Excel משולב של השכבה, הכולל שיוך מתמטיקה והתאמות.':'כל תלמיד בשורה; המערכת קוראת ת״ז, שם, כיתה ושיוך מתמטיקה מעמודות הקבוצה.';
  $('databaseStatus').textContent=middle?'יש לבחור שכבה, קובץ classlist וקובץ תלמידים והתאמות.':'יש לבחור לפחות אחד משני הקבצים: נתוני תלמידים או התאמות.';
  databaseReady=false;
  $('databaseSuccess').hidden=true;
  $('databaseError').hidden=true;
  databaseControls();
}
$('schoolType').onchange=setSchoolMode;
$('middleGrade').onchange=setSchoolMode;
function configureAssignment(){
  const grade=middleGrade();
  $('highGradeOptions').hidden=!!grade;
  $('middleGradeDisplay').hidden=!grade;
  $('middleGradeDisplay').textContent=grade?`${grade}׳`:'';
  $('capacityField').hidden=!grade;
  $('middleRules').hidden=!grade;
  $('middleDeskCount').hidden=!grade;
  $('limitLabel').textContent=grade?'מספר חדרים רגילים מרבי':'מספר חדרים מרבי כולל';
  $('limit').value=grade?5:25;
  $('capacity').value=34;
  $('singleDesk').value='no';
  document.querySelectorAll('[data-high-school]').forEach(el=>el.hidden=!!grade);
  $('middleGradeRule').textContent=grade==='ז'?'כל כיתה משובצת בחדר משלה.':grade==='ט'?'חדר רגיל לא ישלב מדעית עם מוגברת או א1 עם א2.':'חדר רגיל לא ישלב מדעית עם מוגברת.';
  updateGradeDisplay();updateSingleDeskInfo();showSchedule();
}
function showAssignment(){configureAssignment();$('databaseScreen').hidden=true;$('seatingScreen').hidden=true;$('mainScreen').hidden=false;setJourney('mainScreen');window.scrollTo({top:0,behavior:'smooth'});controls()}
document.querySelectorAll('input[name=databaseMode]').forEach(input=>input.onchange=()=>{$('databaseSuccess').hidden=true;databaseReady=false;databaseControls()});
$('chooseDatabaseBase').onclick=async()=>{
  try{databaseBusy=true;databaseControls();$('databaseError').hidden=true;const info=await api('/select-database-base',{});if(info.cancelled)return;databaseBaseSelected=true;$('databaseBaseSelection').textContent=info.path||info.filename;$('databaseSuccess').hidden=true;databaseReady=false;$('databaseStatus').textContent=middleMode()?'קובץ classlist נבחר. בחרו את קובץ התלמידים וההתאמות.':'קובץ classlist נבחר. יש לבחור לפחות אחד: נתוני תלמידים או התאמות.'}
  catch(e){$('databaseError').hidden=false;$('databaseError').textContent=e.message}
  finally{databaseBusy=false;databaseControls()}
};
$('studentDataFile').onchange=()=>{$('databaseSuccess').hidden=true;databaseReady=false;databaseControls()};
$('accommodationDataFile').onchange=()=>{$('databaseSuccess').hidden=true;databaseReady=false;databaseControls()};
$('bagrutAccommodation').onchange=()=>{$('databaseSuccess').hidden=true;databaseReady=false};
$('processDatabase').onclick=async()=>{
  const studentFile=$('studentDataFile').files[0],accommodationFile=middleMode()?null:$('accommodationDataFile').files[0],mode=document.querySelector('input[name=databaseMode]:checked')?.value;
  if(!databaseBaseSelected||(!studentFile&&!accommodationFile))return;if(!confirm('הנך מעדכן את בסיס הנתונים, האם להמשיך?'))return;
  try{databaseBusy=true;databaseControls();$('databaseError').hidden=true;$('databaseSuccess').hidden=true;$('databaseStatus').textContent='קורא את הקבצים ומעדכן את קובץ classlist…';
    const info=await api('/database-import',{mode,middleGrade:middleGrade(),bagrutAccommodation:!middleMode()&&$('bagrutAccommodation').checked,studentName:studentFile?.name||'',studentData:studentFile?await fileToBase64(studentFile):'',accommodationName:accommodationFile?.name||'',accommodationData:accommodationFile?await fileToBase64(accommodationFile):''});
    databaseReady=true;
    const accommodationLabel=info.bagrutAccommodation?'קובץ התאמות הבגרות':'קובץ ההתאמות';
    const bagrutStats=info.bagrutAccommodation?` נסרקו ${info.bagrutMathRows} רשומות מתמטיקה וזוהו ${info.bagrutRecognizedRows} קודי התאמה.`:'';
    const summary=`${info.studentFileLoaded?`${info.students} תלמידים נקראו מקובץ נתוני התלמידים.`:'קובץ נתוני תלמידים לא נטען.'} ${info.accommodationFileLoaded?`${info.accommodationStudents} תלמידים נקראו מ${accommodationLabel}.`:'קובץ התאמות לא נטען; ההתאמות לא עודכנו.'}${bagrutStats} ${mode==='update'?`נסרקו ${info.dbaseRecords} רשומות dbase, כולל ${info.dbaseNonParticipants} שאינם מסומנים כמשתתפים.`:''} נרשמו ${info.logEntries} הערות בגיליון log.`;
    const description=middleMode()?`${info.students} תלמידים נקראו, מהם ${info.accommodationStudents} עם התאמות.${mode==='update'?` עודכנו הרשומות הקיימות ונרשמו ${info.logEntries} הערות בגיליון LOG.`:''}`:summary;
    $('databaseDetails').textContent=description+(info.savedPath?` הקובץ נשמר גם ב־${info.savedPath}.`:'');
    $('databaseSuccess').hidden=false;$('databaseStatus').textContent='העדכון הסתיים בהצלחה. הקובץ נשמר בתיקיית הפלט; ניתן לפתוח אותה או להמשיך לשיבוץ.';
  }catch(e){$('databaseError').hidden=false;$('databaseError').textContent=e.message;$('databaseStatus').textContent='עדכון בסיס הנתונים נכשל.'}
  finally{databaseBusy=false;databaseControls()}
};
$('openDatabaseOutput').onclick=async()=>{try{await api('/open-output',{})}catch(e){$('databaseError').hidden=false;$('databaseError').textContent=e.message}};
$('continueWithDatabase').onclick=async()=>{if(!databaseReady)return;try{const b=await api('/use-database-output',{});showAssignment();applyLoadedResponse(b)}catch(e){$('databaseError').hidden=false;$('databaseError').textContent=e.message}};
$('skipDatabase').onclick=showAssignment;
$('backToDatabase').onclick=async()=>{
  if(busy||pdfBusy||matrixPdfBusy||schedulePdfBusy)return;
  await api('/invalidate',{}).catch(e=>error(e.message));
  loaded=false;result=null;baseTotal=null;savedRoomLabels={};
  invalidatePdf();invalidateMatrixPdf();invalidateTeacherReports();
  $('fileinfo').textContent='';$('special').textContent='';error('');render();
  $('status').textContent='בחרו קובץ כדי להתחיל.';
  $('mainScreen').hidden=true;$('databaseScreen').hidden=false;setJourney('databaseScreen');databaseControls();
};
function error(s){$('error').hidden=!s;$('error').textContent=s||''}
function cfg(){
  if(middleGrade())return {capacity:Number($('capacity').value),limit:Number($('limit').value),
    singleDesk:$('singleDesk').value==='yes',reducedRooms:Number(document.querySelector('input[name=reducedRooms]:checked')?.value||0)};
  const c={singleDesk:$('singleDesk').value==='yes',reducedRooms:0,readingRooms:0,extraTimePolicy:'regularTogether'};for(const k of ['normal','maximum','percent','level','limit'])c[k]=Number($(k).value);const reduced=document.querySelector('input[name=reducedRooms]:checked');if(reduced)c.reducedRooms=Number(reduced.value);const reading=document.querySelector('input[name=readingRooms]:checked');if(reading)c.readingRooms=Number(reading.value);const policy=document.querySelector('input[name=extraTimePolicy]:checked');if(policy)c.extraTimePolicy=policy.value;return c}
function selectedGrade(){return middleGrade()||document.querySelector('input[name=grade]:checked')?.value||''}
function updateGradeDisplay(){const grade=selectedGrade();$('selectedGradeDisplay').textContent=grade||'טרם נבחרה';$('gradeGate').hidden=!!grade}
function noteRows(){return [...document.querySelectorAll('.note-row')]}
function noteValid(){return noteRows().every(row=>{const room=row.querySelector('.note-room').value,text=row.querySelector('.note-text').value.trim();return (!room&&!text)||(room&&text&&text.length<=120)})}
function invalidatePdf(){pdfInfo=null;$('pdfSuccess').hidden=true;$('pdfStatus').textContent='';envelopeControls()}
function invalidateMatrixPdf(){matrixPdfInfo=null;$('matrixPdfSuccess').hidden=true;$('matrixPdfStatus').textContent=''}
function invalidateTeacherReports(){$('managementStatus').textContent='';teacherReportsInfo=null;$('teacherReportsSuccess').hidden=true;$('teacherReportsStatus').textContent='';$('teacherFileList').textContent=''}
function envelopeControls(){
  const available=!!result;$('envelopeSection').hidden=!available;
  $('makePdf').disabled=busy||pdfBusy||!available||!selectedGrade()||!noteValid();
  document.querySelectorAll('#envelopeSection input,#envelopeSection select').forEach(e=>e.disabled=busy||pdfBusy);
  document.querySelectorAll('#envelopeSection button').forEach(e=>{if(!['makePdf','addNote'].includes(e.id))e.disabled=busy||pdfBusy});
  $('addNote').disabled=busy||pdfBusy||noteRows().length>=2;
}
function controls(){
  const gradeReady=!!selectedGrade(),middle=!!middleGrade();
  $('settings').querySelectorAll('input,select').forEach(e=>e.disabled=busy||!gradeReady||(middle&&!!e.closest('[data-high-school]'))||(!middle&&e.id==='capacity')||e.hasAttribute('data-unavailable'));
  const scheduleValid=$('scheduleForm').checkValidity(),valid=gradeReady&&loaded&&scheduleValid&&$('settings').checkValidity()&&(middle||Number($('normal').value)<=Number($('maximum').value));
  $('run').disabled=busy||!valid;$('cancel').hidden=!busy;$('chooseClasslist').disabled=busy||!gradeReady;
  $('examName').disabled=busy||!loaded;
  $('saveExam').disabled=$('liveSearch').disabled=busy||!loaded||!scheduleValid||schedulePdfBusy;
  $('scheduleForm').querySelectorAll('input').forEach(e=>e.disabled=busy||!gradeReady);$('resetSchedule').disabled=busy||!gradeReady;$('makeSchedulePdf').disabled=busy||schedulePdfBusy||!gradeReady||!loaded||!scheduleValid;
  $('openAssignmentOutput').disabled=busy;$('reset').disabled=busy;$('next').disabled=busy||!pdfInfo;$('nextHelp').hidden=!result||!!pdfInfo;target();envelopeControls();
}
function target(){const n=Number($('delta').value),sign=document.querySelector('input[name=op]:checked').value==='add'?1:-1;const t=baseTotal+sign*n;$('target').textContent=baseTotal?`בסיס: ${baseTotal} חדרים · יעד מבוקש: ${t}`:'';$('rebalance').disabled=busy||!baseTotal||!Number.isInteger(n)||n<1||t<1||t>Number($('limit').value)+(middleGrade()?(result?.special||0):0)}

function buildSpecialControls(b){
  const reduced=Number(b.reducedCount||0),separate=Number(b.separateCount||0),reading=Number(b.readingCount||0),extras=b.extraTimeCandidates||[];let html='';
  if(reading&&!middleGrade())html+=`<div class="info"><b>רשימת הקראה: ${reading} תלמידים זכאים להקראה</b><p>בחירה ריקה משאירה אותם בשיבוץ הרגיל והמצומצם. אפשר לבחור חדר הקראה אחד או שניים.</p><div class="choice-row"><label><input type="radio" name="readingRooms" value="0"> ללא חדר נפרד</label><label><input type="radio" name="readingRooms" value="1"> חדר אחד</label><label><input type="radio" name="readingRooms" value="2"> שני חדרים</label></div></div>`;
  if(reduced){html+=`<div class="info"><b>חדרים מצומצמים: ${reduced} תלמידים מסומנים בעמודה L</b><p>בחרו אם לסדר אותם בחדר אחד או בשני חדרים. עמודה K נשמרת לשימוש עתידי.</p><div class="choice-row"><label><input type="radio" name="reducedRooms" value="1" required> חדר אחד</label><label><input type="radio" name="reducedRooms" value="2" required ${reduced<2&&middleGrade()?'data-unavailable':''}> שני חדרים</label></div></div>`}
  if(separate)html+=`<div class="info"><b>חדר נפרד: ${separate} תלמידים מסומנים בעמודה M</b><p>הדרישה לחדר נפרד נשמרת אוטומטית ואין צורך באישור נוסף.</p></div>`;
  if(extras.length){
    const outside=extras.filter(x=>!x.inReduced);
    html+=`<div class="info extra-time-box"><b>תלמידי 4/5 עם 33% או 50% תוספת זמן</b><div class="tablewrap"><table><thead><tr><th>תלמיד</th><th>מורה</th><th>יחידות</th><th>תוספת</th><th>מצומצם</th></tr></thead><tbody>${extras.map(x=>`<tr><td>${esc(x.name)}</td><td>${esc(x.teacher)}</td><td>${esc(x.unit)}</td><td>${x.extraTime}%</td><td>${x.inReduced?'כן':'לא'}</td></tr>`).join('')}</tbody></table></div>`;
    if(outside.length&&reduced)html+=`<p><b>כיצד לשבץ את ${outside.length} התלמידים שאינם כבר בחדר מצומצם?</b></p><div class="choice-stack"><label><input type="radio" name="extraTimePolicy" value="reduced" required> להכניס גם אותם לחדרים המצומצמים</label><label><input type="radio" name="extraTimePolicy" value="regularTogether" required> להשאיר בחדרים אחרים ולרכז אותם יחד ככל האפשר</label></div>`;
    else if(outside.length)html+='<p>אין תלמידים המסומנים L לחדר מצומצם; התלמידים האלה ירוכזו יחד ככל האפשר בחדרים הרגילים.</p>';
    else html+='<p>כל התלמידים ברשימה כבר מסומנים לחדר מצומצם.</p>';
    html+='</div>';
  }
  $('special').innerHTML=html;
}
function applyLoadedResponse(b){
  $('roomMapRows').replaceChildren();
  $('examName').value=b.examName||'';
  if(b.schedule)applySchedule(b.schedule);
  loaded=true;filename=b.filename||filename;savedRoomLabels=b.management?.roomLabels||{};buildSpecialControls(b);
  $('fileinfo').innerHTML=`<b dir="ltr">${esc(filename)}</b><p>${b.records} רשומות · ${b.participants} משתתפים · ${b.records-b.participants} לא משתתפים</p>${b.sourceDir?`<p>כל קובצי הפלט יישמרו תחת: <span dir="ltr">${esc(b.sourceDir)}</span></p>`:''}`;
  if(b.restoredResult){result=b.restoredResult;baseTotal=b.baseTotal||result.total;pdfInfo={restored:true};const settings=result.settings||{};for(const key of ['normal','maximum','percent','level','limit','capacity'])if(Number.isFinite(settings[key]))$(key).value=settings[key];$('singleDesk').value=settings.singleDesk?'yes':'no';if(settings.reducedRooms){const radio=document.querySelector(`input[name=reducedRooms][value="${settings.reducedRooms}"]`);if(radio)radio.checked=true}if(settings.extraTimePolicy){const radio=document.querySelector(`input[name=extraTimePolicy][value="${settings.extraTimePolicy}"]`);if(radio)radio.checked=true}updateSingleDeskInfo();render()}
  $('status').textContent=b.restoredResult?'הקובץ המעודכן נטען וכל תוצאות השיבוץ שוחזרו ממנו.':'הקובץ תקין. יש להשלים את בחירות החדרים המצומצמים ותוספת הזמן, אם הן מוצגות.';
  controls();
}
$('chooseClasslist').onclick=async()=>{
  if(busy||!selectedGrade())return;const epoch=++uploadEpoch;clearTimeout(pollTimer);loaded=false;result=null;baseTotal=null;invalidatePdf();invalidateMatrixPdf();invalidateTeacherReports();render();error('');controls();$('status').textContent='פותח חלון לבחירת קובץ classlist…';
  try{const b=await api('/select-classlist',{middleGrade:middleGrade()});if(epoch!==uploadEpoch||b.cancelled)return;applyLoadedResponse(b)}
  catch(e){error(e.message);$('fileinfo').textContent='';$('special').innerHTML='';$('status').textContent='לא נטען קובץ תקין.';controls()}
};
function updateSingleDeskInfo(){
  $('singleDeskInfo').hidden=!!middleGrade()||$('singleDesk').value!=='yes';
  if(middleGrade()){
    const capacity=Number($('capacity').value);
    $('middleDeskCount').textContent=capacity?`${Math.ceil(capacity/2)} שולחנות בחדר · עד ${$('singleDesk').value==='yes'?Math.ceil(capacity/2):capacity} תלמידים.`:'';
  }
}
$('settings').oninput=async()=>{updateSingleDeskInfo();clearTimeout(pollTimer);result=null;baseTotal=null;invalidatePdf();invalidateMatrixPdf();invalidateTeacherReports();render();controls();try{await api('/invalidate',{})}catch(e){error(e.message)}};

async function run(mode){if(!selectedGrade()){error('יש לבחור שכבת מבחן לפני המשך העבודה.');return}if(!$('settings').reportValidity())return;busy=true;$('roomMapRows').replaceChildren();savedRoomLabels={};invalidatePdf();invalidateMatrixPdf();invalidateTeacherReports();controls();error('');$('status').textContent='מחפש שיבוץ תקין ומאזן חדרים. ניתן לבטל. החיפוש מוגבל בזמן.';try{await api('/run',{...examPayload(),settings:cfg(),mode,delta:Number($('delta').value),op:document.querySelector('input[name=op]:checked').value});poll()}catch(e){busy=false;error(e.message);controls()}}
async function poll(){try{const s=await api('/status');busy=s.busy;if(busy){pollTimer=setTimeout(poll,700);return}result=s.result;baseTotal=s.baseTotal;invalidatePdf();invalidateMatrixPdf();invalidateTeacherReports();render();error(s.error);$('status').textContent=s.error?(result?'הניסיון לא הצליח. התוצאה התקינה הקודמת נשמרה בתיקיית הפלט.':'לא נוצר שיבוץ.'):result?'החישוב הסתיים והקובץ עבר בדיקת שמירה.':'החישוב בוטל.';controls()}catch(e){busy=false;error(e.message);controls()}}

function matrix(r){const over=new Set(r.rooms.filter(x=>x.overflow).map(x=>x.room));return `<section class="matrix-section"><h3>מטריצת מורים וחדרים</h3><p class="note">בכל תא מוצג מספר התלמידים של המורה ורמת הלימוד ששובצו לחדר. ניתן לגלול לצדדים. חדרי הקראה מסומנים בכותרת החדר.</p><div class="matrixwrap"><table class="matrix"><thead><tr><th class="sticky-name">שם מורה</th><th class="sticky-unit">${unitLabel()}</th><th class="sticky-total">סה״כ</th>${r.matrix.rooms.map((n,i)=>`<th class="${over.has(n)?'over':''}">${n}${(r.matrix.roomKinds||[])[i]?.startsWith('הקראה ')?'<br><small>חדר הקראה</small>':''}</th>`).join('')}<th>בדיקה</th></tr></thead><tbody>${r.matrix.rows.map(x=>`<tr><th class="sticky-name">${esc(x.teacher)}</th><td class="sticky-unit">${esc(x.unit)}</td><td class="sticky-total total">${x.total}</td>${x.counts.map(n=>`<td>${n||''}</td>`).join('')}<td class="check">${x.total-x.counts.reduce((a,b)=>a+b,0)}</td></tr>`).join('')}<tr class="grand"><th class="sticky-name">סה״כ</th><td class="sticky-unit"></td><td class="sticky-total">${r.participants}</td>${r.matrix.roomTotals.map((n,i)=>`<td class="${over.has(r.matrix.rooms[i])?'over':''}">${n}</td>`).join('')}<td>${r.participants-r.matrix.roomTotals.reduce((a,b)=>a+b,0)}</td></tr></tbody></table></div></section>`}
function render(){
  const r=result;$('adjust').hidden=!r||middleGrade()==='ז';$('openAssignmentOutput').hidden=!r;$('envelopeSection').hidden=!r;$('matrixCopySection').hidden=!r;$('next').hidden=!r;$('nextHelp').hidden=!r||!!pdfInfo;
  if(!r){$('results').innerHTML='<div class="empty"><span>▦</span><h3>תוצאות השיבוץ יוצגו כאן לאחר החישוב.</h3></div>';return}
  const loads=r.rooms.filter(x=>x.kind==='רגיל'||(middleGrade()==='ז'&&x.kind.startsWith('כיתה '))).map(x=>x.count);
  const ruleSummary=middleGrade()?`קיבולת חדר רגיל: ${r.settings.singleDesk?Math.ceil(r.settings.capacity/2):r.settings.capacity} תלמידים`:r.singleDesk?`מצב בודד בשולחן · עד 20 תלמידים בחדר · ${r.singleDeskIdeal?'נשמר יעד של עד 10 מכל סוג יחידות':'נעשה שימוש בהקלה של עד 13 מסוג יחידות'}`:`${r.overflow} חדרים חורגים, מתוך מכסה של ${r.quota}`;
  $('results').innerHTML=`<div class="summary"><div class="stat"><b>${r.participants}</b><span>תלמידים</span></div><div class="stat"><b>${r.total}</b><span>חדרים</span></div><div class="stat"><b>${loads.length?Math.min(...loads)+'–'+Math.max(...loads):'—'}</b><span>תפוסה בחדר רגיל</span></div></div><div class="success">כל בדיקות התקינות עברו.<br>${r.regular} רגילים · ${r.dedicated} ייעודיים · ${r.special} מיוחדים<br>${ruleSummary}</div><p class="note">${r.minimal?'מספר חדרים מינימלי הוכח.':'שיבוץ למספר החדרים שביקשת.'} ${r.balanced?'פער התפוסה המינימלי הוכח.':'נמצא פתרון תקין; מיטביות האיזון לא הוכחה בזמן החיפוש.'} ${r.splitOptimal?'פיצול הקבוצות צומצם באופן מיטבי עבור פער זה.':''}</p>${baseTotal!==r.total?`<div class="info">תוצאת הבסיס: ${baseTotal} חדרים · תוצאה נוכחית: ${r.total} חדרים</div>`:''}${matrix(r)}<details><summary>פירוט חדרים</summary><div class="tablewrap"><table><thead><tr><th>חדר</th><th>סוג</th><th>תלמידים</th><th>${unitLabel()}</th><th>חריגה</th></tr></thead><tbody>${r.rooms.map(x=>`<tr><td>${x.room}</td><td>${esc(x.kind)}</td><td>${x.count}</td><td>${Object.entries(x.units).map(([u,n])=>esc(u)+': '+n).join(' · ')}</td><td>${x.overflow?'מעל '+r.settings.normal:'—'}</td></tr>`).join('')}</tbody></table></div></details><details><summary>פירוט קבוצות המורים</summary><div class="tablewrap"><table><thead><tr><th>מורה</th><th>${unitLabel()}</th><th>חדר: תלמידים</th></tr></thead><tbody>${r.splits.map(x=>`<tr><td>${esc(x.teacher)}</td><td>${esc(x.unit)}</td><td>${Object.entries(x.rooms).map(([n,c])=>n+': '+c).join(' · ')}</td></tr>`).join('')}</tbody></table></div></details>`;
  $('openAssignmentOutput').textContent=`פתח תיקיית הפלט — ${r.total} חדרים`;refreshRoomOptions();target();
}

function refreshRoomOptions(){
  const options=(result?.rooms||[]).map(x=>`<option value="${x.room}">חדר ${x.room}</option>`).join('');
  document.querySelectorAll('.note-room').forEach(select=>{const old=select.value;select.innerHTML='<option value="">בחירת חדר</option>'+options;if([...select.options].some(x=>x.value===old))select.value=old});
}
function addNoteRow(){
  if(noteRows().length>=2)return;const row=document.createElement('div');row.className='note-row';
  row.innerHTML=`<label><span>מספר חדר</span><select class="note-room"><option value="">בחירת חדר</option></select></label><label class="note-grow"><span>הערה לחדר</span><input class="note-text" maxlength="120" placeholder="לדוגמה: אין להכניס מוצרי חלב לכיתה"><small><span class="char-count">0</span>/120</small></label><button type="button" class="remove-note smallbutton" aria-label="הסרת ההערה">הסר</button>`;
  $('noteRows').appendChild(row);refreshRoomOptions();row.querySelector('.remove-note').onclick=()=>{row.remove();if(!noteRows().length)addNoteRow();invalidatePdf()};
  row.querySelectorAll('input,select').forEach(el=>el.oninput=()=>{row.querySelector('.char-count').textContent=row.querySelector('.note-text').value.length;invalidatePdf()});envelopeControls();
}
function collectNotes(){
  const notes=[];for(const row of noteRows()){const room=row.querySelector('.note-room').value,text=row.querySelector('.note-text').value.trim();if(!room&&!text)continue;if(!room||!text)throw Error('בכל הערה יש לבחור חדר ולהזין טקסט.');notes.push({room:Number(room),text})}return notes;
}

$('run').onclick=()=>run('base');$('rebalance').onclick=()=>run('adjust');$('delta').oninput=target;document.querySelectorAll('[name=op]').forEach(e=>e.onchange=target);
$('cancel').onclick=async()=>{clearTimeout(pollTimer);try{await api('/cancel',{});poll()}catch(e){error(e.message)}};
$('reset').onclick=async()=>{try{await api('/reset',{});poll()}catch(e){error(e.message)}};
$('openAssignmentOutput').onclick=async()=>{try{await api('/open-output',{})}catch(e){error(e.message)}};

$('makeMatrixPdf').onclick=async()=>{
  try{matrixPdfBusy=true;$('makeMatrixPdf').disabled=true;error('');$('matrixPdfSuccess').hidden=true;$('matrixPdfStatus').textContent='מכין עותק PDF של המטריצה…';matrixPdfInfo=await api('/matrix-pdf',{});$('matrixPdfDetails').textContent=`${matrixPdfInfo.teachers} שורות מורים · ${matrixPdfInfo.rooms} חדרים · ${matrixPdfInfo.students} תלמידים · ${matrixPdfInfo.pages} עמודים`;$('matrixPdfSuccess').hidden=false;$('matrixPdfStatus').textContent='הפקת הקובץ הסתיימה בהצלחה.'}
  catch(e){error(e.message);$('matrixPdfStatus').textContent='הפקת מטריצת המורים והחדרים נכשלה.'}
  finally{matrixPdfBusy=false;$('makeMatrixPdf').disabled=false}
};
$('openMatrixOutput').onclick=async()=>{try{await api('/open-output',{})}catch(e){error(e.message)}};

function roomMapInputs(){return [...document.querySelectorAll('.physical-room')]}
function setRoomMapError(message){$('roomMapError').hidden=!message;$('roomMapError').textContent=message||''}
function updateRoomMapControls(){
  const inputs=roomMapInputs(),seen=new Map();let valid=inputs.length>0;
  for(const input of inputs){input.setCustomValidity('');const value=input.value.trim();if(!value){valid=false;continue}if(seen.has(value)){input.setCustomValidity('מספר חדר כפול');seen.get(value).setCustomValidity('מספר חדר כפול');valid=false}else seen.set(value,input)}
  $('managementPdf').disabled=$('makeTeacherReports').disabled=teacherReportsBusy||!valid;
}
function buildRoomMap(){
  const previous=Object.fromEntries(roomMapInputs().map(input=>[input.dataset.room,input.value]));
  const rooms=result?.matrix?.rooms||[];$('roomMapSummary').textContent=`הוקצו ${rooms.length} חדרים למבחן. יש להזין ${rooms.length} מספרי חדרים פיזיים.`;
  $('roomMapRows').innerHTML=rooms.map(room=>`<tr><td>חדר ${room}</td><td><input class="physical-room" data-room="${room}" maxlength="40" required autocomplete="off" value="${esc(previous[room]||savedRoomLabels[room]||'')}" placeholder="לדוגמה: י1 121" aria-label="חדר בחינה פיזי עבור חדר ${room}"></td></tr>`).join('');
  roomMapInputs().forEach(input=>input.oninput=()=>{invalidateTeacherReports();setRoomMapError('');updateRoomMapControls()});invalidateTeacherReports();updateRoomMapControls();
}
function showRoomMap(){if(!result||!pdfInfo)return;buildRoomMap();$('mainScreen').hidden=true;$('roomMapScreen').hidden=false;setJourney('roomMapScreen');window.scrollTo({top:0,behavior:'smooth'})}
function showMain(){$('roomMapScreen').hidden=true;$('mainScreen').hidden=false;setJourney('mainScreen');window.scrollTo({top:0,behavior:'smooth'})}
function showSeating(){$('roomMapScreen').hidden=true;$('mainScreen').hidden=true;$('seatingScreen').hidden=false;setJourney('seatingScreen');window.scrollTo({top:0,behavior:'smooth'})}
function showRoomMapAgain(){$('seatingScreen').hidden=true;$('roomMapScreen').hidden=false;setJourney('roomMapScreen');window.scrollTo({top:0,behavior:'smooth'})}
function collectRoomLabels(){
  const labels={};for(const input of roomMapInputs()){const value=input.value.trim();if(!value)throw Error(`חסר מספר חדר בחינה עבור חדר ${input.dataset.room}.`);labels[input.dataset.room]=value}
  if(new Set(Object.values(labels)).size!==Object.values(labels).length)throw Error('כל מספר חדר בחינה חייב להיות ייחודי.');return labels;
}
$('next').onclick=showRoomMap;$('back').onclick=showMain;$('backAfterReports').onclick=showMain;
$('makeTeacherReports').onclick=async()=>{
  try{const roomLabels=collectRoomLabels();teacherReportsBusy=true;updateRoomMapControls();setRoomMapError('');$('teacherReportsSuccess').hidden=true;$('teacherReportsStatus').textContent='מפיק דוחות מורים ורשימת הקראה…';teacherReportsInfo=await api('/teacher-reports',{...examPayload(),roomLabels});savedRoomLabels=roomLabels;$('teacherReportsDetails').textContent=`נוצרו ${teacherReportsInfo.reports} דוחות PDF נפרדים לפי מורה ורמת לימוד ל־${teacherReportsInfo.teachers} מורים ו־${teacherReportsInfo.students} תלמידים, ורשימת הקראה עבור ${teacherReportsInfo.readingStudents} תלמידים. מספרי החדרים נשמרו בקובץ Excel המעודכן.`;$('teacherFileList').innerHTML='<b>הקבצים שנוצרו:</b><ul>'+teacherReportsInfo.files.map(name=>`<li>${esc(name)}</li>`).join('')+`<li>${esc(teacherReportsInfo.readingFilename)}</li></ul>`;$('teacherReportsSuccess').hidden=false;$('teacherReportsStatus').textContent='השיבוץ ורשימת ההקראה הופקו, ומיפוי החדרים נשמר בגיליון „ניהול” של קובץ Excel המעודכן.'}
  catch(e){setRoomMapError(e.message);$('teacherReportsStatus').textContent='הפקת דוחות המורים נכשלה.'}
  finally{teacherReportsBusy=false;updateRoomMapControls()}
};
$('openTeacherReports').onclick=async()=>{try{await api('/open-output',{})}catch(e){setRoomMapError(e.message)}};
$('nextToSeating').onclick=showSeating;$('backToRoomMap').onclick=showRoomMapAgain;
$('makeSeatingPlans').onclick=async()=>{
  try{seatingBusy=true;$('makeSeatingPlans').disabled=true;$('seatingError').hidden=true;$('seatingSuccess').hidden=true;$('seatingStatus').textContent='מחשב מקומות ישיבה ומפיק PDF אחד עם עמוד נפרד לכל חדר…';seatingInfo=await api('/seating-plans',{});$('seatingDetails').textContent=`נוצר קובץ PDF אחד עם ${seatingInfo.pages} עמודים עבור ${seatingInfo.students} תלמידים.`;$('seatingFileList').textContent='';$('seatingSuccess').hidden=false;$('seatingStatus').textContent='הפקת סידורי הישיבה הסתיימה בהצלחה.'}
  catch(e){$('seatingError').hidden=false;$('seatingError').textContent=e.message;$('seatingStatus').textContent='הפקת סידורי הישיבה נכשלה.'}
  finally{seatingBusy=false;$('makeSeatingPlans').disabled=false}
};
$('openSeatingOutput').onclick=async()=>{try{await api('/open-output',{})}catch(e){$('seatingError').hidden=false;$('seatingError').textContent=e.message}};

$('addNote').onclick=addNoteRow;document.querySelectorAll('input[name=grade]').forEach(x=>x.onchange=()=>{updateGradeDisplay();invalidatePdf();controls()});
$('makePdf').onclick=async()=>{
  try{const grade=selectedGrade();if(!grade)throw Error('יש לבחור שכבת מבחן.');const notes=collectNotes();pdfBusy=true;envelopeControls();error('');$('pdfSuccess').hidden=true;$('pdfStatus').textContent='מכין דפי מעטפות…';pdfInfo=await api('/envelopes',{grade,notes});$('pdfDetails').textContent=`${pdfInfo.rooms} חדרים · ${pdfInfo.students} נבחנים · ${pdfInfo.pages} עמודים · נשמר גם ליד קובץ ה־classlist`;$('pdfSuccess').hidden=false;$('pdfStatus').textContent='הפקת הקובץ הסתיימה בהצלחה.'}
  catch(e){error(e.message);$('pdfStatus').textContent='הפקת דפי המעטפות נכשלה.'}
  finally{pdfBusy=false;controls()}
};
$('openOutput').onclick=async()=>{try{await api('/open-output',{})}catch(e){error(e.message)}};
$('exit').onclick=async()=>{if(!confirm('לסגור את האפליקציה המקומית? פתחו קודם את תיקיית הפלט ושמרו את הקבצים במקום הרצוי.'))return;try{await api('/shutdown',{})}finally{window.close()}};

setInterval(()=>api('/heartbeat').catch(()=>{}),15000);api('/heartbeat').catch(()=>{});

updateGradeDisplay();updateSingleDeskInfo();addNoteRow();setSchoolMode();loadSchedule();controls();

function examPayload(){
  return {examName:$('examName').value.trim(),schedule:readSchedule(),middleGrade:middleGrade()};
}
let roster=[];
function openExam(exam){
  roster=exam.students;
  $('examHeading').textContent=exam.name;
  $('examStamp').textContent='עדכון אחרון • '+exam.updated;
  $('studentQuery').value='';
  searchExam();
  $('examDialog').showModal();
  $('studentQuery').focus();
}
function showStudent(s){
  const status=!s.active?'אינו משתתף במבחן':!s.room?'משתתף ללא שיבוץ':!s.physical?'משתתף • טרם הוזן חדר פיזי':'משתתף במבחן';
  const tags=[];
  if(s.extra)tags.push('תוספת זמן '+s.extra+'%');
  if(['כן','1','X'].includes(s.enlargement))tags.push('הגדלת שאלון');
  if(['כן','1','X'].includes(s.reading))tags.push('הקראה');
  if(s.reduced)tags.push('חדר מצומצם');
  if(s.separate)tags.push('חדר נפרד');
  const fields=[['כיתת אם',s.class],['מורה',s.teacher],['יחידות / הקבצה',s.unit],['מספר מעטפה',s.room],['חדר פיזי',s.physical]];
  if(s.start)fields.push(['התחלה',s.start],['סיום אישי',s.end]);
  if(s.seat)fields.push(['מקום ישיבה',s.seat]);
  $('studentCard').innerHTML='<h3>'+esc(s.name)+'</h3><strong>'+status+'</strong><dl>'+
    fields.map(([label,value])=>'<div><dt>'+label+'</dt><dd>'+esc(value||'—')+'</dd></div>').join('')+
    '</dl><div class="exam-tags">'+(tags.length?tags.map(t=>'<b>'+esc(t)+'</b>').join(''):'אין התאמות רשומות')+'</div>';
}
function searchExam(){
  const clean=v=>v.replace(/[\s״׳"'־-]/g,'').toLowerCase();
  const q=clean($('studentQuery').value);
  $('studentCard').replaceChildren();$('matches').replaceChildren();
  const found=q?roster.filter(s=>[s.name,s.class,s.id].some(v=>clean(v).includes(q))):[];
  $('matchCount').textContent=!q?'':!found.length?'לא נמצאו תלמידים':found.length===1?'':'נמצאו '+found.length+' תלמידים • בחרו תלמיד';
  if(found.length===1)showStudent(found[0]);
  else for(const s of found){
    const button=document.createElement('button');
    button.textContent=s.name+' • '+s.class+' • '+s.id.slice(-4);
    button.onclick=()=>showStudent(s);
    $('matches').append(button);
  }
}
$('studentQuery').oninput=searchExam;
$('closeExam').onclick=()=>$('examDialog').close();
$('examDialog').onclose=()=>{roster=[];$('studentQuery').value='';searchExam()};
$('reopenExam').onclick=()=>$('examFile').click();
$('examFile').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  e.target.value='';
  try{$('databaseError').hidden=true;openExam(await api('/open-exam',file,true))}
  catch(err){$('databaseError').hidden=false;$('databaseError').textContent=err.message}
};
$('saveExam').onclick=$('liveSearch').onclick=async e=>{
  const search=e.currentTarget.id==='liveSearch';
  try{
    const saved=await api('/save-exam',examPayload());
    $('scheduleSaveStatus').textContent='הזמנים נשמרו בגיליון זמני בחינה בקובץ '+saved.filename;
    if(search)openExam(await api('/current-exam',{}));
  }catch(err){$('scheduleSaveStatus').textContent=err.message}
};
$('roomSearch').onclick=$('seatSearch').onclick=async e=>{
  const payload=e.currentTarget.id==='roomSearch'?{...examPayload(),roomLabels:Object.fromEntries(roomMapInputs().map(input=>[input.dataset.room,input.value]))}:{};
  try{openExam(await api('/current-exam',payload))}catch(err){alert(err.message)}
};
$('managementPdf').onclick=()=>$('supervisionFile').click();
$('supervisionFile').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  e.target.value='';
  try{
    $('managementPdf').disabled=true;
    $('managementStatus').textContent='מפיק דוח ניהול…';
    const info=await api('/management-pdf',{...examPayload(),roomLabels:collectRoomLabels(),file:await fileToBase64(file)});
    $('managementStatus').textContent='דוח הניהול נשמר בתיקיית הדוחות • '+info.filename;
    await api('/open-output',{});
  }catch(err){$('managementStatus').textContent=err.message}
  finally{updateRoomMapControls()}
};
