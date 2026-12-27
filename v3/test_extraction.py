from pathlib import Path

import pymupdf
import pytest

from v3.extract import extract, table_rows

GRID = ["No.", "Course Code", "Course Title", "Weekly Hours", "L", "T", "P", "C"]


def draw(doc, header, rows, heading=""):
    page = doc.new_page()
    if heading:
        page.insert_text((45, 60), heading)
    x = [35, 70, 155, 315, 400, 435, 470, 505, 545]
    y = 80
    values = ([header] if header else []) + rows
    for left in x:
        page.draw_line((left, y), (left, y+38*len(values)))
    for i, row in enumerate(values + [[]]):
        page.draw_line((x[0], y+i*38), (x[-1], y+i*38))
        for left, s in zip(x, row):
            page.insert_text((left+3, y+i*38+12), s, fontsize=9)
    page.insert_text((40, 806), str(90 + page.number))


def demo_pdf(path):
    with pymupdf.open() as doc:
        draw(doc, GRID, [["1","CS510","Signal\nAnalysis","6","2","1","3","4.5"],
                         ["2","CS511","Robotics","4","2","","2","3"]], "SEMESTER III")
        draw(doc, None, [["3","CS512","Ethics","2","2","0","0","2"]])
        draw(doc, GRID, [["1","CS513","Signal Analysis","4","1","1","2","3"]], "SEMESTER IV")
        doc.save(path)


def test_grid(tmp_path):
    p=tmp_path/"test.pdf"
    demo_pdf(p)
    records=extract(p)
    rows=[r for r in records if r["kind"]=="row"]
    assert [r["fields"]["code"] for r in rows]==["CS510","CS511","CS512","CS513"]
    assert rows[0]["fields"] == dict(code="CS510", title="Signal Analysis", weekly="6",
                                   lecture="2",tutorial="1",practical="3",credits="4.5",semester="III")
    assert "tutorial" not in rows[1]["fields"]
    assert rows[2]["fields"]["tutorial"]=="0" and rows[2]["fields"]["semester"]=="III"
    assert rows[2]["page"]==2 and rows[2]["header_page"]==1 and rows[2]["printed"]=="91"
    assert "Ethics" in rows[2]["excerpt"] and "Weekly Hours" in rows[2]["header"]
    assert rows[-1]["fields"]["semester"]=="IV" and rows[-1]["header_page"]==3


def test_unsafe_grid(tmp_path):
    with pymupdf.open() as doc:
        draw(doc, GRID, [["1","EE600","Circuit Design","4","?","0","1","3"]],"SEMESTER V")
        doc.save(tmp_path/"grid.pdf")
    records=extract(tmp_path/"grid.pdf")
    assert any(r["kind"]=="fallback" and "Circuit Design" in r["excerpt"] and not r["fields"] for r in records)
    assert not table_rows([["Course title","C","C"],["Logic","2","3"]])[0]


def test_damage(tmp_path):
    path=tmp_path/"corrupt.pdf"
    path.write_bytes(b"%PDF-1.5 truncated")
    with pytest.raises((ValueError,pymupdf.FileDataError)):
        extract(path)
