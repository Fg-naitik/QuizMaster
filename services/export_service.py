"""Small dependency-free CSV, Excel, and PDF table exporters.

Exports are generated from already-authorized service records; this module does
not query the database or decide access permissions.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import datetime
from html import escape


def _clean(value):
    if value is None:
        return ""
    return str(value).replace("\x00", "")


def _csv_cell(value):
    value = _clean(value)
    return "'" + value if value.startswith(("=", "+", "-", "@")) else value


def export_csv(headers, rows):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow([_csv_cell(header) for header in headers])
    for row in rows:
        writer.writerow([_csv_cell(value) for value in row])
    return output.getvalue().encode("utf-8-sig")


def _column_name(index):
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def export_xlsx(headers, rows, sheet_name="Report"):
    """Creates a standards-compliant .xlsx workbook using inline strings."""
    all_rows = [list(headers)] + [list(row) for row in rows]
    worksheet_rows = []
    for row_number, row in enumerate(all_rows, start=1):
        cells = []
        for column_number, value in enumerate(row, start=1):
            cell_ref = f"{_column_name(column_number)}{row_number}"
            value = _clean(value)
            cells.append(
                f'<c r="{cell_ref}" t="inlineStr"><is><t xml:space="preserve">{escape(value)}</t></is></c>'
            )
        worksheet_rows.append(f'<row r="{row_number}">{"".join(cells)}</row>')
    worksheet = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(worksheet_rows)}</sheetData></worksheet>'
    )
    safe_sheet = escape((sheet_name or "Report")[:31])
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>''')
        archive.writestr("_rels/.rels", '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>''')
        archive.writestr("xl/workbook.xml", f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{safe_sheet}" sheetId="1" r:id="rId1"/></sheets></workbook>''')
        archive.writestr("xl/_rels/workbook.xml.rels", '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>''')
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)
    return output.getvalue()


def _pdf_escape(value):
    return _clean(value).encode("latin-1", "replace").decode("latin-1").replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_pdf(title, headers, rows):
    """Creates a compact, printable PDF containing the report table as text."""
    report_lines = [_clean(title), f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')}", "", " | ".join(_clean(h) for h in headers)]
    report_lines.append("-" * 110)
    for row in rows:
        report_lines.append(" | ".join(_clean(value).replace("\n", " ") for value in row))
    if len(report_lines) > 200:
        report_lines = report_lines[:199] + ["Report truncated to first 195 data rows for PDF export. Use Excel or CSV for the complete dataset."]

    pages = [report_lines[index:index + 48] for index in range(0, len(report_lines), 48)] or [[]]
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", None, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    page_ids = []
    for page in pages:
        stream_lines = ["BT", "/F1 9 Tf", "40 780 Td", "12 TL"]
        for number, line in enumerate(page):
            stream_lines.append(f"({_pdf_escape(line[:170])}) Tj")
            if number != len(page) - 1:
                stream_lines.append("T*")
        stream_lines.append("ET")
        stream = "\n".join(stream_lines)
        content_id = len(objects) + 2
        page_id = len(objects) + 1
        page_ids.append(page_id)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents {content_id} 0 R >>")
        objects.append(f"<< /Length {len(stream.encode('latin-1'))} >>\nstream\n{stream}\nendstream")
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(f'{page_id} 0 R' for page_id in page_ids)}] /Count {len(page_ids)} >>"
    rendered = ["%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"]
    offsets = [0]
    offset = len(rendered[0].encode("latin-1"))
    for object_number, object_value in enumerate(objects, start=1):
        offsets.append(offset)
        item = f"{object_number} 0 obj\n{object_value}\nendobj\n"
        rendered.append(item)
        offset += len(item.encode("latin-1"))
    xref_offset = offset
    rendered.append(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n")
    rendered.extend(f"{item_offset:010d} 00000 n \n" for item_offset in offsets[1:])
    rendered.append(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref_offset}\n%%EOF\n")
    return "".join(rendered).encode("latin-1")
