"""handover HTTP 契約輔助；正式 DB 路由另由 API host 子施工卡接入。"""
from . import domain


def error_code(exc: Exception) -> str:
    mapping = {
        domain.HandoverSameUser: "HANDOVER_SAME_USER",
        domain.HandoverNotRecipient: "HANDOVER_NOT_RECIPIENT",
        domain.HandoverDiscrepancyUnresolved: "HANDOVER_DISCREPANCY_UNRESOLVED",
        domain.HandoverAlreadyFinal: "HANDOVER_ALREADY_FINAL",
        domain.AggregateVersionConflict: "AGGREGATE_VERSION_CONFLICT",
        domain.HumanConfirmationRequired: "HUMAN_CONFIRMATION_REQUIRED",
        domain.InvalidTransition: "INVALID_TRANSITION",
        domain.ValidationError: "VALIDATION_FAILED",
    }
    return next((code for kind, code in mapping.items() if isinstance(exc, kind)), "HANDOVER_OPERATION_FAILED")
