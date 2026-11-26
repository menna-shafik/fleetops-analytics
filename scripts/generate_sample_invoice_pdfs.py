#!/usr/bin/env python3
"""
Render a handful of invoices as PDFs.

Invoices arrive from shops as PDFs, not as a tidy register.  Five real-shaped
PDFs are committed so the extraction module in `src/fleetops/pdf_extract.py`
can be run and tested against a known answer, without committing 451 files.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer, Table,
                                TableStyle)

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "data" / "raw" / "invoices" / "pdf_samples"
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=15, leading=18)
SM = ParagraphStyle("sm", fontName="Helvetica", fontSize=8.5, leading=11)


def render(header: dict, lines: pd.DataFrame, path: Path) -> None:
    doc = SimpleDocTemplate(str(path), pagesize=LETTER,
                            topMargin=0.6 * inch, bottomMargin=0.6 * inch,
                            leftMargin=0.7 * inch, rightMargin=0.7 * inch,
                            title=header["invoice_no"])
    shop_block = (f"<b>{header['shop_name']}</b><br/>{header['shop_address']}<br/>"
                  f"Repair Order {header['invoice_no']}")
    bill_block = ("<b>Bill To</b><br/>AMG Global Inc.<br/>"
                  "1160 Naperville Dr<br/>Romeoville, IL 60446")

    flow = [Paragraph("SERVICE INVOICE", H1), Spacer(1, 10)]
    flow.append(Table([[Paragraph(shop_block, SM), Paragraph(bill_block, SM)]],
                      colWidths=[3.6 * inch, 3.4 * inch]))
    flow.append(Spacer(1, 12))

    meta = [["Invoice #", header["invoice_no"], "Date",
             pd.Timestamp(header["invoice_date"]).strftime("%m/%d/%Y")],
            ["Unit #", str(header["unit_no"]), "Unit type",
             str(header["asset_type"]).title()],
            ["Classification", header["category"], "Odometer",
             "" if pd.isna(header.get("odometer")) else f"{int(header['odometer']):,} mi"],
            ["Complaint", header["component"], "Payer", header["payer"]]]
    t = Table(meta, colWidths=[1.1 * inch, 2.5 * inch, 1.1 * inch, 2.3 * inch])
    t.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), "Helvetica", 8.5),
        ("FONT", (0, 0), (0, -1), "Helvetica-Bold", 8.5),
        ("FONT", (2, 0), (2, -1), "Helvetica-Bold", 8.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#d8d8d8")),
    ]))
    flow += [t, Spacer(1, 14)]

    data = [["Type", "Description", "Qty", "Unit price", "Amount"]]
    for r in lines.to_dict("records"):
        data.append([r["line_type"], r["description"], f"{r['qty']:g}",
                     f"{r['unit_price']:,.2f}", f"{r['amount']:,.2f}"])
    total = lines["amount"].sum()
    data.append(["", "", "", "TOTAL DUE", f"{total:,.2f}"])

    lt = Table(data, colWidths=[0.95 * inch, 3.3 * inch, 0.5 * inch,
                                1.05 * inch, 1.1 * inch])
    lt.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8.5),
        ("FONT", (0, 1), (-1, -1), "Helvetica", 8.5),
        ("FONT", (3, -1), (-1, -1), "Helvetica-Bold", 9.5),
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eeeeee")),
        ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ("LINEBELOW", (0, 0), (-1, 0), 0.5, colors.black),
        ("LINEABOVE", (3, -1), (-1, -1), 0.5, colors.black),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
    ]))
    flow += [lt, Spacer(1, 16),
             Paragraph("Payment terms Net 30. Parts carry a 12-month / 100,000-mile "
                       "warranty. Retain this invoice for warranty claims.", SM)]
    doc.build(flow)


def main() -> None:
    inv = pd.read_csv(ROOT / "data/raw/invoices/invoice_register.csv")
    lines = pd.read_csv(ROOT / "data/raw/invoices/invoice_line_items.csv")
    inv = inv.rename(columns={
        "Invoice #": "invoice_no", "Date": "invoice_date", "Unit #": "unit_no",
        "Asset Type": "asset_type", "Shop": "shop_name",
        "Shop Address": "shop_address", "Classification": "category",
        "Component": "component", "Odometer": "odometer",
        "Total Paid": "total_amount", "Payer": "payer"})

    OUT.mkdir(parents=True, exist_ok=True)
    # One of each shape: a PM with an odometer reading, a tyre job, a major
    # repair, a trailer repair, and a roadside call.
    picks = []
    for cat in ["PM check", "Tires", "Repair", "Roadside", "Inspection"]:
        sub = inv[inv["category"] == cat]
        if cat == "Repair":
            sub = sub.sort_values("total_amount", ascending=False)
        if not sub.empty:
            picks.append(sub.iloc[0])

    manifest = []
    for row in picks:
        h = row.to_dict()
        ln = lines[lines["invoice_no"] == h["invoice_no"]]
        safe = h["invoice_no"].replace("/", "-")
        path = OUT / f"{safe}.pdf"
        render(h, ln, path)
        manifest.append(dict(file=path.name, invoice_no=h["invoice_no"],
                             unit_no=h["unit_no"], category=h["category"],
                             total_amount=round(float(h["total_amount"]), 2)))
        print(f"  {path.relative_to(ROOT)}  ${h['total_amount']:,.2f}")

    pd.DataFrame(manifest).to_csv(OUT / "expected.csv", index=False)


if __name__ == "__main__":
    main()
