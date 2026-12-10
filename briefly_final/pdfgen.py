"""Tiny dependency-free PDF writer (ported from the prototype). Lines starting with '#' are bold headings."""
import re


def make_pdf(lines: list[str]) -> bytes:
    per = 46
    pages = [lines[i:i + per] for i in range(0, len(lines), per)] or [[]]
    objs = ["<</Type/Catalog/Pages 2 0 R>>", None,
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
            "<</Type/Font/Subtype/Type1/BaseFont/Helvetica-Bold>>"]
    kids = []
    for p in pages:
        y, s = 790, ""
        for l in p:
            bold = l.startswith("#")
            t = re.sub(r"[^\x20-\x7e]", "", l[1:] if bold else l)
            t = re.sub(r"([\\()])", r"\\\1", t)
            s += f"BT /F{2 if bold else 1} {14 if bold else 11} Tf 50 {y} Td ({t}) Tj ET\n"
            y -= 22 if bold else 15
        objs.append(f"<</Length {len(s)}>>\nstream\n{s}endstream")
        objs.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents {len(objs)} 0 R/Resources<</Font<</F1 3 0 R/F2 4 0 R>>>>>>")
        kids.append(len(objs))
    objs[1] = f"<</Type/Pages/Count {len(kids)}/Kids[{' '.join(f'{k} 0 R' for k in kids)}]>>"
    out, off = "%PDF-1.4\n", []
    for i, b in enumerate(objs):
        off.append(len(out))
        out += f"{i + 1} 0 obj\n{b}\nendobj\n"
    x = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in off)
    out += f"trailer\n<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{x}\n%%EOF"
    return out.encode("latin-1")
