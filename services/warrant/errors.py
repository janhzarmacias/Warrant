class WarrantError(Exception):
    """Error de dominio."""


class AuthError(WarrantError):
    """Token ausente, inválido o sin el alcance necesario."""


class AttenuationError(AuthError):
    """Se intentó delegar más autoridad de la que se tiene."""


class NotFound(WarrantError):
    """No existe, o no pertenece a quien pregunta (no se distingue a propósito)."""


class TransientError(WarrantError):
    """La herramienta falló sin llegar a producir efectos: se puede reintentar."""


class UnknownOutcome(WarrantError):
    """La petición pudo ejecutarse y no hubo respuesta: nunca se reintenta a ciegas."""
