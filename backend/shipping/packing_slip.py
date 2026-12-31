from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer


# Packing Slip
def packing_slip(shipment, items):
    output = BytesIO()
    styles = getSampleStyleSheet()

    def cell(value):
        return Paragraph(escape(str(value)), styles["BodyText"])

    story = [
        Paragraph("Packing slip", styles["Heading1"]),
        cell(f"Shipment {shipment.shipment_number}"),
        cell(f"Order {shipment.suborder.order.order_number} / Suborder {shipment.suborder.suborder_number}"),
        cell(f"Warehouse {shipment.warehouse_id}"),
    ]
    if shipment.status == "CANCELLED":
        story.append(Paragraph("Cancelled shipment", styles["Heading2"]))
    story.append(Spacer(1, 12))
    rows = [[cell(v) for v in ("Product", "Seller SKU", "Variant SKU", "Quantity")]]
    for item in items:
        line = item.order_item
        rows.append([cell(v) for v in (line.product_name, line.seller_sku, line.variant_sku, item.quantity)])
    story.append(LongTable(rows, colWidths=[185, 95, 95, 70], repeatRows=1))
    SimpleDocTemplate(output, pagesize=A4, title="Packing slip").build(story)
    return output.getvalue()
