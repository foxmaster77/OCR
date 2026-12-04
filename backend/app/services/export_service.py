import csv
from io import BytesIO, StringIO

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import InventoryItem, Invoice


def generate_excel_report(db: Session) -> bytes:
    wb = Workbook()
    ws_inv = wb.active
    ws_inv.title = "Invoices"

    header_fill = PatternFill(start_color="0F2942", end_color="0F2942", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)

    inv_headers = [
        "ID",
        "Invoice Number",
        "Invoice Date",
        "Supplier",
        "GSTIN",
        "Status",
        "Taxable Amount",
        "CGST",
        "SGST",
        "IGST",
        "Grand Total",
    ]
    ws_inv.append(inv_headers)
    for cell in ws_inv[1]:
        cell.fill = header_fill
        cell.font = header_font

    invoices = db.scalars(select(Invoice).order_by(Invoice.created_at.desc())).all()
    for inv in invoices:
        ws_inv.append(
            [
                inv.id,
                inv.invoice_number or "",
                inv.invoice_date.isoformat() if inv.invoice_date else "",
                inv.supplier_name_raw or "",
                inv.supplier_gstin_raw or "",
                inv.status,
                float(inv.taxable_amount) if inv.taxable_amount is not None else None,
                float(inv.cgst_amount) if inv.cgst_amount is not None else None,
                float(inv.sgst_amount) if inv.sgst_amount is not None else None,
                float(inv.igst_amount) if inv.igst_amount is not None else None,
                float(inv.grand_total) if inv.grand_total is not None else None,
            ]
        )

    ws_stock = wb.create_sheet(title="Inventory")
    stock_headers = [
        "ID",
        "Product Name",
        "Manufacturer",
        "HSN",
        "Batch Number",
        "Expiry Date",
        "Pack Size",
        "Qty On Hand",
        "Free Qty",
        "MRP",
        "Last Rate",
    ]
    ws_stock.append(stock_headers)
    for cell in ws_stock[1]:
        cell.fill = header_fill
        cell.font = header_font

    items = db.scalars(select(InventoryItem).order_by(InventoryItem.product_name.asc())).all()
    for item in items:
        ws_stock.append(
            [
                item.id,
                item.product_name,
                item.manufacturer or "",
                item.hsn_code or "",
                item.batch_number,
                item.expiry_date or "",
                item.pack_size,
                float(item.quantity_on_hand),
                float(item.free_quantity_on_hand),
                float(item.mrp) if item.mrp is not None else None,
                float(item.last_purchase_rate) if item.last_purchase_rate is not None else None,
            ]
        )

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generate_csv_report(db: Session) -> str:
    out = StringIO()
    writer = csv.writer(out)
    writer.writerow(
        ["ID", "Invoice Number", "Invoice Date", "Supplier", "GSTIN", "Status", "Grand Total", "Created At"]
    )
    invoices = db.scalars(select(Invoice).order_by(Invoice.created_at.desc())).all()
    for inv in invoices:
        writer.writerow(
            [
                inv.id,
                inv.invoice_number or "",
                inv.invoice_date.isoformat() if inv.invoice_date else "",
                inv.supplier_name_raw or "",
                inv.supplier_gstin_raw or "",
                inv.status,
                str(inv.grand_total) if inv.grand_total is not None else "",
                inv.created_at.isoformat(),
            ]
        )
    return out.getvalue()
