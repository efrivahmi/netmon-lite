"""Penulis .xlsx kecil tanpa pustaka luar (zip + XML), cukup untuk laporan NetMon yang langsung rapi dibuka di Excel/Google Sheets:
judul, baris judul kolom tebal berwarna, baris judul dibekukan, filter otomatis, lebar kolom, tanggal & angka asli (bisa diurutkan/dijumlah).
"""
import io, re, time, zipfile
from xml.sax.saxutils import escape

_BAD = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
_EXCEL_EPOCH = 25569  # 1970-01-01 dalam nomor seri tanggal Excel

# indeks gaya (lihat _STYLES): 0 biasa, 1 judul kolom, 2 tanggal-jam, 3 desimal, 4 bilangan bulat, 5 judul lembar, 6 teks keterangan
S_TEXT, S_HEAD, S_DT, S_NUM, S_INT, S_TITLE, S_NOTE = range(7)
KIND_STYLE = {'text': S_TEXT, 'dt': S_DT, 'num': S_NUM, 'int': S_INT}


class Sheet:
    def __init__(self, name, columns, rows=(), title=None, notes=()):
        """columns: [(judul, lebar, jenis)] jenis = text / int / num / dt (detik unix, ditampilkan sebagai waktu lokal)."""
        self.name = re.sub(r'[\[\]:*?/\\]', '-', name)[:31]
        self.columns, self.rows, self.title, self.notes = columns, list(rows), title, list(notes)


def _col(i):
    s = ''
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def _cell(ref, v, kind):
    if v is None or v == '':
        return ''
    if kind == 'dt':
        try:
            t = int(v)
        except (TypeError, ValueError):
            kind = 'text'
        else:
            if t <= 0:
                return ''
            serial = _EXCEL_EPOCH + (t + time.localtime(t).tm_gmtoff) / 86400
            return f'<c r="{ref}" s="{S_DT}"><v>{serial:.8f}</v></c>'
    if kind in ('int', 'num') and isinstance(v, (int, float)) and not isinstance(v, bool):
        return f'<c r="{ref}" s="{KIND_STYLE[kind]}"><v>{v}</v></c>'
    txt = escape(_BAD.sub('', str(v)))[:32000]
    return f'<c r="{ref}" t="inlineStr" s="{S_TEXT}"><is><t xml:space="preserve">{txt}</t></is></c>'


def _text_row(r, text, style):
    return f'<row r="{r}"><c r="A{r}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(_BAD.sub("", str(text)))}</t></is></c></row>'


def _sheet_xml(sh):
    out, r = [], 0
    if sh.title:
        r += 1; out.append(_text_row(r, sh.title, S_TITLE))
    for n in sh.notes:
        r += 1; out.append(_text_row(r, n, S_NOTE))
    if sh.title or sh.notes:
        r += 1  # baris kosong pemisah
    r += 1; head = r
    out.append(f'<row r="{r}">' + ''.join(f'<c r="{_col(i)}{r}" t="inlineStr" s="{S_HEAD}"><is><t>{escape(c[0])}</t></is></c>'
                                           for i, c in enumerate(sh.columns)) + '</row>')
    kinds = [c[2] for c in sh.columns]
    for row in sh.rows:
        r += 1
        out.append(f'<row r="{r}">' + ''.join(_cell(f'{_col(i)}{r}', v, kinds[i]) for i, v in enumerate(row[:len(kinds)])) + '</row>')
    last = _col(len(sh.columns) - 1)
    cols = ''.join(f'<col min="{i + 1}" max="{i + 1}" width="{c[1]}" customWidth="1"/>' for i, c in enumerate(sh.columns))
    filt = f'<autoFilter ref="A{head}:{last}{max(r, head)}"/>' if sh.rows else ''
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{head}" topLeftCell="A{head + 1}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>'
            f'<sheetFormatPr defaultRowHeight="15"/><cols>{cols}</cols><sheetData>{"".join(out)}</sheetData>{filt}'
            '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/></worksheet>')


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<numFmts count="1"><numFmt numFmtId="164" formatCode="dd/mm/yyyy hh:mm"/></numFmts>'
           '<fonts count="4"><font><sz val="11"/><name val="Calibri"/></font>'
           '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
           '<font><b/><sz val="14"/><name val="Calibri"/></font>'
           '<font><i/><sz val="10"/><color rgb="FF595959"/><name val="Calibri"/></font></fonts>'
           '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
           '<fill><patternFill patternType="solid"><fgColor rgb="FF2F5597"/><bgColor indexed="64"/></patternFill></fill></fills>'
           '<borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border>'
           '<border><left/><right/><top/><bottom style="thin"><color rgb="FFBFBFBF"/></bottom><diagonal/></border></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="7">'
           '<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
           '<xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>'
           '<xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top" horizontal="left"/></xf>'
           '<xf numFmtId="4" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf>'
           '<xf numFmtId="3" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf>'
           '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
           '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
           '</cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def build(sheets):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',
                   '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + ''.join(f'<Override PartName="/xl/worksheets/sheet{i + 1}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(len(sheets))) + '</Types>')
        z.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr('xl/workbook.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + ''.join(f'<sheet name="{escape(s.name)}" sheetId="{i + 1}" r:id="rId{i + 1}"/>' for i, s in enumerate(sheets))
                   + '</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                   '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + ''.join(f'<Relationship Id="rId{i + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i + 1}.xml"/>'
                             for i in range(len(sheets)))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
        z.writestr('xl/styles.xml', _STYLES)
        for i, s in enumerate(sheets):
            z.writestr(f'xl/worksheets/sheet{i + 1}.xml', _sheet_xml(s))
    return buf.getvalue()
