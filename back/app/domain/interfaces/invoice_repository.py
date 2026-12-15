from typing import Protocol, Any

#esta clase (Interfaz que define métodos) define los pasos para manejar facturas en la base de datos.
#Cualquier clase que implemente esta interfaz debe proporcionar su propia implementación de estos métodos:

# for operation: cuando se quiere saber si ya hay una factura para un pago específico.
# for study: cuando se quiere saber si ya hay una factura para un estudio.
# add: para agregar una nueva factura a la base de datos.
# commit: para confirmar los cambios en la base de datos.
# rollback: para revertir los cambios en la base de datos.

class InvoiceRepository(Protocol):
    def for_operation(self, operation_id: int) -> Any:
        ... # ¿ya hay factura para este pago?

    def for_study(self, study_id: int) -> Any:
        ... # ¿ya hay factura para este estudio?

    def claim_retry(self, invoice_id: int) -> bool:
        ... # pasa la factura de error a pendiente; False si otro ya la tomó

    def add(self, invoice:Any) -> None:
        ... # agrega una nueva factura a la base de datos

    def commit(self) -> None:
        ... # confirma los cambios en la base de datos

    def rollback(self) -> None:
        ... # revierte los cambios en la base de datos