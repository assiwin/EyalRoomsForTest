"""Synthetic regression for the student matrix, accommodation import, and all-row updates."""
import io
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from database_import import (_files, _read_sheet, _strings, import_database,
                             parse_bagrut_accommodations_workbook, parse_teacher_workbook)
import engine
import exam_management
from database_import import original_homerooms

MAIN = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'


def cell(ref, value):
    if value is None:
        return ''
    return f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'


def row(number, values):
    return f'<row r="{number}">' + ''.join(cell(f'{col}{number}', value) for col, value in values.items()) + '</row>'


def workbook(sheets):
    names = ''.join(f'<sheet name="{name}" sheetId="{i}" r:id="rId{i}"/>'
                    for i, (name, _) in enumerate(sheets, 1))
    links = ''.join(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>'
                    for i in range(1, len(sheets) + 1))
    overrides = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
                        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                        for i in range(1, len(sheets) + 1))
    data = {
        'xl/workbook.xml': f'<workbook xmlns="{MAIN}" xmlns:r="{REL}"><sheets>{names}</sheets></workbook>',
        'xl/_rels/workbook.xml.rels': f'<Relationships xmlns="{PKG}">{links}</Relationships>',
        '[Content_Types].xml': f'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">{overrides}</Types>',
    }
    for i, (_, rows) in enumerate(sheets, 1):
        data[f'xl/worksheets/sheet{i}.xml'] = f'<worksheet xmlns="{MAIN}"><sheetData>{rows}</sheetData></worksheet>'
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w') as archive:
        for name, content in data.items():
            archive.writestr(name, content)
    return buffer.getvalue()


def classlist(rows):
    header = row(1, {'A': 'תעודת זהות', 'B': 'שם תלמיד', 'C': 'כיתה', 'D': 'תוספת זמן',
                     'E': 'הגדלה', 'F': 'הקראה', 'G': 'מורה', 'H': 'יחידות', 'I': 'חדר', 'J': 'משתתף',
                     'K': 'בר אילן', 'L': 'מצומצם', 'M': 'נפרד'})
    return workbook([('dbase', header + rows), ('ניהול', row(1, {'A': 'ניהול'}))])


def student_matrix(records):
    header = row(3, {'CT': 'מתמטיקה 4 יח יב1-יב10 מורה בדיקה [42]'})
    content = ''.join(row(i + 4, {'B': sid, 'C': name, 'E': 'י', 'F': '1', 'CT': mark})
                      for i, (sid, name, mark) in enumerate(records))
    return workbook([('נתוני תלמידים', header + content)])


def accommodations(records, enlargement_header='הגדלת שאלון הבחינה', reading_header='הקראת שאלון במתמטיקה'):
    header = row(3, {'B': 'תעודת זהות', 'F': 'תוספת זמן 25%', 'G': enlargement_header,
                     'H': reading_header, 'I': 'כיתה מצומצמת', 'J': 'חדר נפרד'})
    content = ''.join(row(i + 4, {'B': sid, **values}) for i, (sid, values) in enumerate(records))
    return workbook([('התאמות', header + content)])


def bagrut_accommodations(records):
    header = row(3, {'B': 'תעודת זהות', 'F': 'מקצוע', 'I': 'קוד התאמה'})
    content = ''.join(row(i + 4, {'B': sid, 'F': subject, 'I': code})
                      for i, (sid, subject, code) in enumerate(records))
    return workbook([('התאמות בגרות', header + content)])


# Initial import omits students without a math X and reports them in LOG.
base_blank = classlist('')
student_file = student_matrix([('101', 'כהן א', 'X'), ('102', 'לוי ב', '')])
accommodation_file = accommodations([('101', {'F': 'X', 'G': 'X', 'H': 'X', 'I': 'X', 'J': 'X'})])
created, meta = import_database(base_blank, student_file, accommodation_file, 'new', 'classlist.xlsx')
_, files = _files(created)
rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert [rows[i]['A'] for i in (2,)] == ['101']
assert rows[2]['G'] == 'מורה בדיקה' and rows[2]['H'] == '4' and rows[2]['J'] == '1'
assert rows[2]['C'] == 'י1'
assert rows[2]['D'] == '25' and rows[2]['E'] == rows[2]['F'] == 'כן'
assert rows[2]['L'] == rows[2]['M'] == '1'
assert meta['logEntries'] == 1 and meta['students'] == 2
log = _read_sheet(files['xl/worksheets/sheet3.xml'], _strings(files))
assert log[2]['C'] == '102'  # successful accommodations are not listed on initial load

# Accommodation columns use the exact corrected header wording.
old_header_output, _ = import_database(
    base_blank, student_matrix([('111', 'בדיקה', 'X')]),
    accommodations([('111', {'G': 'X', 'H': 'X'})], 'הגדלת שאלון בחינה', 'מתמטיקה והקראה'),
    'new', 'classlist.xlsx')
_, files = _files(old_header_output)
old_header_rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert old_header_rows[2].get('E', '') == old_header_rows[2].get('F', '') == ''
new_header_rows = rows
assert new_header_rows[2]['E'] == new_header_rows[2]['F'] == 'כן'

# Ministry Bagrut rows are accumulated by student, filtered to mathematics,
# and the strongest extra-time code wins regardless of row order.
bagrut_file = bagrut_accommodations([
    ('201', 'מתמטיקה 4 יחידות', '5'), ('201', 'מתמטיקה שאלון נוסף', '56'),
    ('201', 'מתמטיקה', '57'), ('201', 'מתמטיקה', '6'), ('201', 'מתמטיקה', '27'),
    ('201', 'מתמטיקה', '17'), ('201', 'מתמטיקה', '35'), ('201', 'מתמטיקה', '9'),
    ('202', 'מתמטיקה', '5'), ('203', 'אנגלית', '57'), ('204', 'מתמטיקה', '999'),
])
bagrut, _, bagrut_fields, math_rows, recognized_rows = parse_bagrut_accommodations_workbook(bagrut_file)
assert bagrut['201'] == {'D': '50', 'F': 'כן', 'M': '1', 'L': '1', 'E': 'כן'}
assert bagrut['202'] == {'D': '25'} and '203' not in bagrut and '204' not in bagrut
assert bagrut_fields == {'D', 'E', 'F', 'L', 'M'} and math_rows == 10 and recognized_rows == 9

# Existing D is never downgraded, unrelated fields stay untouched, and both
# initial load and update write Bagrut changes into LOG.
initial_bagrut, initial_meta = import_database(
    base_blank, student_matrix([('201', 'תלמיד א', 'X'), ('202', 'תלמיד ב', 'X')]),
    bagrut_file, 'new', 'classlist.xlsx', bagrut_accommodations=True)
_, files = _files(initial_bagrut)
initial_rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert initial_rows[2]['D'] == '50' and initial_rows[2]['E'] == initial_rows[2]['F'] == 'כן'
assert initial_rows[2]['L'] == initial_rows[2]['M'] == '1' and initial_rows[3]['D'] == '25'
assert initial_meta['bagrutMathRows'] == 10 and initial_meta['bagrutRecognizedRows'] == 9
assert initial_meta['logEntries'] >= 2
initial_log = _read_sheet(files['xl/worksheets/sheet3.xml'], _strings(files))
assert any('התאמות בגרות' in row.get('B', '') for row in initial_log.values())

existing_bagrut = classlist(row(2, {'A': '201', 'B': 'תלמיד א', 'D': '33', 'E': 'כן', 'G': 'מורה', 'H': '4', 'J': '0'}))
updated_bagrut, _ = import_database(existing_bagrut, b'', bagrut_file, 'update', 'classlist.xlsx', bagrut_accommodations=True)
_, files = _files(updated_bagrut)
updated_rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert updated_rows[2]['D'] == '50' and updated_rows[2]['E'] == 'כן'  # no downgrade, absent code preserved
assert updated_rows[2]['F'] == 'כן' and updated_rows[2]['L'] == updated_rows[2]['M'] == '1'
updated_log = _read_sheet(files['xl/worksheets/sheet3.xml'], _strings(files))
assert any('עדכון התאמות בגרות' in row.get('B', '') for row in updated_log.values())

# During an update, blank accommodation cells clear stale values from dbase and are logged.
stale_base = classlist(row(2, {'A': '115', 'B': 'תלמיד בדיקה', 'D': '25', 'E': 'כן', 'F': 'כן',
                              'G': 'מורה', 'H': '4', 'J': '1', 'L': '1', 'M': '1'}))
cleared, clear_meta = import_database(stale_base, b'', accommodations([('115', {})]), 'update', 'classlist.xlsx')
_, files = _files(cleared)
clear_rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert all(clear_rows[2].get(column, '') == '' for column in ('D', 'E', 'F', 'L', 'M'))
clear_log = _read_sheet(files['xl/worksheets/sheet3.xml'], _strings(files))
assert clear_meta['logEntries'] == 1 and clear_log[2]['B'] == 'עדכון התאמות'
assert 'בוטל/הוסר' in clear_log[2]['E']

# Initial load sorts by teacher, study units, then student name.
multi_headers = row(3, {'CT': 'מתמטיקה 5 יח יב1 מורה ב', 'CU': 'מתמטיקה 3 יח יב1 מורה א',
                        'CV': 'מתמטיקה 4 יח יב1 מורה א'})
multi_students = ''.join([
    row(4, {'B': '203', 'C': 'זד', 'E': 'י', 'F': '1', 'CT': 'X'}),
    row(5, {'B': '202', 'C': 'בית', 'E': 'י', 'F': '1', 'CU': 'X'}),
    row(6, {'B': '201', 'C': 'אלף', 'E': 'י', 'F': '1', 'CV': 'X'}),
])
sorted_file, _ = import_database(base_blank, workbook([('נתוני תלמידים', multi_headers + multi_students)]), b'', 'new', 'classlist.xlsx')
_, files = _files(sorted_file)
sorted_rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert [sorted_rows[i]['A'] for i in (2, 3, 4)] == ['202', '201', '203']

# Mabar class recognition comes from the exact class code in the math heading.
# A range that contains class 5 stays a regular 3-unit group.
mbar_headers = row(3, {'CT': 'מתמטיקה 3 יח יא5 מורה מבר',
                       'CU': 'מתמטיקה 3 יח יא1-יא6 מורה רגילה'})
mbar_students = row(4, {'B': '501', 'C': 'תלמיד מב"ר', 'E': 'יא', 'F': '5', 'CT': 'X'}) + row(
    5, {'B': '502', 'C': 'תלמיד בטווח', 'E': 'יא', 'F': '5', 'CU': 'X'})
mbar_matrix = workbook([('נתוני תלמידים', mbar_headers + mbar_students)])
mbar_parsed, _ = parse_teacher_workbook(mbar_matrix)
assert [(item['id'], item['teacher'], item['unit']) for item in mbar_parsed] == [
    ('501', 'מורה', 'מב"ר'), ('502', 'מורה רגילה', '3')]
mbar_initial, _ = import_database(base_blank, mbar_matrix, b'', 'new', 'classlist.xlsx')
_, mbar_files = _files(mbar_initial)
mbar_rows = _read_sheet(mbar_files['xl/worksheets/sheet1.xml'], _strings(mbar_files))
assert mbar_rows[2]['H'] == 'מב"ר' and mbar_rows[2]['G'] == 'מורה'
assert mbar_rows[3]['H'] == '3' and mbar_rows[3]['G'] == 'מורה רגילה'
mbar_book = engine.read_book(mbar_initial)
assert [student['unit'] for student in mbar_book['participants']] == ['מב"ר', '3']
mbar_result = engine.solve(mbar_book, {
    'normal': 29, 'maximum': 32, 'percent': 30, 'level': 16, 'limit': 25,
    'singleDesk': False, 'reducedRooms': 0, 'extraTimePolicy': 'regularTogether'})
assert mbar_result['matrix']['unitTotals']['מב"ר'] == 1
mbar_updated, _ = import_database(mbar_initial, mbar_matrix, b'', 'update', 'classlist.xlsx')
_, mbar_files = _files(mbar_updated)
mbar_rows = _read_sheet(mbar_files['xl/worksheets/sheet1.xml'], _strings(mbar_files))
assert mbar_rows[2]['H'] == 'מב"ר' and mbar_rows[3]['H'] == '3'

# Reading-accommodation students can be moved to one or two dedicated rooms.
# Use the supplied updated class list to check real dbase parsing and room order.
from pathlib import Path
real_fixture = Path(__file__).resolve().parents[1] / 'classlist_updated.xlsx'
if real_fixture.exists():
    real_book = engine.read_book(real_fixture.read_bytes())
    assert real_book['readingCount'] == 16
    assert len(real_book['participants']) == 354
    real_cfg = {'normal':29, 'maximum':32, 'percent':30, 'level':16, 'limit':25,
                'singleDesk':False, 'reducedRooms':1, 'readingRooms':1,
                'extraTimePolicy':'regularTogether'}
    real_result = engine.solve(real_book, real_cfg)
    reading_rooms = [item for item in real_result['rooms'] if item['kind'].startswith('הקראה ')]
    reduced_rooms = [item for item in real_result['rooms'] if item['kind'].startswith('מצומצם ')]
    dedicated_rooms = [item for item in real_result['rooms'] if item['kind'].startswith('כיתה ')]
    assert len(reading_rooms) == len(reduced_rooms) == len(dedicated_rooms) == 1
    assert dedicated_rooms[0]['room'] < reading_rooms[0]['room'] < reduced_rooms[0]['room']
    assigned_readers = {real_result['assignments'][s['row']] for s in real_book['participants']
                        if s.get('reading') == 'כן' and not s.get('separate')}
    assert assigned_readers == {reading_rooms[0]['room']}
    assert real_result['matrix']['roomKinds'][reading_rooms[0]['room']-1] == 'הקראה 1'
    assert real_result['matrix']['roomTotals'][reading_rooms[0]['room']-1] == 16
    print('Reading-room assignment with classlist_updated.xlsx OK', real_result['total'])

# Room rules use Mabar as the solver category, while accepting legacy 3a rows.
def rule_students(count3, count_mbar, unit_mbar='מב"ר'):
    students = []
    for unit, count, teacher in [('3', count3, 'מורה 3'), (unit_mbar, count_mbar, 'מורה מב"ר')]:
        for i in range(count):
            index = len(students)
            students.append({'row': index + 2, 'id': str(700000 + index),
                             'name': f'תלמיד {unit} {i}', 'class': 'יא1', 'extra_time': '',
                             'enlargement': '', 'reading': '', 'teacher': teacher, 'unit': unit,
                             'assigned': '', 'active': True, 'future_reduced': False,
                             'reduced': False, 'separate': False, 'flags': [], 'problematic': False})
    return {'participants': students}

rule_cfg = {'normal': 29, 'maximum': 32, 'percent': 30, 'level': 16, 'limit': 25,
            'singleDesk': False, 'reducedRooms': 0, 'extraTimePolicy': 'regularTogether'}
for legacy_unit in ('מב"ר', '3א'):
    regular_result = engine.solve(rule_students(8, 8, legacy_unit), rule_cfg)
    for room in regular_result['rooms']:
        assert not ('3' in room['units'] and 'מב"ר' in room['units']), room['units']

    single_result = engine.solve(rule_students(7, 7, legacy_unit), {**rule_cfg, 'singleDesk': True})
    assert single_result['total'] == 2, single_result['total']
    for room in single_result['rooms']:
        assert room['units'].get('3', 0) + room['units'].get('מב"ר', 0) <= 13, room['units']

# A grade-7 teacher name gets a suffix only when that teacher also teaches a 3-unit class.
headers = row(3, {'CT': 'מתמטיקה 3 יח י7 מורה א [1]', 'CU': 'מתמטיקה 4 יח יב3 מורה א [2]'})
marked = row(4, {'B': '201', 'C': 'תלמיד', 'E': 'י', 'F': '7', 'CT': 'X'})
parsed, _ = parse_teacher_workbook(workbook([('matrix', headers + marked)]))
assert parsed[0]['teacher'] == 'מורה א' and parsed[0]['class'] == 'י7'
headers = row(3, {'CT': 'מתמטיקה 3 יח י7 מורה א [1]', 'CU': 'מתמטיקה 3 יח יב3 מורה א [2]'})
parsed, _ = parse_teacher_workbook(workbook([('matrix', headers + marked)]))
assert parsed[0]['teacher'] == 'מורה אי7'

# A group spanning the dedicated class can omit the level in its header.
headers = row(3, {'CT': 'מתמטיקה יב6-יב7 מורה א [1]',
                  'CU': 'מתמטיקה - מב״ר יב5 מורה א [2]'})
marked = ''.join(
    row(i, {'B': str(i), 'C': 'תלמיד בדיקה', 'E': 'יב', 'F': str(homeroom), col: 'X'})
    for i, homeroom, col in [(4, 6, 'CT'), (5, 7, 'CT'), (6, 5, 'CU')]
)
parsed, _ = parse_teacher_workbook(workbook([('matrix', headers + marked)]))
assert [(s['class'], s['teacher'], s['unit']) for s in parsed] == [
    ('יב7', 'מורה א', '3'), ('יב7', 'מורה א', '3'), ('יב5', 'מורה א', 'מב"ר')
]

assert parsed[0]['homeClass'] == 'יב6'

source = workbook([('matrix', headers + marked)])
moved, _ = import_database(classlist(''), source, b'', 'new', 'classlist.xlsx')
assert original_homerooms(moved) == {('4', 'יב7'): 'יב6'}
moved, _ = import_database(moved, b'', accommodations([('4', {'F': 'X'})]),
                           'update', 'classlist.xlsx')
assert original_homerooms(moved) == {('4', 'יב7'): 'יב6'}
schedule = {key: {'start': '08:00', 'duration': 90} for key in exam_management.HIGH}
saved = exam_management.save_exam(moved, 'בדיקה', schedule, None, {})
view = {s['id']: s for s in exam_management.student_view(saved)['students']}
assert view['4']['class'] == 'יב6' and view['5']['class'] == 'יב7'
normal = workbook([('matrix', row(3, {'CT': 'מתמטיקה 3 יח יב6 מורה א'}) + marked)])
restored, _ = import_database(moved, normal, b'', 'update', 'classlist.xlsx')
assert not original_homerooms(restored)

# Update every record including blank/zero J; preserve J and report unmatched rows.
base = classlist(
    row(2, {'A': '101', 'B': 'שם ישן', 'C': 'י1', 'G': 'מורה ישן', 'H': '3', 'J': '1'})
    + row(3, {'A': '102', 'B': 'כהן ב', 'C': 'י1', 'G': 'מורה ישן', 'H': '3'})
    + row(4, {'A': '103', 'B': 'כהן ג', 'C': 'י1', 'G': 'מורה ישן', 'H': '3', 'J': '0', 'L': '1'})
    + row(5, {'A': '104', 'B': 'ישן ד', 'C': 'י1', 'G': 'מורה ישן', 'H': '3'}))

# A teacherless update preserves an existing assignment and is logged without an accommodation duplicate.
teacherless_update, _ = import_database(base, student_matrix([('101', 'כהן א', '')]),
                                        accommodations([('999', {'F': 'X'})]), 'update', 'classlist.xlsx')
_, files = _files(teacherless_update)
updated_rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert updated_rows[2]['G'] == 'מורה ישן'
log_rows = _read_sheet(files['xl/worksheets/sheet3.xml'], _strings(files))
assert log_rows[2]['C'] == '101' and log_rows[2]['B'] == 'חסר שיבוץ מתמטיקה'
updated, update_meta = import_database(
    base, student_matrix([('101', 'כהן א', 'X'), ('102', 'כהן ב', 'X'), ('103', 'כהן ג', 'X'), ('105', 'חדש ה', 'X')]),
    accommodations([('103', {'F': 'X'})]), 'update', 'classlist.xlsx')
_, files = _files(updated)
rows = _read_sheet(files['xl/worksheets/sheet1.xml'], _strings(files))
assert [rows[i]['A'] for i in range(2, 6)] == ['101', '102', '103', '104']
assert rows[2]['G'] == rows[3]['G'] == rows[4]['G'] == 'מורה בדיקה'
assert [rows[i].get('J', '') for i in (2, 3, 4, 5)] == ['1', '', '0', '']
assert rows[5]['B'] == 'ישן ד' and rows[4].get('L', '') == ''
assert update_meta['dbaseRecords'] == 4 and update_meta['dbaseNonParticipants'] == 3
assert update_meta['matchedNonParticipants'] == 2 and update_meta['updatedNonParticipants'] == 2
assert update_meta['unmatchedRecords'] == 1 and update_meta['unmatchedNonParticipants'] == 1
assert 'xl/worksheets/sheet3.xml' in files  # a fresh LOG sheet was added

# An accommodations-only update works even when the source contains no checked accommodations.
empty_accommodation_file = accommodations([('102', {})])
only_accommodations, only_meta = import_database(base, b'', empty_accommodation_file, 'update', 'classlist.xlsx')
assert only_meta['studentFileLoaded'] is False and only_meta['accommodationFileLoaded'] is True
assert only_meta['accommodationStudents'] == 0

# Bad dbase rows must still be rejected instead of silently skipped or collapsed.
bad = classlist(row(2, {'B': 'תלמיד בלי מזהה', 'J': '0'}))
try:
    import_database(bad, student_matrix([('101', 'כהן א', 'X')]), b'', 'update', 'classlist.xlsx')
except ValueError as error:
    assert 'שורה 2' in str(error) and 'תעודת זהות' in str(error)
else:
    raise AssertionError('A dbase student without an ID was silently omitted')

duplicate = classlist(row(2, {'A': '101', 'B': 'תלמיד ראשון'}) + row(3, {'A': '101', 'B': 'תלמיד נוסף', 'J': '0'}))
try:
    import_database(duplicate, student_matrix([('101', 'כהן א', 'X')]), b'', 'update', 'classlist.xlsx')
except ValueError as error:
    assert 'כפולה' in str(error) and '2' in str(error) and '3' in str(error)
else:
    raise AssertionError('Duplicate dbase IDs were silently collapsed')

print('Synthetic import/update checks passed: all dbase rows, J preservation, accommodations, and LOG entries.')
