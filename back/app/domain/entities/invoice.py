from dataclasses import dataclass
from datetime import date


#Este invoice (factura) es lo que la clinica tiene que saber para poder emitir la factura, y lo que devuelve ARCA cuando la emite.

@dataclass(frozen=True) #el frozen=True hace que la clase sea inmutable, es decir, que sus atributos no puedan ser modificados después de la creación del objeto.
class DatosFactura:
    """Lo que el negocio sabe de una factura antes de emitirla"""
    dni: str
    importe_ars_cents: int
    fecha_servicio: date
    # Día en que se emite: ARCA no acepta un comprobante con fecha anterior al último emitido.
    fecha_emision: date
    # TODO: hace falta algo más? Como el codigo de estudio para mostrarlo?



@dataclass(frozen=True)
class FacturaEmitida:
    """Lo que devuelve ARCA cuando autoriza la factura."""
    tipo:int
    punto_venta:int
    numero:int
    cae:str
    vencimiento_cae:date
