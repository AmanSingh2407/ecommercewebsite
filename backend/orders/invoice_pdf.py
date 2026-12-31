"""A4 drafts from serialized snapshots. No ORM, network or customer-supplied markup."""
from io import BytesIO
from xml.sax.saxutils import escape

import font_roboto
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, Table

pdfmetrics.registerFont(TTFont("Draft", font_roboto.Roboto))
pdfmetrics.registerFont(TTFont("DraftBold", font_roboto.RobotoBold))
INK = "#17324A"
TEAL = "#006960"
WARNING = "DRAFT — NOT A TAX INVOICE"


# Paragraph
def paragraph(value, *, bold=False, right=False, color=INK, size=9):
    style = ParagraphStyle("cell", fontName="DraftBold" if bold else "Draft",
                           fontSize=size, leading=size + 3, textColor=colors.HexColor(color),
                           alignment=2 if right else 0)
    return Paragraph(escape(str(value)).replace("\n", "<br/>"), style)


# Decorate
def decorate(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(colors.HexColor(INK))
    canvas.setFont("DraftBold", 16)
    canvas.drawString(40, 791, "MINDMANTHAN")
    canvas.setFillColor(colors.HexColor("#933907"))
    canvas.setFont("DraftBold", 12)
    canvas.drawRightString(555, 792, WARNING)
    canvas.setStrokeColor(colors.HexColor(TEAL))
    canvas.line(40, 780, 555, 780)
    canvas.line(40, 48, 555, 48)
    canvas.setFillColor(colors.HexColor(INK))
    canvas.setFont("Draft", 9)
    canvas.drawString(40, 31, "Marketplace   /   Draft preview")
    canvas.drawRightString(555, 31, f"Page {doc.page}")
    canvas.restoreState()


# Render Draft
def render_draft(data, items):
    if data["status"] != "DRAFT" or data["is_legal_tax_invoice"] or data["issue_date"]:
        raise ValueError("Draft required")
    output = BytesIO()
    doc = SimpleDocTemplate(output, pagesize=A4, leftMargin=33, rightMargin=33,
                            topMargin=70, bottomMargin=55, title="MindManthan draft")
    currency = "INR  ₹" if data["currency"] == "INR" else data["currency"]
    story = [paragraph(f'Draft   /   {data["invoice_number"]}', bold=True, size=12),
             Spacer(1, 6), paragraph(f'Prepared   {data["created_at"][:10]}     •     {currency}'),
             paragraph(f'Order   {data["order_number"]}     /     Suborder   {data["suborder_number"]}'),
             Spacer(1, 12)]

    def address(key):
        return ", ".join(v for k, v in data[key].items()
                         if v and not (k == "full_name" and key == "billing_address_snapshot"
                                       and v == data["buyer_name"]))

    supplier = "\n".join(filter(None, [data["supplier_legal_name"], data["supplier_state"],
                                        data["supplier_gstin_masked"]]))
    info = [["Supplier", "Buyer / billing", "Ship to"],
            [supplier, data["buyer_name"] + "\n" + address("billing_address_snapshot"),
             address("shipping_address_snapshot")]]
    story.append(Table([[paragraph(x, bold=i == 0) for x in row] for i, row in enumerate(info)],
                       colWidths=[172]*3, style=[("VALIGN", (0, 0), (-1, -1), "TOP"),
                       ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#EDF5F4"))]))
    story.extend([Spacer(1, 6), paragraph("Place of supply   " + data["place_of_supply_state"]),
                  Spacer(1, 12)])
    headings = ("Product / SKU / HSN or SAC", "Qty", "Unit price", "Taxable", "Tax", "Total")
    rows = [[paragraph(x, bold=True, right=i > 0, color="#FFFFFF") for i, x in enumerate(headings)]]
    for item in items:
        name = f'{item["product_name"]}\n{item["seller_sku"]}{("   /   " + item["hsn_sac_code"]) if item["hsn_sac_code"] else ""}'
        rows.append([paragraph(name)] + [paragraph(item[k], right=True) for k in
                     ("quantity", "unit_price", "taxable_value", "tax_amount", "line_total")])
        detail = "     ".join(f"{label} {item[key]}" for label, key in (
            ("Product discount", "product_discount"), ("Coupon", "coupon_discount"),
            ("Tax %", "tax_percentage"),
            ("CGST", "cgst_amount"), ("SGST", "sgst_amount"), ("IGST", "igst_amount"),
            ("UTGST", "utgst_amount"), ("Cess", "cess_amount")))
        rows.append([paragraph(detail, size=8, color=TEAL), "", "", "", "", ""])
    style = [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(INK)),
             ("VALIGN", (0, 0), (-1, -1), "TOP"), ("TOPPADDING", (0, 0), (-1, -1), 6)]
    for n in range(2, len(rows), 2):
        style.extend([("SPAN", (0, n), (-1, n)), ("NOSPLIT", (0, n-1), (-1, n)),
                      ("LINEBELOW", (0, n), (-1, n), 0.5, colors.HexColor("#CBD9DF"))])
    story.extend([LongTable(rows, [192, 36, 72, 72, 72, 72], repeatRows=1, style=style), Spacer(1, 12)])
    totals = [
        ("Merchandise MRP", "gross_merchandise_total"), ("Product discount", "product_discount_total"),
        ("Coupon discount", "coupon_discount_total"), ("Taxable value", "taxable_value"),
        ("CGST", "cgst_total"), ("SGST", "sgst_total"), ("IGST", "igst_total"),
        ("UTGST", "utgst_total"), ("Cess", "cess_total"), ("Product tax", "tax_total"),
        ("Shipping discount (included)", "shipping_discount"), ("Net shipping charge", "shipping_charge"),
        ("Shipping tax", "shipping_tax"), ("COD fee", "cod_fee"), ("COD tax", "cod_tax"),
        ("Grand total   " + currency, "grand_total"),
    ]
    summary = []
    for i in range(8):
        row = []
        for label, key in (totals[i], totals[i+8]):
            bold = key == "grand_total"
            row.extend([paragraph(label, bold=bold), paragraph(data[key], right=True, bold=bold)])
        summary.append(row)
    story.append(Table(summary, [140, 118]*2, style=[
        ("NOSPLIT", (0, 0), (-1, -1)), ("BACKGROUND", (2, 7), (-1, 7), colors.HexColor("#CDEDE6"))]))
    doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
    return output.getvalue()
