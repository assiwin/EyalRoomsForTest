import json, os, sys, io, secrets, threading, traceback, webbrowser, multiprocessing as mp, time, base64, subprocess
from datetime import datetime
from pathlib import Path
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, unquote
import exam_management as exam
from engine import read_book, solve, write_book, restore_result
from envelopes import create_envelopes_pdf
from matrix_pdf import create_matrix_pdf
from schedule_pdf import create_schedule_pdf
from teacher_reports import create_teacher_reports, _validate_room_labels
from reading_list import create_reading_list_pdf
from workbook_management import read_management, update_management
from database_import import import_database
from seating_plan import create_seating_plans

DEBUG = os.environ.get('EXAM_ROOM_DEBUG') == '1'

def work(conn,book,config,target):
    try:conn.send({'ok':True,'result':solve(book,config,target)})
    except Exception as e:conn.send({'ok':False,'error':str(e) or 'בדיקת תקינות נכשלה. לא נוצר קובץ.'})
    finally:conn.close()

def main():
    base=Path(getattr(sys,'_MEIPASS',Path(__file__).parent))
    app_dir=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else Path(__file__).resolve().parent
    fallback_output_dir=app_dir/'Output'
    token=secrets.token_urlsafe(32);lock=threading.RLock();state={'process':None,'book':None,'result':None,'output':None,'baseTotal':None,'databaseOutput':None,'databaseName':None,'databaseBaseData':None,'databaseBaseName':None,'databaseBasePath':None,'sourcePath':None,'sourceDir':None,'generatedWorkbookPath':None,'envelope':None,'envelopePath':None,'envelopeMeta':None,'matrixPdf':None,'matrixPdfPath':None,'matrixPdfMeta':None,'schedulePdfPath':None,'teacherReportsZip':None,'teacherReportsZipPath':None,'teacherReportsDir':None,'teacherReportsMeta':None,'readingList':None,'readingListPath':None,'seatingPlansPdf':None,'seatingPlansPdfPath':None,'seatingPlansMeta':None,'management':{'roomLabels':{}},'lastHeartbeat':time.monotonic(),'heartbeatStarted':False}
    def cancel():
        p=state.get('process')
        if p is not None:
            if p.is_alive():p.terminate()
            p.join(timeout=2);state['process']=None
            state['conn'].close()
    def current_output_dir():
        return Path(state.get('sourceDir') or fallback_output_dir)
    def generated_workbook_path(source_path):
        source=Path(source_path);stem=source.stem+'_v16' if source.stem.endswith('_updated') else source.stem+'_updated'
        return source.with_name(stem+source.suffix)
    def persist_workbook(data):
        target=state.get('generatedWorkbookPath')
        if target:
            target=Path(target);target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(data)
            return str(target)
        return ''
    def snapshot(source, payload, positions=None):
        saved = exam.read_exam(source) or {}
        name = str(payload.get('examName') or '').strip() or saved.get('name') or Path(state['name']).stem
        schedule = payload.get('schedule') or saved.get('schedule')
        if positions is None:
            positions = saved.get('positions', {})
        return exam.save_exam(source, name[:64], schedule, state['book'].get('middle_grade'), positions)

    def choose_excel_file():
        if os.name!='nt':raise ValueError('בחירת נתיב מקור זמינה בגרסת Windows.')
        script=("$OutputEncoding=[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new();"
                "Add-Type -AssemblyName System.Windows.Forms;"
                "$d=New-Object System.Windows.Forms.OpenFileDialog;"
                "$d.Filter='Excel files (*.xlsx;*.xlsm)|*.xlsx;*.xlsm';"
                "$d.Multiselect=$false;"
                "if($d.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK){Write-Output $d.FileName}")
        result=subprocess.run(['powershell.exe','-NoProfile','-STA','-WindowStyle','Hidden','-Command',script],
                              capture_output=True,text=True,encoding='utf-8',errors='replace')
        if result.returncode!=0:raise ValueError('לא ניתן לפתוח את חלון בחירת הקובץ.')
        value=(result.stdout or '').replace('\ufeff','').strip()
        return Path(value) if value else None
    def activate_book(data,name,source_path=None,middle_grade=None):
        cancel()
        book=read_book(data,middle_grade);management=read_management(data);restored_result=None
        if all(str(student.get('assigned','')).strip() for student in book['participants']):
            try:restored_result=restore_result(book)
            except ValueError:restored_result=None
        cleaned=update_management(data);base_total=restored_result.get('total') if restored_result else None
        source=Path(source_path).resolve() if source_path else fallback_output_dir/Path(name).name
        if not source_path:source.parent.mkdir(parents=True,exist_ok=True)
        state['sourcePath']=str(source_path) if source_path else '';state['sourceDir']=str(source.parent);state['generatedWorkbookPath']=str(generated_workbook_path(source))
        state.update(data=cleaned,book=book,name=Path(name).name,management=management,result=restored_result,output=cleaned if restored_result else None,baseTotal=base_total,baseResult=restored_result,baseOutput=cleaned if restored_result else None,seatingPlansPdf=None,seatingPlansPdfPath=None,seatingPlansMeta=None)
        saved = exam.read_exam(data)
        if saved and saved['grade'] != middle_grade:
            saved = None
        return {'examName':saved['name'] if saved else Path(name).stem,'schedule':saved['schedule'] if saved else None,'records':len(book['records']),'participants':len(book['participants']),'special':book['special'],'reducedCount':book.get('reducedCount',0),'separateCount':book.get('separateCount',0),'readingCount':book.get('readingCount',0),'extraTimeCandidates':book.get('extraTimeCandidates',[]),'dedicated':book['dedicated'],'management':management,'restoredResult':restored_result,'baseTotal':base_total,'grade':'','filename':Path(name).name,'sourceDir':state.get('sourceDir')}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,format,*args):
            if DEBUG:super().log_message(format,*args)
        def send(self,status,body,ctype='application/json; charset=utf-8'):
            if isinstance(body,dict):body=json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.send_header('X-Content-Type-Options','nosniff');self.end_headers();self.wfile.write(body)
        def auth(self):
            if self.headers.get('X-App-Token')!=token:self.send(403,{'error':'גישה לא מורשית.'});return False
            return True
        def valid_host(self):
            if self.headers.get('Host')!=f'127.0.0.1:{server.server_port}':
                self.send(403,{'error':'Host not allowed'});return False
            return True
        def do_GET(self):
            if not self.valid_host():return
            path=urlparse(self.path).path
            if path=='/':
                # Local bootstrap page; mutating requests require per-run token and same-origin access.
                self.send(200,(base/'web/index.html').read_text(encoding='utf8').replace('__TOKEN__',token).encode(),'text/html; charset=utf-8');return
            if path in ['/style.css','/ui.js','/app_icon.png']:
                content_type='image/png' if path.endswith('.png') else 'text/css; charset=utf-8' if path.endswith('.css') else 'text/javascript; charset=utf-8'
                self.send(200,(base/'web'/path[1:]).read_bytes(),content_type);return
            if not self.auth():return
            with lock:
                if path=='/status':
                    p=state.get('process')
                    if p is not None:
                        if state['conn'].poll():
                            msg=state['conn'].recv();p.join(timeout=1);state['process']=None;state['conn'].close()
                            if msg['ok']:
                                try:
                                    result=msg['result'];output=write_book(state['data'],state['book'],result);output=update_management(output,room_labels={});output=snapshot(output,state['runExam'],{});persist_workbook(output);state['management']={'roomLabels':{}};report={key:value for key,value in result.items() if key!='assignments'};report_target=current_output_dir()/'room-assignment-report.json';report_target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8');state['result']=result;state['output']=output;state['envelope']=None;state['envelopePath']=None;state['envelopeMeta']=None;state['matrixPdf']=None;state['matrixPdfPath']=None;state['matrixPdfMeta']=None;state['teacherReportsZip']=None;state['teacherReportsZipPath']=None;state['teacherReportsDir']=None;state['teacherReportsMeta']=None
                                    if state['isBase']:state['baseTotal']=result['total'];state['baseResult']=result;state['baseOutput']=output
                                except Exception as e:msg={'ok':False,'error':'שמירת הפלט נכשלה: '+str(e)}
                            if not msg['ok']:state['error']=msg['error']
                        elif not p.is_alive():p.join();state['process']=None;state['error']='החישוב הופסק ללא תוצאה. ניתן לנסות שוב.'
                    self.send(200,{'busy':state['process'] is not None,'result':state['result'],'baseTotal':state['baseTotal'],'error':state.get('error')});return
                if path=='/heartbeat':
                    state['lastHeartbeat']=time.monotonic();state['heartbeatStarted']=True;self.send(200,{'ok':True});return
            self.send(404,{'error':'לא נמצאה תוצאה.'})
        def do_POST(self):
            if not self.valid_host():return
            if not self.auth():return
            try:
                length=int(self.headers.get('Content-Length',0))
                if not 0<=length<=60_000_000:raise ValueError('הבקשה גדולה מדי. כל קובץ מוגבל ל־20 MB.')
                raw=self.rfile.read(length);path=urlparse(self.path).path
                with lock:
                    if path=='/select-database-base':
                        selected=choose_excel_file()
                        if not selected:self.send(200,{'cancelled':True});return
                        if selected.suffix.lower() not in ('.xlsx','.xlsm'):raise ValueError('נדרש קובץ XLSX או XLSM.')
                        data=selected.read_bytes()
                        if not data or len(data)>20_000_000:raise ValueError('קובץ classlist חייב להיות עד 20 MB.')
                        state.update(databaseBaseData=data,databaseBaseName=selected.name,databaseBasePath=str(selected),
                                     sourcePath=str(selected),sourceDir=str(selected.parent),generatedWorkbookPath=str(generated_workbook_path(selected)))
                        self.send(200,{'filename':selected.name,'path':str(selected)});return
                    if path=='/select-classlist':
                        selected=choose_excel_file()
                        if not selected:self.send(200,{'cancelled':True});return
                        if selected.suffix.lower() not in ('.xlsx','.xlsm'):raise ValueError('נדרש קובץ XLSX או XLSM.')
                        data=selected.read_bytes()
                        if not data or len(data)>20_000_000:raise ValueError('קובץ classlist חייב להיות עד 20 MB.')
                        payload=json.loads(raw or b'{}')
                        self.send(200,activate_book(data,selected.name,selected,payload.get('middleGrade')));return
                    if path=='/use-database-output':
                        if not state.get('databaseOutput'):raise ValueError('אין קובץ classlist מעודכן להמשך.')
                        self.send(200,activate_book(state['databaseOutput'],state['databaseName'],state.get('databaseBasePath'),state.get('databaseMiddleGrade')));return
                    if path=='/database-import':
                        payload=json.loads(raw or b'{}');mode=payload.get('mode')
                        bagrut_accommodation=payload.get('bagrutAccommodation',False)
                        if type(bagrut_accommodation) is not bool:raise ValueError('בחירת סוג קובץ ההתאמות אינה תקינה.')
                        base_data=state.get('databaseBaseData');base_name=state.get('databaseBaseName')
                        try:
                            student_data=base64.b64decode(payload.get('studentData',''),validate=True) if payload.get('studentData') else b''
                            accommodation_data=base64.b64decode(payload.get('accommodationData',''),validate=True) if payload.get('accommodationData') else b''
                        except Exception:raise ValueError('לא ניתן לקרוא את אחד מקובצי הקלט.')
                        if not base_data or not base_name:raise ValueError('יש לבחור קובץ classlist.')
                        if any(len(value)>20_000_000 for value in (student_data,accommodation_data)):raise ValueError('כל קובץ קלט מוגבל ל־20 MB.')
                        output,meta=import_database(base_data,student_data,accommodation_data,mode,base_name,
                                                    bagrut_accommodations=bagrut_accommodation,middle_grade=payload.get('middleGrade'))
                        state.update(databaseOutput=output,databaseName=base_name,databaseMiddleGrade=payload.get('middleGrade'))
                        saved=persist_workbook(output)
                        self.send(200,{**meta,'filename':base_name,'savedPath':saved});return
                    if path=='/upload':
                        name=unquote(self.headers.get('X-Filename','input.xlsx'))
                        if Path(name).suffix.lower() not in ['.xlsm','.xlsx']:raise ValueError('נדרש קובץ XLSX או XLSM.')
                        self.send(200,activate_book(raw,name,middle_grade=self.headers.get('X-Middle-Grade')));return
                    if path=='/run':
                        if not state['book']:raise ValueError('יש לטעון קובץ תחילה.')
                        if state['process'] is not None:raise ValueError('חישוב כבר פועל.')
                        payload=json.loads(raw);c=payload['settings'];mode=payload.get('mode','base');target=None
                        if mode!='base':
                            if not state['baseTotal']:raise ValueError('נדרש שיבוץ בסיס.')
                            if c!=state['baseResult']['settings']:raise ValueError('ההגדרות השתנו. יש לחשב שיבוץ בסיס חדש.')
                            delta=payload.get('delta');op=payload.get('op')
                            if type(delta) is not int or delta<1 or op not in ['add','remove']:raise ValueError('מספר החדרים לשינוי אינו תקין.')
                            target=state['baseTotal']+(delta if op=='add' else -delta)
                        else:state.update(result=None,output=None,baseTotal=None,envelope=None,envelopePath=None,envelopeMeta=None,matrixPdf=None,matrixPdfPath=None,matrixPdfMeta=None,teacherReportsZip=None,teacherReportsZipPath=None,teacherReportsDir=None,teacherReportsMeta=None)
                        recv,send=mp.Pipe(duplex=False);p=mp.Process(target=work,args=(send,state['book'],c,target));p.start();send.close();state.update(process=p,conn=recv,isBase=mode=='base',error=None,runExam=payload)
                        self.send(200,{'started':True});return
                    if path=='/cancel':cancel();state['error']=None;self.send(200,{'ok':True});return
                    if path=='/invalidate':cancel();state.update(result=None,output=None,baseTotal=None,error=None,envelope=None,envelopePath=None,envelopeMeta=None,matrixPdf=None,matrixPdfPath=None,matrixPdfMeta=None,teacherReportsZip=None,teacherReportsZipPath=None,teacherReportsDir=None,teacherReportsMeta=None);self.send(200,{'ok':True});return
                    if path=='/reset':
                        cancel()
                        if not state['baseTotal']:raise ValueError('אין שיבוץ בסיס.')
                        persist_workbook(state['baseOutput'])
                        state['management']=read_management(state['baseOutput'])
                        state.update(result=state['baseResult'],output=state['baseOutput'],error=None,envelope=None,envelopePath=None,envelopeMeta=None,matrixPdf=None,matrixPdfPath=None,matrixPdfMeta=None,teacherReportsZip=None,teacherReportsZipPath=None,teacherReportsDir=None,teacherReportsMeta=None);self.send(200,{'ok':True});return
                    if path=='/matrix-pdf':
                        if state.get('process') is not None:raise ValueError('יש להמתין לסיום החישוב.')
                        if not state.get('result'):raise ValueError('נדרש שיבוץ תקין לפני הפקת המטריצה.')
                        pdf,meta=create_matrix_pdf(state['result'],base)
                        current_output_dir().mkdir(parents=True,exist_ok=True)
                        stamp=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                        target=current_output_dir()/f'teachers_rooms_matrix_{stamp}.pdf';target.write_bytes(pdf)
                        state.update(matrixPdf=pdf,matrixPdfPath=target,matrixPdfMeta=meta)
                        self.send(200,{**meta,'filename':target.name,'path':str(target)});return
                    if path=='/open-exam':
                        if len(raw)>20_000_000:raise ValueError('קובץ גדול מדי.')
                        self.send(200,exam.student_view(raw));return
                    if path=='/current-exam':
                        payload=json.loads(raw)
                        if 'roomLabels' in payload:
                            labels={int(k):v.strip() for k,v in payload['roomLabels'].items() if v.strip()}
                            if len(set(labels.values()))!=len(labels):raise ValueError('מספר חדר כפול.')
                            updated=snapshot(update_management(state['output'],labels),payload)
                            persist_workbook(updated)
                            state.update(output=updated,management={'roomLabels':labels})
                        self.send(200,exam.student_view(state.get('output') or state['data']));return
                    if path=='/management-pdf':
                        if state.get('process') or not state.get('result'):
                            raise ValueError('יש להשלים את השיבוץ.')
                        payload=json.loads(raw)
                        supervision=base64.b64decode(payload['file'],validate=True)
                        if len(supervision)>20_000_000:raise ValueError('קובץ השגחה גדול מדי.')
                        labels=_validate_room_labels(state['result'],{int(k):v for k,v in payload['roomLabels'].items()})
                        updated=snapshot(update_management(state['output'],labels),payload)
                        saved=exam.read_exam(updated)
                        pdf=exam.report(state['book'],state['result'],supervision,saved['schedule'],saved['name'],base)
                        persist_workbook(updated)
                        state.update(output=updated,management={'roomLabels':labels})
                        target=current_output_dir()/datetime.now().strftime('exam_management_%Y-%m-%d_%H-%M-%S.pdf')
                        target.write_bytes(pdf)
                        self.send(200,{'filename':target.name});return
                    if path in ('/schedule-pdf','/save-exam'):
                        if not state.get('book') or state.get('process'):
                            raise ValueError('יש לטעון קובץ ולהמתין לסיום החישוב.')
                        updated=snapshot(state.get('output') or state['data'],json.loads(raw))
                        saved_path=persist_workbook(updated)
                        state['output']=updated
                        if path=='/save-exam':
                            self.send(200,{'filename':Path(saved_path).name});return
                        payload=json.loads(raw or b'{}');pdf,meta=create_schedule_pdf(payload.get('schedule'),base,payload.get('middleGrade'))
                        current_output_dir().mkdir(parents=True,exist_ok=True)
                        stamp=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                        target=current_output_dir()/f'exam_times_{stamp}.pdf';target.write_bytes(pdf)
                        state['schedulePdfPath']=target
                        if os.name=='nt':os.startfile(str(current_output_dir()))
                        else:webbrowser.open(current_output_dir().resolve().as_uri())
                        self.send(200,{**meta,'filename':target.name,'path':str(target)});return
                    if path=='/teacher-reports':
                        if state.get('process') is not None:raise ValueError('יש להמתין לסיום החישוב.')
                        if not state.get('book') or not state.get('result'):raise ValueError('נדרש שיבוץ תקין לפני הפקת דוחות המורים.')
                        payload=json.loads(raw or b'{}');labels=payload.get('roomLabels')
                        if not isinstance(labels,dict):raise ValueError('יש להזין את מספרי חדרי הבחינה.')
                        try:room_labels={int(key):value for key,value in labels.items()}
                        except (TypeError,ValueError):raise ValueError('מיפוי מספרי חדרי הבחינה אינו תקין.')
                        archive,reports,meta=create_teacher_reports(state['book'],state['result'],room_labels,base)
                        reading_pdf,reading_meta=create_reading_list_pdf(state['book'],state['result'],room_labels,base)
                        current_output_dir().mkdir(parents=True,exist_ok=True)
                        stamp=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                        report_dir=current_output_dir()
                        for report_name,report_data in reports.items():(report_dir/report_name).write_bytes(report_data)
                        reading_target=report_dir/'reading_list.pdf';reading_target.write_bytes(reading_pdf)
                        zip_target=report_dir/f'teacher_reports_{stamp}.zip';zip_target.write_bytes(archive)
                        source=state.get('output') or state['data'];updated=snapshot(update_management(source,room_labels=room_labels),payload)
                        persist_workbook(updated);state['management']['roomLabels']=room_labels;state.update(output=updated,teacherReportsZip=archive,teacherReportsZipPath=zip_target,teacherReportsDir=report_dir,teacherReportsMeta=meta,readingList=reading_pdf,readingListPath=reading_target)
                        self.send(200,{**meta,**reading_meta,'filename':zip_target.name,'readingFilename':reading_target.name,'path':str(report_dir)});return
                    if path=='/seating-plans':
                        if state.get('process') is not None:raise ValueError('יש להמתין לסיום החישוב.')
                        if not state.get('book') or not state.get('result'):raise ValueError('נדרש שיבוץ תקין לפני הפקת סידורי ישיבה.')
                        labels=state.get('management',{}).get('roomLabels') or {}
                        if not labels:raise ValueError('יש להשלים תחילה את מספרי החדרים ולהפיק את דוחות המורים.')
                        pdf,meta=create_seating_plans(state['book'],state['result'],labels,base)
                        current_output_dir().mkdir(parents=True,exist_ok=True);stamp=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                        target=current_output_dir()/f'seating_plans_{stamp}.pdf';target.write_bytes(pdf)
                        updated=snapshot(state['output'],{},meta.pop('positions'))
                        persist_workbook(updated)
                        state['output']=updated
                        state.update(seatingPlansPdf=pdf,seatingPlansPdfPath=target,seatingPlansMeta=meta)
                        self.send(200,{**meta,'filename':target.name,'path':str(target)});return
                    if path=='/envelopes':
                        if state.get('process') is not None:raise ValueError('יש להמתין לסיום החישוב.')
                        if not state.get('book') or not state.get('result'):raise ValueError('נדרש שיבוץ תקין לפני הפקת מעטפות.')
                        payload=json.loads(raw);grade=payload.get('grade');notes=payload.get('notes',[])
                        pdf,meta=create_envelopes_pdf(state['book'],state['result'],grade,notes,base)
                        current_output_dir().mkdir(parents=True,exist_ok=True)
                        stamp=datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                        target=current_output_dir()/f'exam_envelopes_{stamp}.pdf';target.write_bytes(pdf)
                        state.update(envelope=pdf,envelopePath=target,envelopeMeta=meta)
                        self.send(200,{**meta,'filename':target.name,'path':str(target)});return
                    if path=='/open-output':
                        target=current_output_dir();target.mkdir(parents=True,exist_ok=True)
                        if os.name=='nt':os.startfile(str(target))
                        else:webbrowser.open(target.resolve().as_uri())
                        self.send(200,{'ok':True,'path':str(target)});return
                    if path=='/shutdown':cancel();self.send(200,{'ok':True});threading.Thread(target=server.shutdown,daemon=True).start();return
                self.send(404,{'error':'פעולה לא מוכרת.'})
            except (ValueError,KeyError,AssertionError) as e:self.send(400,{'error':str(e) or 'נתוני בקשה לא תקינים.'})
            except Exception as e:
                if DEBUG:
                    traceback.print_exc()
                    self.send(500,{'error':f'{type(e).__name__}: {e}'})
                else:self.send(500,{'error':'הפעולה נכשלה. נסו לטעון מחדש את הקובץ.'})
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    def heartbeat_watch():
        while True:
            time.sleep(10)
            if state.get('heartbeatStarted') and time.monotonic()-state.get('lastHeartbeat',0)>120:
                threading.Thread(target=server.shutdown,daemon=True).start();return
    threading.Thread(target=heartbeat_watch,daemon=True).start()
    url=f'http://127.0.0.1:{server.server_port}/';print('Exam Room App: '+url,flush=True)
    if '--no-browser' not in sys.argv:threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    finally:cancel();server.server_close()

if __name__=='__main__':mp.freeze_support();main()
