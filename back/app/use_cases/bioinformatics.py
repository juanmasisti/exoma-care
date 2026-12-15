from datetime import date, timedelta
from typing import Any, Protocol
from uuid import uuid4

from app.domain.entities.roles import UserRole
from app.domain.entities.study import BIOINFORMATICS_STATUSES, StudyStatus
from app.domain.interfaces.study_repository import StudyRepository

RESULT_AVAILABLE_STATUS = StudyStatus.RESULT_AVAILABLE
RESULT_NOTIFICATION_MESSAGE = (
    "Hay un resultado de estudio disponible en EXOMA CARE. "
    "Inicia sesion para consultarlo de forma segura."
)


class ApigenBioinformaticsGateway(Protocol):
    async def buscar_variantes(
        self, gen: str, hgvs_c: str | None, limit: int, offset: int
    ) -> tuple[list[dict[str, Any]], int]: ...

    async def resultado_diagnostico(
        self, patologia: str, variantes: list[str]
    ) -> Any: ...

    async def hallazgos_secundarios(
        self, variantes: list[str], excluir_patologias: list[str]
    ) -> Any: ...


class CDSSCatalogGateway(Protocol):
    async def obtener_patologias(self) -> list[dict[str, str]]: ...


class ResultNotificationGateway(Protocol):
    async def enviar_aviso_resultado(
        self,
        *,
        study_id: int,
        asunto: str,
        mensaje: str,
        destinatarios: list[dict[str, str]],
        idempotency_key: str | None = None,
    ) -> int: ...


class BioinformaticsStudyNotFoundError(LookupError):
    pass


class BioinformaticsResultNotAvailableError(LookupError):
    pass


class BioinformaticsStudyConflictError(RuntimeError):
    pass


class NotificationRecipientsUnavailableError(RuntimeError):
    pass


class ApigenResponseError(RuntimeError):
    pass


class ObtenerCatalogoPatologiasUseCase:
    def __init__(self, cdss_client: CDSSCatalogGateway):
        self._cdss = cdss_client

    async def execute(self) -> list[dict[str, str]]:
        return await self._cdss.obtener_patologias()


class ListarEstudiosBioinformaticaUseCase:
    def __init__(self, study_repository: StudyRepository):
        self._studies = study_repository

    def execute(self) -> list[dict[str, Any]]:
        return self._studies.list_bioinformatics_studies()


class ListarHistorialEstudiosUseCase:
    def __init__(self, study_repository: StudyRepository):
        self._studies = study_repository

    def execute(self, query: str = "") -> list[dict[str, Any]]:
        return self._studies.list_study_history(query)


class ObtenerResultadoEstudioUseCase:
    def __init__(self, study_repository: StudyRepository):
        self._studies = study_repository

    def execute(
        self, study_id: int, actor_id: int, actor_role: UserRole
    ) -> dict[str, Any]:
        study = self._studies.bioinformatics_study(study_id)
        if study is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if study["status"] != RESULT_AVAILABLE_STATUS:
            raise BioinformaticsResultNotAvailableError(
                "El resultado del estudio todavía no está disponible."
            )
        if (
            actor_role == UserRole.TREATING_PHYSICIAN
            and not self._studies.physician_owns_study(study_id, actor_id)
        ):
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if (
            actor_role == UserRole.BIOINFORMATICIAN
            and self._studies.analysis_owner(study_id) != actor_id
        ):
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if actor_role == UserRole.PATIENT:
            patient_id = self._studies.patient_id_for_user(actor_id)
            if patient_id is None or study["patient_id"] != patient_id:
                raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        return study


class ReenviarAvisoResultadoUseCase:
    def __init__(
        self,
        study_repository: StudyRepository,
        notification_service: ResultNotificationGateway,
    ):
        self._studies = study_repository
        self._notifications = notification_service

    async def execute(self, study_id: int) -> int:
        status = self._studies.status(study_id)
        if status is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if status != RESULT_AVAILABLE_STATUS:
            raise BioinformaticsStudyConflictError(
                "Solo se puede reenviar el aviso de un estudio con resultado disponible."
            )

        recipients = self._studies.notification_recipients(study_id)
        if len(recipients) < 2:
            raise NotificationRecipientsUnavailableError(
                "El estudio necesita un correo válido del paciente y del médico tratante."
            )

        return await self._notifications.enviar_aviso_resultado(
            study_id=study_id,
            asunto="Resultado de estudio disponible",
            mensaje=RESULT_NOTIFICATION_MESSAGE,
            destinatarios=recipients,
            idempotency_key=f"resultado-{study_id}-reenvio-{uuid4()}",
        )


class IniciarAnalisisEstudioUseCase:
    def __init__(self, study_repository: StudyRepository):
        self._studies = study_repository

    def execute(self, study_id: int, analyst_id: int) -> dict[str, Any]:
        current_status = self._studies.status(study_id)
        if current_status is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if current_status != StudyStatus.IN_BIOINFORMATICS:
            raise BioinformaticsStudyConflictError(
                f"El estudio no está disponible para iniciar (estado: {current_status})."
            )
        if not self._studies.start_analysis(study_id, analyst_id):
            raise BioinformaticsStudyConflictError(
                "Otro bioinformático inició el análisis o cambió el estado del estudio."
            )
        study = self._studies.bioinformatics_study(study_id)
        if study is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        return study


class BuscarVariantesApigenUseCase:
    def __init__(
        self,
        study_repository: StudyRepository,
        apigen_client: ApigenBioinformaticsGateway,
    ):
        self._studies = study_repository
        self._apigen = apigen_client

    async def execute(
        self,
        study_id: int,
        analyst_id: int,
        gen: str,
        hgvs_c: str | None = None,
        limit: int = 50,
        offset: int = 0,
        codigo_patologia: str | None = None,
    ) -> dict[str, Any]:
        current_status = self._studies.status(study_id)
        if current_status is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if (
            current_status != StudyStatus.UNDER_ANALYSIS
            or self._studies.analysis_owner(study_id) != analyst_id
        ):
            raise BioinformaticsStudyConflictError(
                "El estudio debe estar asignado a tu usuario para consultar variantes."
            )

        pathologies = self._studies.pathologies_for_study(study_id)
        if pathologies:
            if not codigo_patologia:
                raise ValueError("Seleccioná una patología para consultar sus genes.")
            pathology = next(
                (
                    item
                    for item in pathologies
                    if str(item.get("code", "")).casefold()
                    == codigo_patologia.strip().casefold()
                ),
                None,
            )
            if pathology is None:
                raise ValueError("La patología no forma parte de este estudio.")
            study_genes = self._studies.genes_for_pathology(study_id, codigo_patologia)
        else:
            study_genes = self._studies.genes_for_study(study_id)
        selected_gene = next(
            (symbol for symbol in study_genes if symbol.casefold() == gen.strip().casefold()),
            None,
        )
        if selected_gene is None:
            raise ValueError("El gen no forma parte de los genes solicitados para este estudio.")

        items, total = await self._apigen.buscar_variantes(
            gen=selected_gene, hgvs_c=hgvs_c, limit=limit, offset=offset
        )
        return {
            "items": items,
            "total": total,
            "limit": limit,
            "offset": offset,
        }


class FinalizarAnalisisBioinformaticoUseCase:
    def __init__(
        self,
        study_repository: StudyRepository,
        apigen_client: ApigenBioinformaticsGateway,
        notification_service: ResultNotificationGateway,
    ):
        self._studies = study_repository
        self._apigen = apigen_client
        self._notifications = notification_service

    async def execute(
        self,
        study_id: int,
        analyst_id: int,
        codigo_patologia: str,
        variantes: list[dict[str, Any]],
        observaciones: str | None = None,
        gen: str | None = None,
    ) -> dict[str, Any]:
        allowed_classifications = {
            "patogenica",
            "probablemente_patogenica",
            "benigna",
            "probablemente_benigna",
            "vus",
        }
        for variant in variantes:
            classification = str(variant.get("clasificacion", "")).casefold()
            if classification not in allowed_classifications:
                raise ValueError(
                    "Cada variante debe tener una clasificación genética válida."
                )
        requested_genes = {
            gene.casefold() for gene in self._studies.genes_for_study(study_id)
        }
        if requested_genes and any(
            str(variant.get("gen", "")).strip().casefold() not in requested_genes
            for variant in variantes
        ):
            raise ValueError(
                "Las variantes deben pertenecer a los genes solicitados para este estudio."
            )
        # La patología a evaluar tiene que ser una de las pedidas en la solicitud del estudio.
        requested_items = self._studies.pathologies_for_study(study_id)
        requested_pathologies = {
            str(item["code"]).strip().casefold() for item in requested_items
        }
        if requested_pathologies and codigo_patologia.strip().casefold() not in requested_pathologies:
            raise ValueError(
                "La patología elegida no está entre las patologías solicitadas para este estudio."
            )
        pathology_details = next(
            (
                item
                for item in requested_items
                if str(item.get("code", "")).casefold()
                == codigo_patologia.strip().casefold()
            ),
            None,
        )
        allowed_genes = (
            self._studies.genes_for_pathology(study_id, codigo_patologia)
            if requested_items
            else self._studies.genes_for_study(study_id)
        )
        if pathology_details is not None and pathology_details.get("genes") is not None and any(
            str(variant.get("gen", "")).strip().casefold()
            not in {gene.casefold() for gene in allowed_genes}
            for variant in variantes
        ):
            raise ValueError(
                "Las variantes deben pertenecer a los genes solicitados para esta patología."
            )
        selected_gene = None
        if gen is not None:
            selected_gene = next(
                (gene for gene in allowed_genes if gene.casefold() == gen.strip().casefold()),
                None,
            )
            if selected_gene is None:
                raise ValueError("El gen no pertenece a los genes solicitados para esta patología.")
            if any(
                str(variant.get("gen", "")).strip().casefold() != selected_gene.casefold()
                for variant in variantes
            ):
                raise ValueError("Guardá únicamente variantes del gen que estás analizando.")
        study_details = self._studies.bioinformatics_study(study_id)
        include_secondary_findings = bool(
            study_details and study_details.get("include_secondary_findings")
        )
        normalized_observations = observaciones.strip() if observaciones else None
        if normalized_observations and not include_secondary_findings:
            raise ValueError(
                "Las observaciones solo se pueden registrar si se solicitaron hallazgos secundarios."
            )
        if normalized_observations == "":
            normalized_observations = None
        current_status = self._studies.status(study_id)
        if current_status is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if current_status == RESULT_AVAILABLE_STATUS:
            if self._studies.analysis_owner(study_id) != analyst_id:
                raise BioinformaticsStudyConflictError(
                    "El resultado ya fue publicado o pertenece a otro bioinformático."
                )
            study = self._studies.bioinformatics_study(study_id)
            if study is None:
                raise BioinformaticsStudyNotFoundError("El estudio no existe.")
            await self._notify_result(study_id)
            return study
        if current_status not in BIOINFORMATICS_STATUSES:
            raise BioinformaticsStudyConflictError(
                f"El estudio no se puede finalizar desde el estado {current_status}."
            )

        pathology_progress: dict[str, Any] = {}
        final_observations = normalized_observations
        variants_to_finalize = variantes
        if selected_gene is not None:
            if any(
                str(item.get("codigo_patologia", "")).strip().casefold()
                == codigo_patologia.strip().casefold()
                for item in (study_details or {}).get("results") or []
            ):
                raise ValueError("Esta patología ya tiene un resultado completo.")
            progress_by_pathology = (study_details or {}).get("analysis_progress") or {}
            existing_progress = progress_by_pathology.get(
                codigo_patologia.strip().casefold(), {}
            )
            pathology_progress = (
                dict(existing_progress) if isinstance(existing_progress, dict) else {}
            )
            completed_genes = list(pathology_progress.get("genes_completed") or [])
            next_gene = next(
                (
                    gene
                    for gene in allowed_genes
                    if not any(item.casefold() == gene.casefold() for item in completed_genes)
                ),
                None,
            )
            if next_gene is None:
                raise ValueError("Todos los genes de esta patología ya fueron guardados.")
            if selected_gene.casefold() != next_gene.casefold():
                raise ValueError(
                    f"Analizá primero el gen {next_gene} para esta patología."
                )
            variants_by_gene = pathology_progress.get("variants_by_gene")
            variants_by_gene = (
                dict(variants_by_gene) if isinstance(variants_by_gene, dict) else {}
            )
            final_observations = (
                normalized_observations or pathology_progress.get("observaciones")
            )
            variants_to_finalize = [
                variant
                for gene_variants in variants_by_gene.values()
                for variant in gene_variants
            ] + variantes
            completed_genes.append(selected_gene)
            if len(completed_genes) < len(allowed_genes):
                if current_status == StudyStatus.IN_BIOINFORMATICS:
                    if not self._studies.start_analysis(study_id, analyst_id):
                        raise BioinformaticsStudyConflictError(
                            "Otro bioinformático tomó el estudio o su estado cambió."
                        )
                elif not self._studies.claim_unassigned_analysis(study_id, analyst_id):
                    assigned_analyst = self._studies.analysis_owner(study_id)
                    if assigned_analyst != analyst_id:
                        raise BioinformaticsStudyConflictError(
                            "El estudio está asignado a otro bioinformático."
                        )
                saved = self._studies.save_pathology_gene_progress(
                    study_id=study_id,
                    analyst_id=analyst_id,
                    codigo_patologia=codigo_patologia,
                    gen=selected_gene,
                    variantes_detectadas=variantes,
                    observaciones=normalized_observations,
                )
                if not saved:
                    raise BioinformaticsStudyConflictError(
                        "No se pudo guardar el gen porque cambió la asignación del estudio."
                    )
                study = self._studies.bioinformatics_study(study_id)
                if study is None:
                    raise BioinformaticsStudyNotFoundError("El estudio no existe.")
                return study

        variants_hgvs = [_variant_hgvs(variant) for variant in variants_to_finalize]
        if current_status == StudyStatus.IN_BIOINFORMATICS:
            if not self._studies.start_analysis(study_id, analyst_id):
                raise BioinformaticsStudyConflictError(
                    "Otro bioinformático tomó el estudio o su estado cambió."
                )
        elif not self._studies.claim_unassigned_analysis(study_id, analyst_id):
            assigned_analyst = self._studies.analysis_owner(study_id)
            if assigned_analyst != analyst_id:
                raise BioinformaticsStudyConflictError(
                    "El estudio está asignado a otro bioinformático."
                )

        diagnosis = await self._apigen.resultado_diagnostico(
            codigo_patologia, variants_hgvs
        )
        if not isinstance(diagnosis, str) or diagnosis not in {
            "positivo",
            "portador",
            "negativo",
        }:
            raise ApigenResponseError(
                "Apigen devolvió un resultado diagnóstico no reconocido."
            )
        findings = (
            await self._apigen.hallazgos_secundarios(variants_hgvs, [codigo_patologia])
            if include_secondary_findings
            else []
        )
        if not isinstance(findings, list):
            raise ApigenResponseError(
                "Apigen devolvió una lista de hallazgos secundarios inválida."
            )

        has_pathogenic_variant = any(
            variant["clasificacion"].casefold() == "patogenica"
            for variant in variants_to_finalize
        )
        if diagnosis == "positivo" and not has_pathogenic_variant:
            diagnosis = "negativo"

        reassessment_date = None
        if diagnosis != "positivo" and any(
            variant["clasificacion"].casefold()
            in {"probablemente_patogenica", "vus"}
            for variant in variants_to_finalize
        ):
            reassessment_date = date.today() + timedelta(days=365)

        # Un resultado por patología pedida: el estudio recién se completa cuando están todas.
        if requested_items:
            current = self._studies.bioinformatics_study(study_id) or {}
            completed = {
                str(item.get("codigo_patologia", "")).strip().casefold()
                for item in current.get("results") or []
            } | {codigo_patologia.strip().casefold()}
            complete = requested_pathologies <= completed
            saved = self._studies.save_pathology_result(
                study_id=study_id,
                analyst_id=analyst_id,
                variantes_detectadas=variants_to_finalize,
                resultado_diagnostico=diagnosis,
                hallazgos_secundarios=findings,
                fecha_reevaluacion=reassessment_date,
                codigo_patologia=codigo_patologia,
                complete=complete,
                observaciones=final_observations,
            )
        else:
            complete = True
            saved = self._studies.save_bioinformatics_result(
                study_id=study_id,
                analyst_id=analyst_id,
                variantes_detectadas=variants_to_finalize,
                resultado_diagnostico=diagnosis,
                hallazgos_secundarios=findings,
                fecha_reevaluacion=reassessment_date,
                codigo_patologia=codigo_patologia,
                observaciones=final_observations,
            )
        if not saved:
            raise BioinformaticsStudyConflictError(
                "No se pudo guardar el resultado porque cambió la asignación del estudio."
            )
        study = self._studies.bioinformatics_study(study_id)
        if study is None:
            raise BioinformaticsStudyNotFoundError("El estudio no existe.")
        if complete:
            await self._notify_result(study_id)
        return study

    async def _notify_result(self, study_id: int) -> None:
        recipients = self._studies.notification_recipients(study_id)
        if len(recipients) < 2:
            raise NotificationRecipientsUnavailableError(
                "El estudio necesita un correo válido del paciente y del médico tratante."
            )
        await self._notifications.enviar_aviso_resultado(
            study_id=study_id,
            asunto="Resultado de estudio disponible",
            mensaje=RESULT_NOTIFICATION_MESSAGE,
            destinatarios=recipients,
        )


def _variant_hgvs(variant: dict[str, Any]) -> str:
    gene = str(variant["gen"]).strip()
    hgvs_c = str(variant["hgvs_c"]).strip()
    if not gene or not hgvs_c.startswith("c."):
        raise ValueError("Cada variante debe incluir gen y HGVS en formato c.")
    return f"{gene}:{hgvs_c}"
