"""Bounded statement exports from the same projection as JSON."""
import csv
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer

LABEL = "Recorded ledger activity. Payable earnings are unavailable."

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r", "\n")


# Sanitize CSV Text
def sanitize_csv_text(value) -> str:
    """Neutralize spreadsheet formula injection in untrusted text cells.

    Prefixes any cell starting with a dangerous formula character or leading
    control character (or whose left-stripped text starts with one) with ``'``.
    Never apply to numeric amount columns.
    """
    text = "" if value is None else str(value)
    if not text:
        return text
    if text[0] in _FORMULA_PREFIXES or ord(text[0]) < 0x20:
        return "'" + text
    stripped = text.lstrip(" \t\r\n")
    if stripped and stripped[0] in _FORMULA_PREFIXES:
        return "'" + text
    return text


# CSV Export with Formula-Injection Sanitization
def statement_csv(data):
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(("record_type", "basis", "currency", "date_from_utc", "date_to_utc", "entity",
                     "recorded_at_utc", "transaction_id", "entry_id", "account", "side", "amount", "payable_available"))
    context = (
        sanitize_csv_text(data["basis"]),
        sanitize_csv_text(data["currency"]),
        sanitize_csv_text(data["date_from"]),
        sanitize_csv_text(data["date_to"]),
    )
    writer.writerow(("STATEMENT", *context, "", "", "", "", "", "", "", "false"))
    for row in data["entries"]:
        writer.writerow((
            "ENTRY",
            *context,
            sanitize_csv_text(row["entity_code"]),
            sanitize_csv_text(row["recorded_at"].isoformat()),
            sanitize_csv_text(row["transaction_id"]),
            sanitize_csv_text(row["entry_id"]),
            sanitize_csv_text(row["account_code"]),
            sanitize_csv_text(row["side"]),
            row["amount"],  # Preserve numeric decimal amount unmodified.
            "false",
        ))
    return output.getvalue()


# Read-Only PDF Statement Export
def statement_pdf(data):
    output = BytesIO()
    sheet = getSampleStyleSheet()

    def cell(value):
        return Paragraph(escape(str(value)), sheet["BodyText"])

    title = "Seller ledger statement"
    story = [
        Paragraph(title, sheet["Heading1"]), cell(LABEL),
        cell(f'{data["currency"]} | {data["date_from"]} through {data["date_to"]} (UTC)'),
        Spacer(1, 10),
    ]
    for group in data["totals"]:
        story.append(cell(f'{group["entity_code"]} | Debits {group["debits"]} | Credits {group["credits"]}'))
    if not data["entries"]:
        story.append(cell("No sealed ledger activity in this period."))
    else:
        headings = ("Recorded UTC", "Transaction", "Entity", "Account", "Side", "Amount")
        rows = [[cell(title) for title in headings]]
        for row in data["entries"]:
            values = (row["recorded_at"].isoformat(), row["transaction_id"], row["entity_code"],
                      row["account_code"], row["side"], row["amount"])
            rows.append([cell(value) for value in values])
        story.extend([Spacer(1, 8), LongTable(rows, colWidths=[146, 180, 96, 153, 58, 76], repeatRows=1)])
    SimpleDocTemplate(output, pagesize=landscape(A4), title=title, leftMargin=45, rightMargin=45).build(story)
    return output.getvalue()
