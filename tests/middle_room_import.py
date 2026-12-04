"""Middle-school room import, legacy migration and manual separate-room coverage."""
from accommodations_pending import workbook, classlist
import database_import as importer
from engine import read_book, solve


def main():
    for grade, group in [('ז', 'ז1'), ('ח', 'א'), ('ט', 'א1')]:
        source = workbook([('התאמות', {
            3: {'G': 'חדר נפרד', 'H': 'כיתה מצומצמת', 'I': 'חדר נפרד טרם אושר'},
            4: {'B': f'מתמטיקה {group} מורה בדיקה [1]', 'C': '1001',
                'D': 'תלמיד א', 'E': grade, 'F': '1', 'G': 'X'},
            5: {'B': f'מתמטיקה {group} מורה בדיקה [1]', 'C': '1002',
                'D': 'תלמיד ב', 'E': grade, 'F': '1', 'H': 'X'},
            6: {'B': f'מתמטיקה {group} מורה בדיקה [1]', 'C': '1003',
                'D': 'תלמיד ג', 'E': grade, 'F': '1', 'I': 'X'},
        })])
        output, _ = importer.import_database(classlist(), source, b'', 'new',
                                             'classlist.xlsx', middle_grade=grade)
        book = read_book(output, grade)
        by_id = {student['id']: student for student in book['records']}
        assert by_id['1001']['reduced'] and not by_id['1001']['separate']
        assert by_id['1002']['reduced'] and not by_id['1002']['separate']
        assert not by_id['1003']['reduced'] and not by_id['1003']['separate']
        infos, files = importer._files(output)
        path = importer._classlist(files, 'classlist.xlsx')
        xml = files[path].decode()
        row = by_id['1001']['row']
        xml = importer._set_cell(xml, f'M{row}', '1')
        xml = importer._set_cell(xml, f'J{row}', '')
        files[path] = xml.encode()
        legacy = importer._write(infos, files)
        updated, meta = importer.import_database(legacy, source, b'', 'update',
                                                 'classlist.xlsx', middle_grade=grade)
        migrated = {student['id']: student for student in read_book(updated, grade)['records']}
        assert migrated['1001']['reduced'] and not migrated['1001']['separate']
        assert not migrated['1001']['active']
        assert meta['dbaseNonParticipants'] == 1
        infos, files = importer._files(output)
        xml = files[path].decode()
        xml = importer._set_cell(xml, f'L{row}', '')
        xml = importer._set_cell(xml, f'M{row}', '1')
        files[path] = xml.encode()
        manual_book = read_book(importer._write(infos, files), grade)
        result = solve(manual_book, {'capacity': 34, 'limit': 5, 'reducedRooms': 1})
        rooms = {room['room']: room['kind'] for room in result['rooms']}
        assert rooms[result['assignments'][row]] == 'נפרד'
        assert rooms[result['total']] == 'מצומצם 1'
    print('Middle-school L-only import, v35 migration, inactive rows and manual M passed.')


if __name__ == '__main__':
    main()
