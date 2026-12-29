"""Generate small public test documents, independent of the packages being packaged."""

import sqlite3
from io import BytesIO


def document(kind):
    stream = BytesIO()
    if kind == "xlsx":
        from openpyxl import Workbook

        doc = Workbook()
        for row in (("name", "count"), ("试验,一", 12), ("beta", 8)):
            doc.active.append(row)
        doc.save(stream)
    elif kind in ("pdf", "table"):
        from reportlab.pdfgen.canvas import Canvas

        canvas = Canvas(stream, pagesize=(360, 220), invariant=True)
        if kind == "table":
            for i, (a, b) in enumerate((("Season", "Count"), ("Winter", "42"), ("Spring", "6"))):
                canvas.drawString(32, 170 - i * 26, a)
                canvas.drawString(160, 170 - i * 26, b)
        else:
            canvas.drawString(30, 160, "Winter 2026")
        canvas.showPage()
        canvas.save()
    elif kind == "docx":
        from docx import Document

        doc = Document()
        doc.add_heading("Aurora", 1)
        doc.add_paragraph("Winter 2026")
        doc.save(stream)
    elif kind == "pptx":
        from pptx import Presentation

        doc = Presentation()
        doc.slides.add_slide(doc.slide_layouts[0]).shapes.title.text = "Winter 2026"
        doc.save(stream)
    elif kind == "ttf":
        from fontTools.fontBuilder import FontBuilder
        from fontTools.pens.ttGlyphPen import TTGlyphPen

        builder = FontBuilder(1000, isTTF=True)
        names = [".notdef", "space"]
        builder.setupGlyphOrder(names)
        builder.setupCharacterMap({32: "space"})
        builder.setupGlyf({name: TTGlyphPen(None).glyph() for name in names})
        builder.setupHorizontalMetrics({name: (500, 0) for name in names})
        builder.setupHorizontalHeader(ascent=800, descent=-200)
        builder.setupNameTable({"familyName": "WinterLab", "styleName": "Regular"})
        builder.setupOS2()
        builder.setupPost()
        builder.save(stream)
    elif kind == "db":
        db = sqlite3.connect(":memory:")
        try:
            db.executescript(
                "CREATE TABLE winter(id INTEGER PRIMARY KEY); INSERT INTO winter VALUES (12);"
            )
            return db.serialize()
        finally:
            db.close()
    elif kind == "jpg":
        from PIL import Image

        tags = Image.Exif()
        tags[271] = "WinterLab"
        Image.new("RGB", (60, 40), "blue").save(stream, format="JPEG", exif=tags)
    elif kind == "png":
        from PIL import Image, ImageDraw

        sample = Image.new("RGB", (96, 32), "white")
        ImageDraw.Draw(sample).text((12, 8), "x + 2", fill="black")
        sample.save(stream, format="PNG")
    else:
        raise KeyError(kind)
    return stream.getvalue()
