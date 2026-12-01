from typing import Protocol
from app.domain.entities.invoice import DatosFactura, FacturaEmitida

#esta clase sirve para definir la interfaz que debe implementar cualquier clase que se encargue de emitir facturas.
class InvoiceIssuer(Protocol):
    async def emitir(self, datos: DatosFactura) -> FacturaEmitida:
        """Emite una factura a partir de los datos de la misma y devuelve la factura emitida."""
        ... #los ... indican que este método no tiene implementación, ya que es una interfaz. 
        #Las clases que implementen esta interfaz deberán proporcionar su propia implementación de este método.
        #Es como un método abstracto en otros lenguajes de programación.