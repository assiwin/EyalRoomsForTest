"""Middle-school grades, math groups and room allocation."""
import math
import re
from collections import Counter, defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import lil_matrix

GRADES = ('ז', 'ח', 'ט')
GROUPS = {
    'ח': ('מדעית', 'מוגברת', 'א', 'ב'),
    'ט': ('מדעית', 'מוגברת', 'א1', 'א2', 'ב'),
}
CONFLICTS = {'ח': (('מדעית', 'מוגברת'),),
             'ט': (('מדעית', 'מוגברת'), ('א1', 'א2'))}


def group_valid(grade, group):
    return bool(re.fullmatch(r'ז\d+', group)) if grade == 'ז' else group in GROUPS[grade]


def schedule_levels(grade):
    if grade == 'ז':
        return {'ז': 'שכבה ז׳'}
    return {group: f'הקבצה {group}' for group in GROUPS[grade]}


def solve_rooms(book, settings, target=None):
    grade = book['middle_grade']
    capacity = settings.get('capacity')
    limit = settings.get('limit')
    single = settings.get('singleDesk', False)
    reduced_count = settings.get('reducedRooms', 0)
    if (type(capacity) is not int or not 2 <= capacity <= 100
            or type(limit) is not int or not 1 <= limit <= 25
            or type(single) is not bool
            or type(reduced_count) is not int or reduced_count not in (0, 1, 2)):
        raise ValueError('הגדרות החדרים של החטיבה אינן תקינות.')
    desks = (capacity + 1) // 2
    participants = book['participants']
    regular, separate, reduced = [], [], []
    for student in participants:
        if student.get('separate'):
            separate.append(student)
        elif student.get('reduced'):
            reduced.append(student)
        else:
            regular.append(student)
    if reduced and not 1 <= reduced_count <= len(reduced):
        raise ValueError('יש לבחור חדר מצומצם אחד או שניים בהתאם למספר התלמידים.')
    reduced_count = reduced_count if reduced else 0
    if len(separate) > capacity or len(reduced) > capacity * reduced_count:
        raise ValueError('תלמידי החדרים המיוחדים חורגים מהקיבולת שהוגדרה.')
    special_count = bool(separate) + reduced_count
    regular_capacity = desks if single else capacity
    if target is not None and (type(target) is not int or not 0 <= target - special_count <= limit):
        raise ValueError('מספר החדרים הרגילים המבוקש מחוץ לטווח.')
    visible_rooms = []
    if grade == 'ז':
        by_class = defaultdict(list)
        for student in regular:
            by_class[student['unit']].append(student)
        if max(map(len, by_class.values()), default=0) > regular_capacity:
            raise ValueError(f'אחת מכיתות ז׳ חורגת מקיבולת החדר ({regular_capacity}). יש להגדיל את הקיבולת לכיתה שלמה.')
        if len(by_class) > limit:
            raise ValueError('מספר כיתות ז׳ גדול ממספר החדרים הרגילים המרבי.')
        if target is not None and target != len(by_class) + special_count:
            raise ValueError('בשכבה ז׳ נדרש חדר רגיל אחד לכל כיתה.')
        visible_rooms = [(f'כיתה {group}', members) for group, members in sorted(
            by_class.items(), key=lambda item: int(item[0][1:]))]
    elif regular:
        by_group = {level: [student for student in regular if student['unit'] == level]
                    for level in GROUPS[grade]}
        by_group = {level: members for level, members in by_group.items() if members}
        groups = list(by_group)
        lower = max(math.ceil(len(regular) / regular_capacity),
                    max(math.ceil(len(members) / desks) for members in by_group.values()))
        candidates = (target - special_count,) if target is not None else range(lower, limit + 1)
        for count in candidates:
            if not lower <= count <= min(limit, len(regular)):
                continue
            allocation = _allocate_groups(groups, by_group, grade, count, regular_capacity, desks)
            if allocation is None:
                continue
            visible_rooms = [('רגיל', []) for _ in range(count)]
            for group_index, group in enumerate(groups):
                members = by_group[group]
                start = 0
                for room_index, amount in enumerate(allocation[group_index]):
                    visible_rooms[room_index][1].extend(members[start:start + amount])
                    start += amount
            break
        else:
            raise ValueError('אין שיבוץ שעומד בכללי ההקבצות. יש להגדיל את מספר החדרים או לבדוק את הקיבולת.')
    elif target is not None and target != special_count:
        raise ValueError('אין תלמידים לשיבוץ בחדר רגיל.')
    regular_count = len(visible_rooms)
    if separate:
        visible_rooms.append(('נפרד', separate))
    for index in range(reduced_count):
        visible_rooms.append((f'מצומצם {index + 1}', reduced[index::reduced_count]))
    return summarize(book, visible_rooms, settings, regular_count, target is None)


def _allocate_groups(groups, by_group, grade, room_count, capacity, desks):
    # Integer counts per group with a binary selector for each incompatible pair.
    pairs = [(groups.index(first), groups.index(second))
             for first, second in CONFLICTS[grade] if first in groups and second in groups]
    count_variables = len(groups) * room_count
    high, low = count_variables + len(pairs) * room_count, count_variables + len(pairs) * room_count + 1
    rows = []

    def add(values, minimum, maximum):
        rows.append((values, minimum, maximum))

    for index, group in enumerate(groups):
        size = len(by_group[group])
        add({index * room_count + room: 1 for room in range(room_count)}, size, size)
    for room in range(room_count):
        load = {index * room_count + room: 1 for index in range(len(groups))}
        add(load, 1, capacity)
        add({**load, high: -1}, -np.inf, 0)
        add({**load, low: -1}, 0, np.inf)
        for index, (first, second) in enumerate(pairs):
            selector = count_variables + index * room_count + room
            add({first * room_count + room: 1, selector: -desks}, -np.inf, 0)
            add({second * room_count + room: 1, selector: desks}, 0, desks)
    matrix = lil_matrix((len(rows), low + 1))
    for index, (values, _, _) in enumerate(rows):
        for column, value in values.items():
            matrix[index, column] = value
    objective = np.zeros(low + 1)
    objective[high], objective[low] = 1, -1
    upper = np.ones(low + 1)
    upper[:count_variables] = desks
    upper[high:] = capacity
    result = milp(objective, integrality=np.ones(low + 1), bounds=Bounds(0, upper),
                  constraints=LinearConstraint(matrix.tocsr(), [r[1] for r in rows], [r[2] for r in rows]),
                  options={'time_limit': 15})
    if result.x is None:
        if result.status != 2:
            raise ValueError('חיפוש שיבוץ החטיבה הסתיים ללא הכרעה.')
        return None
    return np.rint(result.x[:count_variables]).astype(int).reshape(len(groups), room_count)


def summarize(book, visible_rooms, settings, regular_count, minimal=False, restored=False):
    grade = book['middle_grade']
    participants = book['participants']
    assignments = {}
    groups = defaultdict(Counter)
    rooms = []
    for number, (kind, members) in enumerate(visible_rooms, 1):
        for student in members:
            assignments[student['row']] = number
            groups[(student['teacher'], student['unit'])][number] += 1
        rooms.append({'room': number, 'kind': kind, 'count': len(members),
                      'units': dict(Counter(s['unit'] for s in members)), 'overflow': False})
    if set(assignments) != {s['row'] for s in participants} or sum(r['count'] for r in rooms) != len(participants):
        raise ValueError('בדיקת שלמות שיבוץ החטיבה נכשלה.')
    numbers = list(range(1, len(rooms) + 1))
    matrix = {'rooms': numbers, 'roomKinds': [room['kind'] for room in rooms],
              'roomTotals': [room['count'] for room in rooms],
              'unitTotals': dict(Counter(s['unit'] for s in participants)),
              'rows': [{'teacher': teacher, 'unit': group, 'total': sum(counts.values()),
                        'counts': [counts[number] for number in numbers]}
                       for (teacher, group), counts in sorted(groups.items())]}
    return {'assignments': assignments, 'rooms': rooms, 'matrix': matrix,
            'splits': [{'teacher': teacher, 'unit': group, 'rooms': dict(counts)}
                       for (teacher, group), counts in sorted(groups.items())],
            'participants': len(participants), 'total': len(rooms), 'regular': regular_count,
            'special': len(rooms) - regular_count, 'dedicated': 0, 'overflow': 0,
            'quota': 0, 'minimal': minimal, 'balanced': False, 'splitOptimal': False,
            'settings': settings, 'middleGrade': grade, 'restored': restored}


def restore_rooms(book, by_room):
    grade = book['middle_grade']
    rooms = []
    regular = reduced = 0
    saw_special = False
    for number, members in sorted(by_room.items()):
        types = {'נפרד' if s['separate'] else 'מצומצם' if s['reduced'] else 'רגיל'
                 for s in members}
        if len(types) != 1:
            raise ValueError(f'חדר {number}: ערבוב של סימוני חדרים מיוחדים.')
        kind = types.pop()
        if kind == 'מצומצם':
            reduced += 1
            kind = f'מצומצם {reduced}'
        if kind == 'רגיל':
            if saw_special:
                raise ValueError('חדר רגיל נמצא אחרי חדר מיוחד.')
            regular += 1
            groups = {s['unit'] for s in members}
            if grade == 'ז':
                if len(groups) != 1:
                    raise ValueError(f'חדר {number}: נמצאו כמה כיתות ז׳.')
                kind = 'כיתה ' + groups.pop()
            elif any(set(pair) <= groups for pair in CONFLICTS[grade]):
                raise ValueError(f'חדר {number}: נמצאו הקבצות שאסור לשבץ יחד.')
        else:
            saw_special = True
        rooms.append((kind, members))
    loads = [len(members) for _, members in rooms]
    same_group = [max(Counter(s['unit'] for s in members).values())
                  for kind, members in rooms if kind == 'רגיל']
    capacity = max(34, *loads, 2 * max(same_group, default=0))
    settings = {'capacity': capacity, 'limit': max(5, regular), 'singleDesk': False,
                'reducedRooms': reduced}
    return summarize(book, rooms, settings, regular, restored=True)
