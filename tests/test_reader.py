import io
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook

sys.path.insert(0, str(Path(__file__).parent.parent))
from core import InputError
from excel import data_to_xlsx
from reader import copied, read


def book(rows, merge=()):
    wb = Workbook()
    ws = wb.active
    ws.title = "9C"
    for r in rows:
        ws.append(r)
    for m in merge:
        ws.merge_cells(m)
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def test_pdf_grids_are_counted():
    text = read((Path(__file__).parent / "two_classes.pdf").read_bytes())["parts"][0]["text"]
    assert "Class 8A" in text and '- "Maths / Mr Rao": 10 times a week, 1 period each' in text
    assert "09:00 to 15:00, 6 periods, break from 10:40 for 20 minutes, break from 12:40 for 40 minutes" in text


def test_excel_grid_with_merged_double_period():
    days = ["Monday", "Tuesday", "Wednesday"]
    text = read(book([["Day", "P1", "P2", "P3"], *[[d, "Art\nLee", "Lab\nNoor", None] for d in days]], ["C2:D2", "C3:D3", "C4:D4"]))["parts"][0]["text"]
    assert '- "Art / Lee": 3 times a week, 1 period each' in text and '- "Lab / Noor": 3 times a week, 2 periods each' in text


def test_plain_table_own_workbook_and_long_file():
    text = read(book([["Teacher", "Subject"], ["Anu", "Maths"]]))["parts"][0]["text"]
    assert "Anu | Maths" in text
    assert "data" in read(data_to_xlsx({"name": "X", "days": ["Mon"]}))
    parts = read(book([["Teacher", "Subject"], *[[f"Teacher {i}", "Maths"] for i in range(600)]]))["parts"]
    joined = "".join(p["text"] for p in parts)
    assert len(parts) > 1 and all(f"Teacher {i} |" in joined for i in range(600))


@pytest.mark.parametrize("bad", [b"", b"%PDF-broken", b"PK\x03\x04junk", b"\xd0\xcf\x11\xe0old", b"\xff\xfe\x00\x81\x00"])
def test_unreadable_files_give_a_plain_sentence(bad):
    with pytest.raises(InputError):
        read(bad)


def test_table_copied_from_a_picture():
    text = copied("# Class 8A\n| Time | Mon | Tue | Wed |\n|---|---|---|---|\n| 9:00-9:50 | Maths<br>Rao | Art | Maths<br>Rao |\n| 9:50-10:00 | Break |  |  |\n| 10:00-10:50 | Art | Art | Art |\n| 10:50-11:40 | Art | Art | Art |")
    assert "Class 8A" in text and '- "Maths / Rao": 2 times a week' in text and '- "Art": 7 times a week' in text and "3 periods, break from 09:50 for 10 minutes" in text
