"""PDF de la factura electrónica emitida en modo desarrollo (sin validez fiscal)."""
from app.infrastructure.appointment_documents import NEXT_LINE, _document, _line


def pesos(cents: int) -> str:
    """$ 500.000,00: punto de miles y coma decimal."""
    miles = f"{cents // 100:,}".replace(",", ".")
    return f"$ {miles},{cents % 100:02d}"


def invoice_pdf(invoice, dni: str) -> bytes:
    pdf = _document(f"Factura C {invoice.punto_venta:05d}-{invoice.numero:08d}")
    _line(pdf, "CAE:", invoice.cae)
    _line(pdf, "Vencimiento CAE:", invoice.vencimiento_cae.strftime("%d/%m/%Y"))
    _line(pdf, "DNI:", dni)
    _line(pdf, "Importe:", pesos(invoice.amount_ars_cents))
    pdf.ln(6)
    pdf.set_font("Helvetica", "B", 12)
    # Helvetica no tiene la raya (–): se usa un guion común.
    pdf.multi_cell(0, 8, "Comprobante de prueba - sin validez fiscal", **NEXT_LINE)
    return bytes(pdf.output())
