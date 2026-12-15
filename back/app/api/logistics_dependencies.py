"""Roles de logística (turnos, extracción, transporte, lotes y envío) que además dejan el autor de la auditoría."""
from fastapi import Depends
from sqlalchemy.orm import Session

from app.api.catalog_dependencies import require_roles
from app.api.dependencies import get_database_session
from app.domain.entities.roles import UserRole
from app.domain.entities.user import AuthenticatedUser
from app.infrastructure.database.audit_models import ACTOR_KEY
from app.infrastructure.database.models import Usuario


def audited_roles(*roles: UserRole):
    """Como `require_roles`, y carga quién hace el pedido en la sesión para el registro de auditoría.

    En la sesión y no en un contextvar: las dependencias sync corren en el threadpool con una copia del
    contexto, así que un contextvar cargado acá no llegaría al endpoint. La sesión es la misma en todo el pedido.
    """
    def authorize(user: AuthenticatedUser = Depends(require_roles(*roles)),
                  session: Session = Depends(get_database_session)) -> AuthenticatedUser:
        account = session.get(Usuario, user.id)  # ya está en la sesión: lo cargó get_current_user
        session.info[ACTOR_KEY] = (user.id, f"{account.first_name} {account.last_name}")
        return user
    return authorize


# Rol transportista (decisión 016): hace el recorrido del día. El administrativo genera las órdenes pero ya no
# retira ni registra la llegada. Si cambia, hay que cambiar también TRANSPORT_ROLES del front.
TRANSPORT_ROLES = (UserRole.TRANSPORTER,)
transporter = audited_roles(*TRANSPORT_ROLES)
lab_administrator = audited_roles(UserRole.LAB_ADMINISTRATOR)
# PROVISORIO (decisión 016): el transportista elige su provincia de las órdenes del día hasta que la tenga su usuario.
route_viewers = audited_roles(UserRole.LAB_ADMINISTRATOR, *TRANSPORT_ROLES)
patient = audited_roles(UserRole.PATIENT)
