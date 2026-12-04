"""Each room envelope must fit on a single page, including wrapped text."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import envelopes


def main():
    from reportlab.pdfgen.canvas import Canvas
    from unittest.mock import patch

    shows = []
    drawn_text = []
    real_show_page = Canvas.showPage
    real_draw_right = Canvas.drawRightString

    def show_page(canvas):
        shows.append(True)
        return real_show_page(canvas)

    def draw_right(canvas, x, y, text, *args, **kwargs):
        drawn_text.append((y, text))
        return real_draw_right(canvas, x, y, text, *args, **kwargs)

    students = []
    assignments = {}
    for room, size in enumerate((1, 32, 37, 100), 1):
        for number in range(size):
            row = len(students) + 2
            students.append({'row': row, 'name': f'תלמיד בדיקה בעל שם ארוך במיוחד {number}',
                             'teacher': 'מורה בדיקה עם שם ארוך במיוחד', 'unit': 'ז1'})
            assignments[row] = room
    book = {'middle_grade': 'ז', 'participants': students}
    result = {'assignments': assignments, 'participants': len(students),
              'rooms': [{'room': room, 'kind': 'רגיל'} for room in range(1, 5)]}
    with patch.object(Canvas, 'showPage', show_page), patch.object(Canvas, 'drawRightString', draw_right):
        pdf, meta = envelopes.create_envelopes_pdf(book, result, 'ז', [], Path(__file__).resolve().parent.parent)
    assert pdf.startswith(b'%PDF-')
    assert meta == {'rooms': 4, 'pages': 4, 'students': 170}, meta
    assert len(shows) == 4, len(shows)
    assert all(y >= 18 * envelopes.mm for y, text in drawn_text), drawn_text
    print('Single-page room envelopes passed for 1, 32, 37 and 100 students with long names.')


if __name__ == '__main__':
    main()
