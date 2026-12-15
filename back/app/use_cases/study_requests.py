"""Alta de la solicitud de estudio (EC-10), presupuesto (EC-11) y reanálisis (EC-14)."""

from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from app.domain.entities.budget import (
    calculate_budget,
    combine_genes,
    normalize_gene,
    reanalysis_discount_cents,
    to_cents,
)
from app.domain.entities.logistics import SampleStatus
from app.domain.entities.roles import UserRole
from app.domain.entities.study import StudyStatus
from app.domain.entities.study_request import GeneRef, PathologyRef, StudyRequest
from app.domain.entities.user import AuthenticatedUser
from app.config import get_settings
from app.domain.interfaces.gene_catalog import GeneCatalogGateway
from app.domain.interfaces.study_notifier import StudyNotifier
from app.domain.interfaces.study_request_repository import StudyRequestRepository
from app.use_cases.study_notifications import NoStudyNotifications, notify
from app.use_cases.study_request_errors import StudyRequestConflictError
from app.use_cases.study_request_views import (
    NO_ACCESS_MESSAGE,
    analyzed_genes,
    budget_to_dict,
    ensure_can_view,
    study_detail,
    study_summary,
)

# Límite de sugerencias que se piden a Apigen al validar un gen agregado a mano.
GENE_LOOKUP_LIMIT = 50


def _unique_codes(codes: Iterable[str], *, required: bool = True) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for code in codes:
        normalized = code.strip().upper()
        if not normalized:
            raise ValueError("El código de patología no puede estar vacío.")
        seen.setdefault(normalized, None)
    if required and not seen:
        raise ValueError("Elegí al menos una patología.")
    return tuple(seen)


NO_PATIENT_ACCESS_MESSAGE = "El paciente no existe o no está disponible para tu perfil."

class StudyRequestService:
    def __init__(
        self,
        repo: StudyRequestRepository,
        genes: GeneCatalogGateway,
        notifier: StudyNotifier | None = None,
        samples: Any = None,
    ):
        self._repo = repo
        self._genes = genes
        self._notifier = notifier or NoStudyNotifications()
        self._samples = samples

    # --- Catálogo para armar la solicitud (Apigen) ---

    async def catalogo(self) -> list[dict[str, Any]]:
        return [
            {
                "code": item["codigo"],
                "name": item.get("nombre") or item["codigo"],
                "genes": list(combine_genes(item["genes"])) if item["genes"] else [],
            }
            for item in await self._genes.listar_patologias_grupo(
                get_settings().apigen_group_id
            )
        ]

    async def buscar_genes(self, prefijo: str) -> list[str]:
        return await self._genes.buscar_genes(prefijo)

    # --- EC-10: alta de la solicitud ---

    async def crear(
        self,
        *,
        physician_id: int,
        patient_id: int,
        pathology_codes: Iterable[str],
        additional_genes: Iterable[str] = (),
        include_secondary_findings: bool = False,
        check_patient_access: bool = False,
    ) -> dict[str, Any]:
        codes = _unique_codes(pathology_codes)
        if check_patient_access:
            # Mismo mensaje que si no existiera: no revela fichas ajenas.
            if not self._repo.physician_can_access_patient(patient_id, physician_id):
                raise LookupError(NO_PATIENT_ACCESS_MESSAGE)
        elif not self._repo.patient_exists(patient_id):
            raise LookupError("El paciente no existe.")
        pathologies, genes, pathology_genes = await self.preparar_estudio(codes, additional_genes)
        return self.crear_preparado(
            physician_id=physician_id,
            patient_id=patient_id,
            pathologies=pathologies,
            genes=genes,
            pathology_genes=pathology_genes,
            include_secondary_findings=include_secondary_findings,
        )

    async def preparar_estudio(
        self, pathology_codes: Iterable[str], additional_genes: Iterable[str] = ()
    ) -> tuple[list[PathologyRef], tuple[GeneRef, ...], dict[str, list[str]]]:
        """Valida patologías y genes contra Apigen sin escribir nada (también lo usa el alta de paciente)."""
        return await self._pathologies_and_genes(_unique_codes(pathology_codes), additional_genes)

    def crear_preparado(
        self,
        *,
        physician_id: int,
        patient_id: int,
        pathologies: list[PathologyRef],
        genes: tuple[GeneRef, ...],
        pathology_genes: dict[str, list[str]],
        include_secondary_findings: bool,
        commit: bool = True,
    ) -> dict[str, Any]:
        """Crea el estudio ya validado. Con commit=False lo confirma quien abrió la transacción."""
        study = self._repo.create_study(
            patient_id=patient_id,
            physician_id=physician_id,
            include_secondary_findings=include_secondary_findings,
            pathologies=pathologies,
            genes=genes,
            pathology_genes=pathology_genes,
        )
        if commit:
            self._repo.commit()
        return study_detail(self._repo, study)

    async def _pathologies_and_genes(
        self,
        codes: tuple[str, ...],
        additional_genes: Iterable[str],
        already_analyzed: frozenset[str] = frozenset(),
    ) -> tuple[list[PathologyRef], tuple[GeneRef, ...], dict[str, list[str]]]:
        catalog = {
            item["codigo"].strip().upper(): item
            for item in (
                await self._genes.listar_patologias_grupo(
                    get_settings().apigen_group_id
                )
                if codes
                else []
            )
        }
        pathologies: list[PathologyRef] = []
        gene_groups: list[list[str]] = []
        for code in codes:
            item = catalog.get(code)
            if item is None:
                raise ValueError(f"La patología {code} no existe en el catálogo de genes.")
            pathologies.append(
                PathologyRef(code=item["codigo"], name=item.get("nombre") or item["codigo"])
            )
            gene_groups.append(item["genes"])

        # Los genes de varias patologías se unen sin repetir; no se infiere ninguna relación médica.
        # En un reanálisis se descartan los genes que ya se analizaron en ese exoma.
        catalog_genes = tuple(
            symbol for symbol in combine_genes(*gene_groups) if symbol not in already_analyzed
        )
        requested = combine_genes(additional_genes)
        repeated = [symbol for symbol in requested if symbol in already_analyzed]
        if repeated:
            raise ValueError(
                "Estos genes ya se analizaron en este exoma: " + ", ".join(repeated) + "."
            )
        already = set(catalog_genes)
        manual_genes = tuple(symbol for symbol in requested if symbol not in already)
        for symbol in manual_genes:
            await self._ensure_gene_exists(symbol)

        genes = tuple(GeneRef(symbol, "catalogo") for symbol in catalog_genes) + tuple(
            GeneRef(symbol, "manual") for symbol in manual_genes
        )
        pathology_genes = {
            pathology.code: list(combine_genes(
                (symbol for symbol in group if symbol not in already_analyzed),
                requested,
            ))
            for pathology, group in zip(pathologies, gene_groups)
        }
        if not genes and already_analyzed:
            raise ValueError(
                "Todos los genes elegidos ya se analizaron en este exoma: sumá otros genes."
            )
        # Falla si no hay ningún gen: sin genes no hay nada que presupuestar.
        calculate_budget(gene.symbol for gene in genes)
        return pathologies, genes, pathology_genes

    # --- EC-14: reanálisis ---

    async def solicitar_reanalisis(
        self,
        original_study_id: int,
        actor: AuthenticatedUser,
        *,
        pathology_codes: Iterable[str] = (),
        additional_genes: Iterable[str] = (),
        include_secondary_findings: bool = False,
    ) -> dict[str, Any]:
        """Nuevo análisis del mismo exoma: estudio nuevo vinculado al de origen, sin extracción."""
        origin = self._study(original_study_id)
        self._ensure_requesting_physician(origin, actor)
        if origin.status != StudyStatus.RESULT_AVAILABLE:
            raise StudyRequestConflictError(
                "Solo se puede pedir un reanálisis de un estudio con resultado disponible."
            )
        codes = _unique_codes(pathology_codes, required=False)
        pathologies, genes, pathology_genes = await self._pathologies_and_genes(
            codes, additional_genes, frozenset(analyzed_genes(self._repo, origin))
        )
        study = self._repo.create_study(
            patient_id=origin.patient_id,
            physician_id=actor.id,
            include_secondary_findings=include_secondary_findings,
            pathologies=pathologies,
            genes=genes,
            pathology_genes=pathology_genes,
            original_study_id=origin.id,
        )
        self._repo.commit()
        await notify(self._notifier.reanalisis_solicitado, study)
        return study_detail(self._repo, study)

    def _ensure_requesting_physician(
        self, origin: StudyRequest, actor: AuthenticatedUser
    ) -> None:
        """Lo pide el médico del estudio; en estudios sin médico solicitante, el del paciente."""
        if actor.role is UserRole.SUPER_ADMIN:
            return
        if actor.role is UserRole.TREATING_PHYSICIAN:
            owner = origin.physician_id
            if owner is None:
                owner = self._repo.patient_physician_id(origin.patient_id)
            if owner == actor.id:
                return
        raise PermissionError(NO_ACCESS_MESSAGE)

    async def _ensure_gene_exists(self, symbol: str) -> None:
        found = await self._genes.buscar_genes(symbol, limit=GENE_LOOKUP_LIMIT)
        if symbol not in {normalize_gene(candidate) for candidate in found}:
            raise ValueError(f"El gen {symbol} no existe en el catálogo de genes.")

    # --- Consultas ---

    def obtener(self, study_id: int, actor: AuthenticatedUser) -> dict[str, Any]:
        study = self._study(study_id)
        ensure_can_view(self._repo, study, actor)
        return study_detail(self._repo, study)

    def listar(self, actor: AuthenticatedUser) -> list[dict[str, Any]]:
        if actor.role is UserRole.TREATING_PHYSICIAN:
            studies = self._repo.list_studies(physician_id=actor.id)
        elif actor.role in (UserRole.LAB_ADMINISTRATOR, UserRole.SUPER_ADMIN):
            studies = self._repo.list_studies()
        elif actor.role is UserRole.PATIENT:
            patient_id = self._repo.patient_id_for_user(actor.id)
            studies = (
                self._repo.list_studies(patient_id=patient_id)
                if patient_id is not None
                else []
            )
        else:
            raise PermissionError(NO_ACCESS_MESSAGE)
        return [
            study_summary(study, self._repo.patient_full_name(study.patient_id))
            for study in studies
        ]

    def cambiar_estado(
        self, study_id: int, actor: AuthenticatedUser, status: StudyStatus
    ) -> dict[str, Any]:
        if actor.role not in (UserRole.LAB_ADMINISTRATOR, UserRole.SUPER_ADMIN):
            raise PermissionError(NO_ACCESS_MESSAGE)
        study = self._study(study_id)
        if study.status != status:
            if not self._repo.transition_status(study_id, study.status, status):
                raise StudyRequestConflictError(
                    "El estado del estudio cambió mientras se procesaba la solicitud."
                )
            self._repo.commit()
        return study_detail(self._repo, self._study(study_id))

    # --- Cambio manual de estado de la muestra (página de estados de administración) ---

    @staticmethod
    def _sample_view(sample: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": sample["id"], "status": sample["status"], "is_current": sample["is_current"],
            "volume_ml": float(sample["volume_ml"]) if sample.get("volume_ml") is not None else None,
        }

    def _ensure_admin(self, actor: AuthenticatedUser) -> None:
        if actor.role not in (UserRole.LAB_ADMINISTRATOR, UserRole.SUPER_ADMIN):
            raise PermissionError(NO_ACCESS_MESSAGE)

    def listar_muestras(self, study_id: int, actor: AuthenticatedUser) -> list[dict[str, Any]]:
        self._ensure_admin(actor)
        self._study(study_id)
        return [self._sample_view(sample) for sample in self._samples.samples_with_events(study_id)]

    def cambiar_estado_muestra(
        self, study_id: int, sample_id: int, actor: AuthenticatedUser, status: SampleStatus
    ) -> dict[str, Any]:
        """Cambio manual del estado de una muestra del estudio, con evento registrado.

        Espeja `cambiar_estado` (manual, de administración): no sigue SAMPLE_TRANSITIONS.
        Descartar usa la vía de descarte real (la muestra deja de ser la vigente).
        """
        self._ensure_admin(actor)
        self._study(study_id)
        sample = next(
            (s for s in self._samples.samples_with_events(study_id) if s["id"] == sample_id), None
        )
        if sample is None:
            raise LookupError("La muestra no existe para este estudio.")
        current = SampleStatus(sample["status"])
        if current == status:
            return self._sample_view(sample)
        now = datetime.now(UTC)
        if status is SampleStatus.DISCARDED:
            changed = self._samples.discard(sample_id, current.value)
            if changed:
                self._samples.add_event(sample_id, current.value, status.value, now, actor.id)
        else:
            changed = self._samples.change_status(
                [sample_id], current.value, status.value, now, actor.id
            ) == 1
        if not changed:
            raise StudyRequestConflictError(
                "El estado de la muestra cambió mientras se procesaba la solicitud."
            )
        self._samples.commit()
        refreshed = next(
            s for s in self._samples.samples_with_events(study_id) if s["id"] == sample_id
        )
        return self._sample_view(refreshed)

    # --- EC-11: presupuesto ---

    def emitir_presupuesto(
        self, study_id: int, actor: AuthenticatedUser
    ) -> dict[str, Any]:
        study = self._study(study_id)
        if study.status != StudyStatus.CREATED:
            raise StudyRequestConflictError(
                "El presupuesto solo se emite para estudios en estado 'creado'."
            )
        if self._repo.get_budget(study_id) is not None:
            raise StudyRequestConflictError("El estudio ya tiene un presupuesto emitido.")
        priced = calculate_budget(gene.symbol for gene in study.genes)
        gross_cents = to_cents(priced.total)
        discount = reanalysis_discount_cents(gross_cents) if study.is_reanalysis else 0
        budget = self._repo.create_budget(
            study_id=study_id,
            gene_count=priced.gene_count,
            base_cents=to_cents(priced.base_amount),
            extra_genes=priced.extra_genes,
            extra_cents=to_cents(priced.extra_amount),
            total_cents=gross_cents - discount,
            currency=priced.currency,
            issued_by_user_id=actor.id,
            discount_cents=discount,
        )
        self._repo.commit()
        return budget_to_dict(budget, None)

    def registrar_recepcion_datos(
        self, study_id: int, actor: AuthenticatedUser
    ) -> dict[str, Any]:
        """Recepción administrativa de los datos secuenciados: en viaje -> en bioinformática.

        Una sola recepción: un reintento devuelve el detalle tal como quedó, sin tocar
        fecha, responsable ni un estado posterior (en análisis o terminado).
        """
        if actor.role not in (UserRole.LAB_ADMINISTRATOR, UserRole.SUPER_ADMIN):
            raise PermissionError(NO_ACCESS_MESSAGE)
        study = self._study(study_id)
        if study.data_received_at is not None:
            return study_detail(self._repo, study)
        if study.status != StudyStatus.IN_TRANSIT_TO_KOREA:
            raise StudyRequestConflictError(
                "Solo se pueden registrar los datos de un estudio en viaje a Corea."
            )
        if not self._repo.register_data_reception(
            study_id, user_id=actor.id, received_at=datetime.now(UTC)
        ):
            # Otro pedido ganó la carrera: si ya hay recepción, se devuelve tal como quedó.
            refreshed = self._study(study_id)
            if refreshed.data_received_at is not None:
                return study_detail(self._repo, refreshed)
            raise StudyRequestConflictError(
                "Solo se pueden registrar los datos de un estudio en viaje a Corea."
            )
        self._repo.commit()
        return study_detail(self._repo, self._study(study_id))

    def obtener_presupuesto(
        self, study_id: int, actor: AuthenticatedUser
    ) -> dict[str, Any]:
        study = self._study(study_id)
        ensure_can_view(self._repo, study, actor)
        budget = self._repo.get_budget(study_id)
        if budget is None:
            raise LookupError("El estudio todavía no tiene presupuesto.")
        return budget_to_dict(budget, self._repo.get_coverage_request(study_id))

    def _study(self, study_id: int):
        study = self._repo.get_study(study_id)
        if study is None:
            raise LookupError("El estudio no existe.")
        return study
