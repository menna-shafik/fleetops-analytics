#!/usr/bin/env python3
"""
Build the Excel dashboard from the warehouse.

Design rules followed throughout:

* Every summary figure is an Excel formula (SUMIFS / COUNTIFS / INDEX-MATCH)
  over the data sheets, never a value computed in Python and pasted in.  The
  workbook has to recalculate when someone edits an assumption or filters the
  data, otherwise it is a screenshot with a .xlsx extension.
* Assumptions live in one sheet, in blue input cells on a yellow fill, and
  every formula that depends on one references that cell rather than repeating
  the number.
* Arial throughout, currency and percentage number formats set explicitly on
  each formula cell.
"""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.fleetops.assumptions import ASSUMPTIONS          # noqa: E402

DB = ROOT / "data" / "warehouse" / "fleetops.db"
OUT = ROOT / "excel" / "FleetOps_Dashboard.xlsx"

# --- house style -----------------------------------------------------------
FONT = "Arial"
INK = "FF1F1F1F"
MUTED = "FF5F6B7A"
ACCENT = "FF1F5FA8"
BAND = "FFF2F5F9"
RULE = Side(style="thin", color="FFD4DCE6")
INPUT_FONT = Font(name=FONT, size=10, color="FF0000FF")      # blue = input
INPUT_FILL = PatternFill("solid", fgColor="FFFFFF00")        # yellow = fill me
H1 = Font(name=FONT, size=16, bold=True, color=INK)
H2 = Font(name=FONT, size=11, bold=True, color=ACCENT)
BODY = Font(name=FONT, size=10, color=INK)
SMALL = Font(name=FONT, size=9, color=MUTED)
HEAD = Font(name=FONT, size=10, bold=True, color="FFFFFFFF")
HEAD_FILL = PatternFill("solid", fgColor=ACCENT)

# Same categorical slots as every other surface in the project, so a reader
# moving between the workbook, the published dashboard and the README sees one
# colour system rather than three.
SERIES_1 = "257DE0"
SERIES_2 = "F47230"

MONEY = '$#,##0;($#,##0);-'
MONEY2 = '$#,##0.00;($#,##0.00);-'
PCT = '0.0%'
NUM = '#,##0'
RATE = '$0.000'


def q(sql: str) -> pd.DataFrame:
    con = sqlite3.connect(DB)
    try:
        return pd.read_sql_query(sql, con)
    finally:
        con.close()


def write_table(ws, df: pd.DataFrame, start_row: int = 1,
                name: str | None = None) -> tuple[int, int]:
    """Write a DataFrame as a real Excel table and return (first, last) row."""
    for j, col in enumerate(df.columns, start=1):
        c = ws.cell(row=start_row, column=j, value=str(col))
        c.font, c.fill = HEAD, HEAD_FILL
        c.alignment = Alignment(horizontal="center", vertical="center",
                                wrap_text=True)
    for i, row in enumerate(df.itertuples(index=False), start=start_row + 1):
        for j, v in enumerate(row, start=1):
            c = ws.cell(row=i, column=j,
                        value=(None if pd.isna(v) else
                               (v.item() if hasattr(v, "item") else v)))
            c.font = BODY
            c.border = Border(bottom=RULE)
    last = start_row + len(df)
    if name:
        ref = f"A{start_row}:{get_column_letter(len(df.columns))}{last}"
        t = Table(displayName=name, ref=ref)
        t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9",
                                          showRowStripes=True)
        ws.add_table(t)
    for j, col in enumerate(df.columns, start=1):
        width = max(len(str(col)) + 2,
                    int(df.iloc[:, j - 1].astype(str).str.len().max() or 8) + 2)
        ws.column_dimensions[get_column_letter(j)].width = min(width, 38)
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    return start_row + 1, last


def style_bars(chart, colours: list[str]) -> None:
    """Paint each bar series explicitly; the default palette is the viewer's."""
    for ser, colour in zip(chart.series, colours):
        ser.graphicalProperties = GraphicalProperties(solidFill=colour)


def style_line(chart, colour: str) -> None:
    """
    Paint the line and switch smoothing off.

    A smoothed line draws values between the measured months that were never
    measured; for a utilisation series that is a plausible-looking invention.
    """
    for ser in chart.series:
        ser.smooth = False
        ser.graphicalProperties = GraphicalProperties()
        ser.graphicalProperties.line = LineProperties(solidFill=colour, w=22000)


def kpi(ws, row: int, col: int, label: str, formula: str, fmt: str,
        note: str = "") -> None:
    """A stat tile: value on top, label under it, optional note beneath."""
    v = ws.cell(row=row, column=col, value=formula)
    v.font = Font(name=FONT, size=18, bold=True, color=ACCENT)
    v.number_format = fmt
    v.alignment = Alignment(horizontal="left")
    l = ws.cell(row=row + 1, column=col, value=label)
    l.font = Font(name=FONT, size=9, bold=True, color=INK)
    if note:
        n = ws.cell(row=row + 2, column=col, value=note)
        n.font = SMALL
        n.alignment = Alignment(wrap_text=True, vertical="top")
    for r in (row, row + 1, row + 2):
        ws.cell(row=r, column=col).fill = PatternFill("solid", fgColor=BAND)


def main() -> None:
    wb = Workbook()

    # =====================================================================
    # Assumptions -- every rate the workbook depends on, in one place
    # =====================================================================
    ws = wb.active
    ws.title = "Assumptions"
    ws["A1"] = "Assumptions"
    ws["A1"].font = H1
    ws["A2"] = ("Blue values on yellow are inputs: change one and every "
                "figure in this workbook recalculates. Everything else is a "
                "formula.")
    ws["A2"].font = SMALL
    hdr = ["Key", "Value", "Unit", "What it means", "Source"]
    for j, h in enumerate(hdr, start=1):
        c = ws.cell(row=4, column=j, value=h)
        c.font, c.fill = HEAD, HEAD_FILL
    for i, a in enumerate(ASSUMPTIONS, start=5):
        ws.cell(row=i, column=1, value=a["key"]).font = BODY
        v = ws.cell(row=i, column=2, value=a["value"])
        v.font, v.fill = INPUT_FONT, INPUT_FILL
        v.number_format = '0.00'
        ws.cell(row=i, column=3, value=a["unit"]).font = BODY
        ws.cell(row=i, column=4, value=a["note"]).font = BODY
        ws.cell(row=i, column=5, value=a["source"]).font = SMALL
    for col, w in zip("ABCDE", (30, 12, 12, 56, 34)):
        ws.column_dimensions[col].width = w
    last_assum = 4 + len(ASSUMPTIONS)
    ws.cell(row=last_assum + 2, column=1,
            value="Named references used by the other sheets:").font = H2
    ws.cell(row=last_assum + 3, column=1,
            value="contribution_per_mile  =  Assumptions!$B$7").font = SMALL
    ws.cell(row=last_assum + 4, column=1,
            value="trailer_daily_holding_cost  =  Assumptions!$B$10").font = SMALL

    # =====================================================================
    # Data sheets
    # =====================================================================
    inv = q("""
        SELECT i.invoice_no AS "Invoice #", d.date AS "Date", d.year_month AS "Month",
               COALESCE(i.unit_no, '(missing)') AS "Unit #", i.asset_type AS "Asset type",
               s.shop_name AS "Shop", s.shop_kind AS "Shop type",
               i.category AS "Category", i.component AS "Component",
               i.payer AS "Payer", i.total_amount AS "Amount",
               CASE WHEN i.category IN ('PM check','Inspection') THEN 'Planned'
                    ELSE 'Unplanned' END AS "Planned?",
               COALESCE(i.flags,'') AS "Flags"
        FROM fact_invoice i
        JOIN dim_date d ON d.date_key = i.date_key
        JOIN dim_shop s ON s.shop_key = i.shop_key
        ORDER BY d.date, i.invoice_no""")

    ws = wb.create_sheet("Data_Invoices")
    first_i, last_i = write_table(ws, inv, name="tblInvoices")
    for r in range(first_i, last_i + 1):
        ws.cell(row=r, column=11).number_format = MONEY2

    am = q("""
        SELECT f.truck_unit AS "Unit #", d.year_month AS "Month",
               t.authority AS "Authority", t.age_years AS "Age",
               COUNT(*) AS "Days",
               SUM(CASE WHEN f.status='OTR' THEN 1 ELSE 0 END) AS "OTR days",
               SUM(CASE WHEN f.status='Maintenance' THEN 1 ELSE 0 END) AS "Shop days",
               SUM(CASE WHEN f.status='Yard' THEN 1 ELSE 0 END) AS "Yard days",
               SUM(CASE WHEN f.status='Off' THEN 1 ELSE 0 END) AS "Off days",
               ROUND(SUM(COALESCE(f.miles,0))) AS "Miles"
        FROM fact_truck_day f
        JOIN dim_date d ON d.date_key = f.date_key
        JOIN dim_truck t ON t.truck_unit = f.truck_unit
        GROUP BY f.truck_unit, d.year_month, t.authority, t.age_years
        ORDER BY d.year_month, f.truck_unit""")
    ws = wb.create_sheet("Data_FleetDays")
    write_table(ws, am, name="tblFleetDays")

    # =====================================================================
    # Summary sheets -- SUMIFS over the data, not values from Python
    # =====================================================================
    shops = sorted(inv["Shop"].unique())
    ws = wb.create_sheet("Summary_Vendor")
    ws["A1"] = "Spend by vendor"
    ws["A1"].font = H1
    ws["A2"] = "Every figure below is a SUMIFS / COUNTIFS over Data_Invoices."
    ws["A2"].font = SMALL
    for j, h in enumerate(["Shop", "Invoices", "Total spend", "Average invoice",
                           "Share of spend", "Cumulative share"], start=1):
        c = ws.cell(row=4, column=j, value=h)
        c.font, c.fill = HEAD, HEAD_FILL
    amt = f"Data_Invoices!$K${first_i}:$K${last_i}"
    shp = f"Data_Invoices!$F${first_i}:$F${last_i}"
    for i, s in enumerate(shops, start=5):
        ws.cell(row=i, column=1, value=s).font = BODY
        ws.cell(row=i, column=2, value=f'=COUNTIFS({shp},$A{i})').number_format = NUM
        ws.cell(row=i, column=3, value=f'=SUMIFS({amt},{shp},$A{i})').number_format = MONEY
        ws.cell(row=i, column=4,
                value=f'=IFERROR($C{i}/$B{i},0)').number_format = MONEY
        ws.cell(row=i, column=5,
                value=f'=IFERROR($C{i}/SUM($C$5:$C${4+len(shops)}),0)').number_format = PCT
        for col in range(1, 7):
            ws.cell(row=i, column=col).font = BODY
    # Cumulative share, in descending-spend order, via a rank-driven SUMIF.
    for i in range(5, 5 + len(shops)):
        ws.cell(row=i, column=6, value=(
            f'=IFERROR(SUMIFS($C$5:$C${4+len(shops)},$C$5:$C${4+len(shops)},'
            f'">="&$C{i})/SUM($C$5:$C${4+len(shops)}),0)')).number_format = PCT
    tot = 5 + len(shops)
    ws.cell(row=tot, column=1, value="TOTAL").font = Font(name=FONT, size=10, bold=True)
    ws.cell(row=tot, column=2, value=f'=SUM(B5:B{tot-1})').number_format = NUM
    ws.cell(row=tot, column=3, value=f'=SUM(C5:C{tot-1})').number_format = MONEY
    ws.cell(row=tot, column=3).font = Font(name=FONT, size=10, bold=True)
    for col, w in zip("ABCDEF", (36, 11, 15, 16, 15, 17)):
        ws.column_dimensions[col].width = w

    # --- monthly -----------------------------------------------------------
    months = sorted(inv["Month"].unique())
    ws = wb.create_sheet("Summary_Monthly")
    ws["A1"] = "Spend and utilisation by month"
    ws["A1"].font = H1
    for j, h in enumerate(["Month", "Planned", "Unplanned", "Total",
                           "Unplanned %", "Tractor-days", "OTR days",
                           "Utilisation %", "Shop days", "Miles"], start=1):
        c = ws.cell(row=3, column=j, value=h)
        c.font, c.fill = HEAD, HEAD_FILL
    mth = f"Data_Invoices!$C${first_i}:$C${last_i}"
    pln = f"Data_Invoices!$L${first_i}:$L${last_i}"
    fd_last = 1 + len(am)
    fm = f"Data_FleetDays!$B$2:$B${fd_last}"
    for i, m in enumerate(months, start=4):
        ws.cell(row=i, column=1, value=m).font = BODY
        ws.cell(row=i, column=2,
                value=f'=SUMIFS({amt},{mth},$A{i},{pln},"Planned")').number_format = MONEY
        ws.cell(row=i, column=3,
                value=f'=SUMIFS({amt},{mth},$A{i},{pln},"Unplanned")').number_format = MONEY
        ws.cell(row=i, column=4, value=f'=B{i}+C{i}').number_format = MONEY
        ws.cell(row=i, column=5, value=f'=IFERROR(C{i}/D{i},0)').number_format = PCT
        ws.cell(row=i, column=6,
                value=f'=SUMIFS(Data_FleetDays!$E$2:$E${fd_last},{fm},$A{i})').number_format = NUM
        ws.cell(row=i, column=7,
                value=f'=SUMIFS(Data_FleetDays!$F$2:$F${fd_last},{fm},$A{i})').number_format = NUM
        ws.cell(row=i, column=8, value=f'=IFERROR(G{i}/F{i},0)').number_format = PCT
        ws.cell(row=i, column=9,
                value=f'=SUMIFS(Data_FleetDays!$G$2:$G${fd_last},{fm},$A{i})').number_format = NUM
        ws.cell(row=i, column=10,
                value=f'=SUMIFS(Data_FleetDays!$J$2:$J${fd_last},{fm},$A{i})').number_format = NUM
        for col in range(1, 11):
            ws.cell(row=i, column=col).font = BODY
    m_last = 3 + len(months)
    for col, w in zip("ABCDEFGHIJ", (10, 13, 13, 13, 13, 14, 11, 14, 11, 12)):
        ws.column_dimensions[col].width = w

    # --- per tractor -------------------------------------------------------
    units = sorted(am["Unit #"].astype(str).unique())
    ws = wb.create_sheet("Summary_Asset")
    ws["A1"] = "Cost per tractor"
    ws["A1"].font = H1
    ws["A2"] = ("Cost per mile is maintenance invoices divided by miles run. "
                "Margin exposed uses contribution_per_mile from Assumptions.")
    ws["A2"].font = SMALL
    for j, h in enumerate(["Unit #", "Invoices", "Spend", "Miles",
                           "Cost / mile", "Shop days", "OTR days",
                           "Margin forgone in shop"], start=1):
        c = ws.cell(row=4, column=j, value=h)
        c.font, c.fill = HEAD, HEAD_FILL
    unit_col = f"Data_Invoices!$D${first_i}:$D${last_i}"
    fu = f"Data_FleetDays!$A$2:$A${fd_last}"
    for i, u in enumerate(units, start=5):
        ws.cell(row=i, column=1, value=str(u)).font = BODY
        ws.cell(row=i, column=2, value=f'=COUNTIFS({unit_col},$A{i})').number_format = NUM
        ws.cell(row=i, column=3, value=f'=SUMIFS({amt},{unit_col},$A{i})').number_format = MONEY
        ws.cell(row=i, column=4,
                value=f'=SUMIFS(Data_FleetDays!$J$2:$J${fd_last},{fu},$A{i})').number_format = NUM
        ws.cell(row=i, column=5, value=f'=IFERROR($C{i}/$D{i},0)').number_format = RATE
        ws.cell(row=i, column=6,
                value=f'=SUMIFS(Data_FleetDays!$G$2:$G${fd_last},{fu},$A{i})').number_format = NUM
        ws.cell(row=i, column=7,
                value=f'=SUMIFS(Data_FleetDays!$F$2:$F${fd_last},{fu},$A{i})').number_format = NUM
        ws.cell(row=i, column=8, value=(
            f'=IFERROR($F{i}*($D{i}/MAX($G{i},1))*Assumptions!$B$7,0)')).number_format = MONEY
        for col in range(1, 9):
            ws.cell(row=i, column=col).font = BODY
    a_last = 4 + len(units)
    for col, w in zip("ABCDEFGH", (10, 11, 13, 12, 12, 11, 11, 22))  :
        ws.column_dimensions[col].width = w

    # =====================================================================
    # Dashboard
    # =====================================================================
    ws = wb.create_sheet("Dashboard", 0)
    ws.sheet_view.showGridLines = False
    ws["A1"] = "FleetOps - Maintenance & Utilisation Dashboard"
    ws["A1"].font = H1
    ws["A2"] = ("Twelve months of tractor and trailer operations. Every tile "
                "and chart is a live formula over the data sheets.")
    ws["A2"].font = SMALL

    kpi(ws, 4, 1, "Total maintenance spend",
        f"=Summary_Vendor!$C${tot}", MONEY, "shop invoices only")
    kpi(ws, 4, 3, "Invoices processed",
        f"=Summary_Vendor!$B${tot}", NUM, "across 12 vendors")
    kpi(ws, 4, 5, "Top vendor share",
        f"=MAX(Summary_Vendor!$E$5:$E${tot-1})", PCT,
        "one shop; no price benchmark")
    kpi(ws, 4, 7, "Unplanned share of spend",
        f"=IFERROR(SUM(Summary_Monthly!$C$4:$C${m_last})"
        f"/SUM(Summary_Monthly!$D$4:$D${m_last}),0)", PCT,
        "reactive, not scheduled")
    kpi(ws, 8, 1, "Fleet utilisation",
        f"=IFERROR(SUM(Summary_Monthly!$G$4:$G${m_last})"
        f"/SUM(Summary_Monthly!$F$4:$F${m_last}),0)", PCT,
        "share of tractor-days running")
    kpi(ws, 8, 3, "Miles run",
        f"=SUM(Summary_Monthly!$J$4:$J${m_last})", NUM, "across the fleet")
    kpi(ws, 8, 5, "All-asset cost per mile",
        f"=IFERROR(Summary_Vendor!$C${tot}"
        f"/SUM(Summary_Monthly!$J$4:$J${m_last}),0)", RATE,
        "tractor + trailer invoices per tractor-mile")
    kpi(ws, 8, 7, "Days in the shop",
        f"=SUM(Summary_Monthly!$I$4:$I${m_last})", NUM, "tractor-days lost")

    for col in "ACEG":
        ws.column_dimensions[col].width = 24
    for col in "BDFH":
        ws.column_dimensions[col].width = 3
    ws.row_dimensions[6].height = 30
    ws.row_dimensions[10].height = 30

    # --- charts ------------------------------------------------------------
    ch = BarChart()
    ch.type, ch.style = "col", 10
    ch.title = "Monthly spend: planned vs unplanned"
    ch.grouping, ch.overlap = "stacked", 100
    ch.roundedCorners = False
    data = Reference(wb["Summary_Monthly"], min_col=2, max_col=3,
                     min_row=3, max_row=m_last)
    cats = Reference(wb["Summary_Monthly"], min_col=1, min_row=4, max_row=m_last)
    ch.add_data(data, titles_from_data=True)
    ch.set_categories(cats)
    ch.y_axis.title = "USD"
    ch.x_axis.title = "Month"
    ch.height, ch.width = 8.2, 17
    for obj in (ch.legend, ch.title, ch.x_axis.title, ch.y_axis.title):
        if obj is not None:
            obj.overlay = False
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    style_bars(ch, [SERIES_1, SERIES_2])
    ws.add_chart(ch, "A13")

    ch2 = LineChart()
    ch2.title = "Fleet utilisation by month"
    ch2.style = 12
    ch2.roundedCorners = False
    d2 = Reference(wb["Summary_Monthly"], min_col=8, min_row=3, max_row=m_last)
    ch2.add_data(d2, titles_from_data=True)
    ch2.set_categories(cats)
    ch2.y_axis.title = "Share of tractor-days"
    ch2.x_axis.title = "Month"
    ch2.y_axis.numFmt = "0%"
    ch2.height, ch2.width = 8.2, 17
    for obj in (ch2.legend, ch2.title, ch2.x_axis.title, ch2.y_axis.title):
        if obj is not None:
            obj.overlay = False
    ch2.x_axis.delete = False
    ch2.y_axis.delete = False
    style_line(ch2, SERIES_1)
    ch2.legend = None
    ws.add_chart(ch2, "A31")

    ch3 = BarChart()
    ch3.type, ch3.style = "bar", 10
    ch3.title = "Spend by vendor"
    ch3.roundedCorners = False
    d3 = Reference(wb["Summary_Vendor"], min_col=3, min_row=4, max_row=tot - 1)
    c3 = Reference(wb["Summary_Vendor"], min_col=1, min_row=5, max_row=tot - 1)
    ch3.add_data(d3, titles_from_data=True)
    ch3.set_categories(c3)
    ch3.height, ch3.width = 11, 17
    for obj in (ch3.legend, ch3.title):
        if obj is not None:
            obj.overlay = False
    ch3.x_axis.delete = False
    ch3.y_axis.delete = False
    style_bars(ch3, [SERIES_1])
    ch3.legend = None
    ws.add_chart(ch3, "J13")

    ch4 = BarChart()
    ch4.type, ch4.style = "bar", 10
    ch4.title = "Tractor maintenance cost per mile"
    ch4.roundedCorners = False
    d4 = Reference(wb["Summary_Asset"], min_col=5, min_row=4, max_row=a_last)
    c4 = Reference(wb["Summary_Asset"], min_col=1, min_row=5, max_row=a_last)
    ch4.add_data(d4, titles_from_data=True)
    ch4.set_categories(c4)
    ch4.height, ch4.width = 13, 17
    for obj in (ch4.legend, ch4.title):
        if obj is not None:
            obj.overlay = False
    ch4.x_axis.delete = False
    ch4.y_axis.delete = False
    style_bars(ch4, [SERIES_1])
    ch4.legend = None
    ws.add_chart(ch4, "J31")

    # Print and export as a single landscape page, so the dashboard reads as
    # one view rather than four fragments split down column boundaries.
    ws.print_area = "A1:V58"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.3
    ws.page_margins.top = ws.page_margins.bottom = 0.3

    # =====================================================================
    # README sheet
    # =====================================================================
    ws = wb.create_sheet("README")
    lines = [
        ("FleetOps maintenance & utilisation workbook", H1),
        ("", BODY),
        ("What this is", H2),
        ("Twelve months of tractor and trailer operations for a 51-asset mixed "
         "fleet: every maintenance invoice, every asset-day, and the "
         "utilisation and cost figures derived from them.", BODY),
        ("", BODY),
        ("Scope of the cost figures", H2),
        ("Shop maintenance and repair invoices only. Fuel, tolls, driver pay, "
         "insurance, tractor lease and warranty-covered work are not part of "
         "this workflow and are not in this data.", BODY),
        ("", BODY),
        ("How it is built", H2),
        ("Data_Invoices and Data_FleetDays hold the cleaned records. Every "
         "Summary sheet is SUMIFS / COUNTIFS over those two, and the Dashboard "
         "reads the Summary sheets. Nothing is a pasted value, so editing an "
         "assumption or a data row updates every figure.", BODY),
        ("", BODY),
        ("Assumptions", H2),
        ("The Assumptions sheet holds every rate the derived figures depend on, "
         "in blue on yellow. Margin figures rest on contribution_per_mile and "
         "should be read as an order of magnitude, not a measured loss.", BODY),
        ("", BODY),
        ("Refreshing", H2),
        ("Run `python -m src.fleetops.pipeline` then "
         "`python scripts/build_excel_dashboard.py` in the repository.", BODY),
    ]
    for i, (text, font) in enumerate(lines, start=1):
        c = ws.cell(row=i, column=1, value=text)
        c.font = font
        c.alignment = Alignment(wrap_text=True, vertical="top")
    ws.column_dimensions["A"].width = 108
    for i in (4, 7, 11, 14, 17):
        ws.row_dimensions[i].height = 46

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)
    print(f"written: {OUT.relative_to(ROOT)}")
    print(f"  sheets: {', '.join(wb.sheetnames)}")
    print(f"  invoices {len(inv)}  asset-months {len(am)}  "
          f"vendors {len(shops)}  tractors {len(units)}")


if __name__ == "__main__":
    main()
