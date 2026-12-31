"""Offline exam snapshot. dbase and ניהול remain the source of assignments and labels."""
import io
import re
from collections import Counter, defaultdict
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Table, TableStyle

from database_import import _files, _strings, _sheet_paths, _read_sheet, _column_number, _write, original_homerooms
from engine import extra_percent, read_book, unit_kind
from envelopes import _p, _register_fonts, _visual
from middle_school import schedule_levels
from schedule_pdf import EXTRAS, _end_time, _validate_schedule
from workbook_management import (_worksheet_path, _new_sheet, _inline_cell,
                                 MAIN_NS, read_management)

SHEET = 'זמני בחינה'
HIGH = {'3a': 'מב״ר', '3': '3', '4': '4', '5': '5'}


def level(unit):
    return '3a' if unit_kind(unit) == 'מב"ר' else unit


def times(schedule, grade):
    levels = schedule_levels(grade) if grade else HIGH
    clean = _validate_schedule(schedule, levels)
    rows = [['רמה', 'התחלה', 'דקות', 'סיום רגיל', '25%', '33%', '50%']]
    for key, label in levels.items():
        item = clean[key]
        rows.append([label, item['start'], str(item['duration'])] +
                    [_end_time(**item, extra=e) for e in EXTRAS])
    return rows


def save_exam(data, name, schedule, grade, positions):
    infos, files = _files(data)
    path = _worksheet_path(files, SHEET)
    if path:
        if _read_sheet(files[path], _strings(files)).get(1, {}).get('A') != 'שם המבחן':
            raise ValueError('קיים גיליון זמני בחינה בתבנית אחרת. יש לשנות את שמו לפני השמירה.')
    else:
        path = _new_sheet(files, SHEET)
    rows = [['שם המבחן', name, 'עודכן', datetime.now().strftime('%d/%m/%Y %H:%M:%S'),
             'חטיבה', grade or '']] + times(schedule, grade)
    rows += [['תעודת זהות', 'מעטפה', 'מקום ישיבה']]
    rows.extend([sid, room, seat] for sid, (room, seat) in positions.items())
    body = []
    for i, row in enumerate(rows, 1):
        cells = ''.join(_inline_cell(f'{col}{i}', v) for col, v in zip('ABCDEFG', row))
        body.append(f'<row r="{i}">{cells}</row>')
    files[path] = (f'<worksheet xmlns="{MAIN_NS}"><sheetViews><sheetView rightToLeft="1" workbookViewId="0"/>'
                   '</sheetViews><cols><col min="1" max="1" width="20" customWidth="1"/>'
                   '<col min="2" max="3" width="42" customWidth="1"/>'
                   '<col min="4" max="7" width="23" customWidth="1"/></cols>'
                   '<sheetData>' + ''.join(body) + '</sheetData></worksheet>').encode()
    return _write(infos, files)


def read_exam(data):
    _, files = _files(data)
    path = _worksheet_path(files, SHEET)
    if not path:
        return None
    rows = _read_sheet(files[path], _strings(files))
    meta = rows.get(1, {})
    if meta.get('A') != 'שם המבחן':
        return None
    grade = meta.get('F') or None
    levels = schedule_levels(grade) if grade else HIGH
    by_label = {row.get('A'): row for i, row in rows.items() if 3 <= i < 3+len(levels)}
    try:
        schedule = {k: {'start': by_label[v]['B'], 'duration': int(by_label[v]['C'])}
                    for k, v in levels.items()}
        positions = {row['A']: (int(row['B']), row['C']) for i, row in rows.items()
                     if i > 3+len(levels) and row.get('A')}
    except (KeyError, ValueError):
        raise ValueError('מבנה גיליון זמני הבחינה אינו תקין.')
    return dict(name=meta['B'], updated=meta['D'], grade=grade,
                schedule=_validate_schedule(schedule, levels), positions=positions)


def student_view(data):
    exam = read_exam(data)
    if not exam:
        raise ValueError('יש לבחור קובץ classlist מעודכן הכולל גיליון זמני בחינה.')
    book = read_book(data, exam['grade'])
    labels = read_management(data)['roomLabels']
    homerooms = original_homerooms(data) if not exam['grade'] else {}
    students = []
    for s in book['records']:
        if exam['grade'] and not re.fullmatch(exam['grade'] + r'\d+', s['class']):
            continue
        room = int(float(s['assigned'])) if s['active'] and re.fullmatch(r'\d+(?:\.0+)?', s['assigned']) else None
        seat_room, seat = exam['positions'].get(s['id'], (None, ''))
        slot = exam['schedule'].get('ז' if exam['grade'] == 'ז' else level(s['unit']))
        extra = extra_percent(s['extra_time']) or 0
        item = {k: s[k] for k in ('name','class','teacher','id','active','enlargement','reading','reduced','separate')}
        item['class'] = homerooms.get((s['id'], s['class']), s['class'])
        item.update(room=room, physical=labels.get(room), extra=extra,
                    unit=HIGH.get(level(s['unit']), s['unit']),
                    seat=seat if room and room == seat_room else '')
        if s['active'] and slot:
            item.update(start=slot['start'], end=_end_time(**slot, extra=extra))
        students.append(item)
    return dict(name=exam['name'], updated=exam['updated'], students=students, grade=exam['grade'])


def supervision(data, rooms):
    _, files = _files(data)
    rows = _read_sheet(files[_sheet_paths(files)[0][1]], _strings(files))
    rows = [r for _, r in sorted(rows.items()) if any(r.values())]
    columns = sorted({k for r in rows for k, v in r.items() if v}, key=_column_number)
    candidates = []
    for col in columns:
        values = [r.get(col, '') for r in rows]
        numbers = [int(v) for v in values if re.fullmatch(r'\d{1,2}', v) and 1 <= int(v) <= 30]
        if not numbers or len(numbers) != len(set(numbers)) or not rooms.issubset(numbers):
            continue
        header = ' '.join(v for v in values if not v.isdigit())
        score = ('מעטפ' in header, set(numbers) == rooms, set(numbers) == set(range(1,len(numbers)+1)))
        candidates.append((score, col))
    candidates.sort(reverse=True)
    if not candidates or len(candidates)>1 and candidates[0][0] == candidates[1][0]:
        raise ValueError('לא נמצאה עמודת מעטפות חד־משמעית. יש לוודא שכל מספר מעטפה מופיע פעם אחת בקובץ ההשגחה.')
    key = candidates[0][1]
    first = next(i for i, r in enumerate(rows) if r.get(key,'').isdigit())
    headers = [rows[first-1].get(c,'') if first else c for c in columns]
    index = columns.index(key)
    if 'מעטפ' not in headers[index]:
        headers[index] = 'מעטפה\n' + headers[index]
    items = []
    for row in rows[first:]:
        raw = row.get(key, '')
        if not raw.isdigit() or not 1 <= int(raw) <= 30:
            raise ValueError('מספר מעטפה חסר או שגוי באחת משורות ההשגחה.')
        items.append((int(raw), [row.get(c,'') for c in columns]))
    return headers, items


def report(book, result, data, schedule, name, base):
    grade = book.get('middle_grade')
    counts = defaultdict(Counter)
    for s in book['participants']:
        counts[result['assignments'][s['row']]][level(s['unit'])] += 1
    groups = (sorted({k for c in counts.values() for k in c}) if grade == 'ז'
              else list(schedule_levels(grade) if grade else HIGH))
    headers, items = supervision(data, set(counts))
    grid = [[HIGH.get(g,g) for g in groups] + headers]
    for room, values in items:
        grid.append([str(counts[room][g]) for g in groups] + values)
    timing = list(zip(*times(schedule, grade)))
    _register_fonts(base)
    out = io.BytesIO()
    width, height = landscape(A4)
    canvas = Canvas(out, pagesize=(width,height))
    canvas.setTitle('דוח ניהול מבחן')
    normal = ParagraphStyle('regular', fontName='EnvelopeHebrew', fontSize=9, leading=11, alignment=TA_CENTER)
    bold = ParagraphStyle('bold', parent=normal, fontName='EnvelopeHebrewBold')

    def table(rows, weights, highlight=0):
        widths = [w*(width-44)/sum(weights) for w in weights]
        cells = [[_p(v, bold if not i or j < highlight else normal) for j,v in enumerate(row)][::-1]
                 for i,row in enumerate(rows)]
        style = [('GRID',(0,0),(-1,-1),.4,colors.HexColor('#a7bdca')),
                 ('VALIGN',(0,0),(-1,-1),'MIDDLE'),
                 ('ROWBACKGROUNDS',(0,1),(-1,-1),[colors.white, colors.HexColor('#f1f6fa')]),
                 ('LEFTPADDING',(0,0),(-1,-1),2), ('RIGHTPADDING',(0,0),(-1,-1),2)]
        if highlight:
            style.append(('BACKGROUND',(-highlight,1),(-1,-1),colors.HexColor('#def3ef')))
        style.append(('BACKGROUND',(0,0),(-1,0),colors.HexColor('#c7def1')))
        t = Table(cells,colWidths=widths[::-1],style=TableStyle(style))
        return t, t.wrapOn(canvas,width,height)[1]

    weights = [max(4,len(g)+1) for g in groups]
    weights += [min(18,max(7,max(map(len,col)))) for col in list(zip(*grid))[len(groups):]]
    top, h1 = table(grid, weights, len(groups))
    bottom, h2 = table(timing,[1.4]+[1]*(len(timing[0])-1))
    scale = min(1,(height-64)/(h1+h2+28))
    canvas.setFillColor(colors.HexColor('#17324d'))
    title = _visual('ניהול מבחן • '+name)
    size = min(15, (width-44)/canvas.stringWidth(title, 'EnvelopeHebrewBold', 1))
    canvas.setFont('EnvelopeHebrewBold',size)
    canvas.drawRightString(width-22,height-29,title)
    canvas.translate((width-(width-44)*scale)/2,height-42)
    canvas.scale(scale,scale)
    top.drawOn(canvas,0,-h1)
    canvas.setFont('EnvelopeHebrewBold',11)
    canvas.drawRightString(width-44,-h1-19,_visual('זמני הבחינה ושעות סיום לפי תוספת זמן'))
    bottom.drawOn(canvas,0,-h1-28-h2)
    canvas.save()
    return out.getvalue()
