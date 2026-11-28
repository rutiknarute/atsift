from pathlib import Path
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate, PageTemplate, Frame, Paragraph, Spacer, PageBreak,
    Table, TableStyle, KeepTogether, Preformatted,
)

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/project-architecture.md"
OUTPUT = ROOT / "output/pdf/atsift-project-architecture.pdf"


def inline(text):
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = re.sub(r"`([^`]+)`", r"<font name='Courier'>\1</font>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\[([^]]+)\]\([^)]*\)", r"\1", text)
    return text


styles = getSampleStyleSheet()
styles.add(ParagraphStyle(name="CoverTitle", parent=styles["Title"], fontName="Helvetica-Bold", fontSize=27, leading=32, alignment=TA_CENTER, textColor=colors.HexColor("#16324F"), spaceAfter=18))
styles.add(ParagraphStyle(name="CoverSub", parent=styles["Normal"], fontSize=12, leading=18, alignment=TA_CENTER, textColor=colors.HexColor("#52606D")))
styles.add(ParagraphStyle(name="H1x", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=colors.HexColor("#16324F"), spaceBefore=16, spaceAfter=8, keepWithNext=True))
styles.add(ParagraphStyle(name="H2x", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=12.5, leading=16, textColor=colors.HexColor("#2B5876"), spaceBefore=11, spaceAfter=5, keepWithNext=True))
styles.add(ParagraphStyle(name="Bodyx", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13.2, spaceAfter=6, textColor=colors.HexColor("#263238")))
styles.add(ParagraphStyle(name="Bulletx", parent=styles["BodyText"], fontName="Helvetica", fontSize=9.2, leading=13.2, leftIndent=14, firstLineIndent=-8, bulletIndent=0, spaceAfter=3))
styles.add(ParagraphStyle(name="Small", parent=styles["BodyText"], fontSize=8, leading=10, textColor=colors.HexColor("#52606D")))
styles.add(ParagraphStyle(name="Codex", parent=styles["Code"], fontName="Courier", fontSize=7.2, leading=9.2, backColor=colors.HexColor("#F1F5F8"), borderColor=colors.HexColor("#D9E2EC"), borderWidth=.5, borderPadding=7, leftIndent=4, rightIndent=4, spaceBefore=5, spaceAfter=8))


def header_footer(canvas, doc):
    canvas.saveState()
    width, height = letter
    canvas.setStrokeColor(colors.HexColor("#D9E2EC"))
    canvas.line(doc.leftMargin, height - 0.48 * inch, width - doc.rightMargin, height - 0.48 * inch)
    canvas.setFont("Helvetica", 7.5)
    canvas.setFillColor(colors.HexColor("#52606D"))
    canvas.drawString(doc.leftMargin, height - 0.36 * inch, "ATSift - Project Architecture")
    canvas.drawRightString(width - doc.rightMargin, 0.38 * inch, f"{doc.page}")
    canvas.restoreState()


def parse_markdown(text):
    story = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith("# "):
            story.extend([Spacer(1, 1.5 * inch), Paragraph(inline(line[2:]), styles["CoverTitle"]), Paragraph("Comprehensive technical documentation", styles["CoverSub"]), Spacer(1, 0.2 * inch), Paragraph("Generated from the current repository working tree", styles["CoverSub"]), PageBreak()])
            i += 1
            continue
        if line.startswith("## "):
            story.append(Paragraph(inline(line[3:]), styles["H1x"]))
            i += 1
            continue
        if line.startswith("### "):
            story.append(Paragraph(inline(line[4:]), styles["H2x"]))
            i += 1
            continue
        if line.startswith("```"):
            code = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code.append(lines[i])
                i += 1
            story.append(Preformatted("\n".join(code), styles["Codex"]))
            i += 1
            continue
        if line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                raw = [x.strip() for x in lines[i].strip().strip("|").split("|")]
                if not all(set(x) <= set("-:") for x in raw):
                    rows.append([Paragraph(inline(x), styles["Small"]) for x in raw])
                i += 1
            if rows:
                widths = [1.55 * inch] + [4.75 * inch / max(1, len(rows[0]) - 1)] * (len(rows[0]) - 1)
                table = Table(rows, colWidths=widths, repeatRows=1, hAlign="LEFT")
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#D9EAF7")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#16324F")),
                    ("GRID", (0, 0), (-1, -1), .35, colors.HexColor("#B8C7D1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5), ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ]))
                story.extend([Spacer(1, 4), table, Spacer(1, 7)])
            continue
        if line.startswith("- "):
            story.append(Paragraph("• " + inline(line[2:]), styles["Bulletx"]))
            i += 1
            continue
        if re.match(r"^\d+\. ", line):
            story.append(Paragraph(inline(line), styles["Bulletx"]))
            i += 1
            continue
        para = [line]
        i += 1
        while i < len(lines) and lines[i].strip() and not re.match(r"^(#|```|\||- |\d+\. )", lines[i]):
            para.append(lines[i])
            i += 1
        story.append(Paragraph(inline(" ".join(para)), styles["Bodyx"]))
    return story


def main():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    doc = BaseDocTemplate(str(OUTPUT), pagesize=letter, rightMargin=.65*inch, leftMargin=.65*inch, topMargin=.68*inch, bottomMargin=.62*inch, title="ATSift Project Architecture")
    frame = Frame(doc.leftMargin, doc.bottomMargin, doc.width, doc.height, id="normal")
    doc.addPageTemplates([PageTemplate(id="main", frames=frame, onPage=header_footer)])
    doc.build(parse_markdown(SOURCE.read_text(encoding="utf-8")))
    print(OUTPUT)


if __name__ == "__main__":
    main()
