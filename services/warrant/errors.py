class WarrantError(Exception):
    """Error de dominio."""


class AuthError(WarrantError):
    """Token ausente, inválido o sin el alcance necesario."""


class AttenuationError(AuthError):
    """Se intentó delegar más autoridad de la que se tiene."""


class NotFound(WarrantError):
    """No existe, o no pertenece a quien pregunta (no se distingue a propósito)."""


class BudgetExceeded(WarrantError):
    """El caso superó su presupuesto de invocaciones o de costo."""


class CaseRevoked(WarrantError):
    """Un operador revocó el caso: no se hace nada más."""


class Conflict(WarrantError):
    """El estado del caso no admite la operación."""


class TransientError(WarrantError):
    """La herramienta falló sin llegar a producir efectos: se puede reintentar."""


class UnknownOutcome(WarrantError):
    """La petición pudo ejecutarse y no hubo respuesta: nunca se reintenta a ciegas."""
