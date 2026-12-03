# SPDX-License-Identifier: MIT
"""把 docs/技术方案.md 转成 docs/技术方案.docx（标准脚本，可复现）。"""
import re
from pathlib import Path
from docx import Document
from docx.shared import Pt
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "docs" / "技术方案.md"
OUT = ROOT / "docs" / "技术方案.docx"
FONT = "Microsoft YaHei"
FENCE = "```"


def main():
    doc = Document()

    def sf(run, bold=False, mono=False):
        run.font.name = "Consolas" if mono else FONT
        run._element.rPr.rFonts.set(qn("w:eastAsia"), "Consolas" if mono else FONT)
        run.bold = bold

    for name in ("Normal", "Title", "Heading 1", "Heading 2", "Heading 3"):
        st = doc.styles[name]
        st.font.name = FONT
        st.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)

    def inline(par, text, mono=False):
        for part in re.split(r"(\*\*.*?\*\*)", text):
            if not part:
                continue
            if part.startswith("**") and part.endswith("**"):
                sf(par.add_run(part[2:-2]), bold=True, mono=mono)
            else:
                sf(par.add_run(part), mono=mono)

    lines = SRC.read_text(encoding="utf-8").splitlines()
    in_code = False
    code = []
    for ln in lines:
        if ln.strip().startswith(FENCE):
            if in_code:
                par = doc.add_paragraph()
                pPr = par._p.get_or_add_pPr()
                shd = OxmlElement("w:shd")
                shd.set(qn("w:val"), "clear")
                shd.set(qn("w:fill"), "F2F2F2")
                pPr.append(shd)
                sf(par.add_run("\n".join(code)), mono=True)
                code = []
            in_code = not in_code
            continue
        if in_code:
            code.append(ln)
            continue
        s = ln.strip()
        if s.startswith("# "):
            doc.add_heading(s[2:], 0)
        elif s.startswith("## "):
            doc.add_heading(s[3:], 1)
        elif s.startswith("### "):
            doc.add_heading(s[4:], 2)
        elif s.startswith("|"):
            cells = [c.strip() for c in s.strip("|").split("|")]
            if all(set(c) <= set("-: ") for c in cells):
                continue  # 分隔行
            last = doc.tables[-1] if doc.tables else None
            if last is None or len(last.rows[-1].cells) != len(cells):
                table = doc.add_table(rows=1, cols=len(cells))
                table.style = "Table Grid"
                for i, c in enumerate(cells):
                    inline(table.rows[0].cells[i].paragraphs[0], c)
            else:
                row = last.add_row()
                for i, c in enumerate(cells):
                    inline(row.cells[i].paragraphs[0], c)
        elif s.startswith("> "):
            inline(doc.add_paragraph(), s[2:])
        elif s:
            inline(doc.add_paragraph(), s)
    doc.save(OUT)
    print(f"saved {OUT} | paragraphs={len(doc.paragraphs)} tables={len(doc.tables)}")


if __name__ == "__main__":
    main()
