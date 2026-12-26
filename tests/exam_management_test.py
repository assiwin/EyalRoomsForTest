"""Offline exam QA with synthetic records only."""
from pathlib import Path
from accommodations_pending import workbook, classlist
import database_import as db
import exam_management as exam
from engine import read_book, write_book
from workbook_management import update_management
from seating_plan import create_seating_plans

BASE = Path(__file__).resolve().parent.parent
pending = 'הגדלת שאלון הבחינה - טרם\u200f\n אושר'
data = workbook([('matrix', {3:{'G':pending},4:{'B':'111','G':'X'}})])
assert db.parse_accommodations_workbook(data)[0]['111'] == {}
data = workbook([('codes', {4:{'B':'111','F':'מתמטיקה','I':'9','K':pending}})])
assert not db.parse_bagrut_accommodations_workbook(data)[0]
watch = workbook([('teachers', {1:{'A':'מורה','B':'חדר','D':'סוג חדר'},
                               2:{'A':'מורה א','B':'121','D':'2'},
                               3:{'A':'מורה ב','B':'122','D':'1'}})])
assert [n for n,_ in exam.supervision(watch,{1,2})[1]] == [2,1]
for grade, group in [(None,'3א'),('ז','ז1'),('ח','א'),('ט','א2')]:
    levels = exam.schedule_levels(grade) if grade else exam.HIGH
    schedule = {k:dict(start='08:45',duration=100) for k in levels}
    if grade:
        source = workbook([('class', {3:{'G':pending,'H':'תוספת זמן 25%'},
            4:{'B':f'מתמטיקה {group} מורה א','C':'111','D':'תלמיד א','E':grade,'F':'1','G':'X','H':'X'}})])
        data,_ = db.import_database(classlist(),source,b'','new','classlist.xlsx',middle_grade=grade)
    else:
        headers = dict(zip('ABCDEFGHIJKLMN',list('ABCDEFGHIJKLMN')))
        data = workbook([('dbase',{1:headers,2:{'A':'111','B':'תלמיד א','C':'יא1','D':'25','G':'מורה א','H':group,'J':'1'},
                                    3:{'A':'222','B':'תלמיד ב','C':'יא1','J':'0'}}),('ניהול',{1:{}})])
    book = read_book(data,grade)
    result = {'assignments':{book['participants'][0]['row']:1},'matrix':{'rooms':[1]},
              'rooms':[{'room':1,'kind':'רגיל'}],'settings':{'capacity':34}}
    before = exam.student_view(exam.save_exam(data,'בדיקה',schedule,grade,{}))
    assert not before['students'][0]['room']
    if not grade:
        assert not before['students'][1]['active']
    data = update_management(write_book(data,book,result),{1:'122'})
    _,meta = create_seating_plans(book,result,{1:'122'},BASE)
    data = exam.save_exam(data,'בדיקה',schedule,grade,meta['positions'])
    data = exam.save_exam(data,'עדכון',schedule,grade,exam.read_exam(data)['positions'])
    view = exam.student_view(data)
    s = view['students'][0]
    assert s['end']=='10:50' and s['physical']=='122' and s['seat'] and not s['enlargement']
    assert view['name']=='עדכון' and s['room']==1
    pdf = exam.report(book,result,watch,schedule,'בדיקה',BASE)
    assert pdf.startswith(b'%PDF-') and pdf.count(b'/Type /Page\n') == 1
print('Exam management, seating, time and report checks passed.')
