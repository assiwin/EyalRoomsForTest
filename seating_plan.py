"""Assign students to 32 classroom seats and create one multi-page landscape PDF."""
import io
import math
import re
import zipfile
from collections import Counter

import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import lil_matrix
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Table, TableStyle

from envelopes import _clean, _p, _register_fonts, _visual
from teacher_reports import _validate_room_labels


ROWS, COLUMNS = 4, 8
SEATS = [(row, column) for row in range(ROWS) for column in range(COLUMNS)]


def _category(unit):
    return '3' if _clean(unit) in ('3', '3א', 'מב"ר') else _clean(unit)


def _conflicts():
    pairs = set()
    for index, (row, column) in enumerate(SEATS):
        for other, (row2, column2) in enumerate(SEATS):
            if other <= index:
                continue
            beside = row == row2 and abs(column - column2) == 1
            diagonal = abs(row - row2) == 1 and abs(column - column2) == 1
            if beside or diagonal:
                pairs.add((index, other))
    return sorted(pairs)


CONFLICTS = _conflicts()


def arrange_room(students):
    if not students or len(students) > 32:
        raise ValueError('סידור מקומות ישיבה דורש בין תלמיד אחד ל־32 תלמידים בחדר.')
    count = len(students)
    variable_count = count * 32 + 16
    X = lambda student, seat: student * 32 + seat
    Y = lambda table: count * 32 + table
    constraints = []
    def add(values, low, high): constraints.append((values, low, high))

    for student in range(count):
        add({X(student, seat): 1 for seat in range(32)}, 1, 1)
        if students[student].get('problematic'):
            add({X(student, seat): 1 for seat, (row, _) in enumerate(SEATS) if row == 0}, 1, 1)
    for seat in range(32):
        add({X(student, seat): 1 for student in range(count)}, 0, 1)
    for table in range(16):
        row, pair = divmod(table, 4)
        seats = [row * 8 + pair * 2, row * 8 + pair * 2 + 1]
        occupancy = {X(student, seat): 1 for student in range(count) for seat in seats}
        add({**occupancy, Y(table): -2}, -np.inf, 0)
        add({**occupancy, Y(table): -1}, 0, np.inf)
    categories = sorted({_category(student.get('unit')) for student in students})
    for category in categories:
        members = [index for index, student in enumerate(students) if _category(student.get('unit')) == category]
        for left, right in CONFLICTS:
            values = {}
            for student in members:
                values[X(student, left)] = 1
                values[X(student, right)] = 1
            add(values, 0, 1)

    matrix = lil_matrix((len(constraints), variable_count)); lower=[]; upper=[]
    for row, (values, low, high) in enumerate(constraints):
        for column, value in values.items(): matrix[row, column] = value
        lower.append(low); upper.append(high)
    objective = np.zeros(variable_count)
    # First maximize occupied tables. Then prefer front tables and wall seats.
    for table in range(16):
        table_row, pair = divmod(table, 4)
        objective[Y(table)] = -100 + table_row * 2 + pair * .01
    for student in range(count):
        for seat, (row, column) in enumerate(SEATS):
            objective[X(student, seat)] = row * .03
            if column in (1, 6): objective[X(student, seat)] += .01
    result = milp(objective, integrality=np.ones(variable_count),
                  bounds=Bounds(np.zeros(variable_count), np.ones(variable_count)),
                  constraints=LinearConstraint(matrix.tocsr(), lower, upper),
                  options={'time_limit': 25, 'mip_rel_gap': 0})
    if result.x is None:
        raise ValueError('לא נמצא סידור מקומות שעומד בכל כללי ההפרדה בחדר.')
    values = np.rint(result.x).astype(int)
    arranged = [None] * 32
    for student in range(count):
        selected = next((seat for seat in range(32) if values[X(student, seat)]), None)
        if selected is None: raise ValueError('בדיקת סידור המקומות נכשלה.')
        arranged[selected] = students[student]
    _validate_arrangement(arranged, students)
    return arranged


def _validate_arrangement(arranged, students):
    placed = [student for student in arranged if student]
    if len(placed) != len(students) or len({student['row'] for student in placed}) != len(students):
        raise ValueError('בדיקת שלמות סידור המקומות נכשלה.')
    for index, student in enumerate(arranged):
        if student and student.get('problematic') and SEATS[index][0] != 0:
            raise ValueError('תלמיד המסומן לישיבה קדמית לא שובץ בשורה הראשונה.')
    for left, right in CONFLICTS:
        if arranged[left] and arranged[right] and _category(arranged[left]['unit']) == _category(arranged[right]['unit']):
            raise ValueError('בדיקת הפרדת יחידות בסידור המקומות נכשלה.')


def arrange_middle_room(students, grade, capacity, single_desk):
    """Place each group at most once per double desk in grades 8 and 9."""
    desk_count = (capacity + 1) // 2
    columns = max(4, math.ceil(math.sqrt(desk_count)))
    rows = math.ceil(desk_count / columns)
    capacity_per_desk = 1 if single_desk else 2
    members = {}
    for student in students:
        category = '' if grade == 'ז' else student['unit']
        key = (category, bool(student.get('problematic')))
        members.setdefault(key, []).append(student)
    keys = list(members)
    bounds = np.full(len(keys) * desk_count, capacity_per_desk, dtype=float)
    entries = []
    for index, key in enumerate(keys):
        entries.append(({index * desk_count + desk: 1 for desk in range(desk_count)},
                        len(members[key]), len(members[key])))
        if key[1]:
            bounds[index * desk_count + columns:(index + 1) * desk_count] = 0
    for desk in range(desk_count):
        entries.append(({index * desk_count + desk: 1 for index in range(len(keys))}, 0, capacity_per_desk))
        if grade != 'ז' and not single_desk:
            for category in {key[0] for key in keys}:
                entries.append(({index * desk_count + desk: 1 for index, key in enumerate(keys)
                                 if key[0] == category}, 0, 1))
    matrix = lil_matrix((len(entries), len(bounds)))
    for index, (values, _, _) in enumerate(entries):
        for column, value in values.items():
            matrix[index, column] = value
    result = milp(np.tile(np.arange(desk_count), len(keys)), integrality=np.ones(len(bounds)),
                  bounds=Bounds(0, bounds),
                  constraints=LinearConstraint(matrix.tocsr(), [row[1] for row in entries],
                                               [row[2] for row in entries]),
                  options={'time_limit': 15})
    if result.x is None:
        raise ValueError('לא נמצא סידור מקומות שעומד בכללי הישיבה בחדר החטיבה.')
    desks = [[] for _ in range(desk_count)]
    amounts = np.rint(result.x).astype(int).reshape(len(keys), desk_count)
    for index, key in enumerate(keys):
        start = 0
        for desk, amount in enumerate(amounts[index]):
            desks[desk].extend(members[key][start:start + amount])
            start += amount
    if (sum(map(len, desks)) != len(students) or any(len(desk) > capacity_per_desk for desk in desks)
            or (grade != 'ז' and any(len({s['unit'] for s in desk}) != len(desk) for desk in desks))):
        raise ValueError('בדיקת סידור מקומות בחטיבה נכשלה.')
    arranged = [student for desk in desks for student in (desk + [None, None])[:2]]
    return arranged, rows, columns, desk_count


def _seat_text(student, style, middle_grade=None):
    if not student: return _p('', style)
    unit = student.get('unit', '')
    if middle_grade and middle_grade != 'ז':
        unit = f'הקבצה {unit}'
    elif not middle_grade:
        unit = f'{unit} יח׳'
    return _p(f"{student.get('name', '')}\n{unit}", style)


def _draw_room(canvas, room, physical_room, arranged, font_base,
               middle_grade=None, rows=ROWS, columns=4, desk_count=16):
    _register_fonts(font_base)
    page = landscape(A4);width, height = page
    normal = ParagraphStyle('seat-normal', fontName='EnvelopeHebrew', fontSize=8.2,
                            leading=10, alignment=TA_CENTER)
    header = ParagraphStyle('seat-header', fontName='EnvelopeHebrewBold', fontSize=12,
                            leading=14, alignment=TA_CENTER)
    title = f'חדר {room}  |  חדר בחינה {physical_room}'
    teacher = Table([[_p(title, header)]], colWidths=[86 * mm], rowHeights=[15 * mm])
    teacher.setStyle(TableStyle([('GRID',(0,0),(-1,-1),1.2,colors.black),('VALIGN',(0,0),(-1,-1),'MIDDLE')]))
    tw, th = teacher.wrapOn(canvas, width, height)
    teacher.drawOn(canvas, (width - tw) / 2, height - 22 * mm - th)

    gap = (5 if middle_grade else 9) * mm
    table_width = min(61 * mm, (width - 22 * mm - (columns - 1) * gap) / columns)
    left = (width - (columns * table_width + (columns - 1) * gap)) / 2
    top = height - 48 * mm
    row_gap = (4 if middle_grade else 8) * mm
    seat_height = min(22 * mm, (top - 11 * mm - (rows - 1) * row_gap) / rows)
    for row in range(rows):
        y = top - row * (seat_height + row_gap) - seat_height
        for pair in range(columns):
            desk_number = row * columns + pair
            if desk_number >= desk_count:
                break
            x = left + (columns - 1 - pair) * (table_width + gap)
            first = desk_number * 2
            data = [[_seat_text(arranged[first + 1], normal, middle_grade),
                     _seat_text(arranged[first], normal, middle_grade)]]
            desk = Table(data, colWidths=[table_width / 2] * 2, rowHeights=[seat_height])
            desk.setStyle(TableStyle([('GRID',(0,0),(-1,-1),1,colors.HexColor('#222222')),
                                      ('VALIGN',(0,0),(-1,-1),'MIDDLE'),('ALIGN',(0,0),(-1,-1),'CENTER'),
                                      ('LEFTPADDING',(0,0),(-1,-1),2),('RIGHTPADDING',(0,0),(-1,-1),2)]))
            desk.wrapOn(canvas, table_width, seat_height);desk.drawOn(canvas, x, y)


def create_seating_plans(book, result, room_labels, font_base):
    labels = _validate_room_labels(result, room_labels)
    assignments = result.get('assignments') or {}
    excluded = {'מצומצם 1', 'מצומצם 2', 'נפרד'}
    eligible = [room for room in result.get('rooms', []) if room.get('kind') not in excluded]
    if not eligible: raise ValueError('לא נמצאו חדרים רגילים להפקת סידור מקומות.')
    by_room = {int(room['room']): [] for room in eligible}
    for student in book.get('participants', []):
        room = assignments.get(student['row'])
        if room in by_room: by_room[int(room)].append(student)

    _register_fonts(font_base)
    from reportlab.pdfgen.canvas import Canvas
    output = io.BytesIO();canvas = Canvas(output, pagesize=landscape(A4), pageCompression=1)
    canvas.setTitle('סידורי מקומות ישיבה');canvas.setAuthor('אסי וינברגר')
    details=[]
    positions = {}
    grade = book.get('middle_grade')
    for room in sorted(by_room):
        if grade:
            settings = result['settings']
            arranged, rows, columns, count = arrange_middle_room(
                by_room[room], grade, settings['capacity'], settings.get('singleDesk', False))
            _draw_room(canvas, room, labels[room], arranged, font_base, grade, rows, columns, count)
        else:
            arranged = arrange_room(by_room[room])
            _draw_room(canvas, room, labels[room], arranged, font_base)
        for index, student in enumerate(arranged):
            if student:
                row, desk = divmod(index // 2, columns if grade else 4)
                side = 'ימין' if index % 2 == 0 else 'שמאל'
                positions[student['id']] = (room, f'שורה {row+1} מהלוח, שולחן {desk+1} מימין, צד {side}')
        canvas.showPage()
        details.append({'room':room,'physicalRoom':labels[room],'students':len(by_room[room]),
                        'units':dict(Counter(student['unit'] for student in by_room[room]))})
    canvas.save();value=output.getvalue()
    if not value.startswith(b'%PDF-') or len(value)<1000:raise ValueError('יצירת קובץ סידורי הישיבה נכשלה.')
    return value, {'positions':positions,'rooms':len(by_room),'pages':len(by_room),
                   'students':sum(len(items) for items in by_room.values()),'details':details}

