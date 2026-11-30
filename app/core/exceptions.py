"""Errores de negocio que se traducen a respuestas HTTP."""


class DomainError(Exception):
    """Base para errores controlados de la aplicación."""

    status_code = 400
    detail = "Error de negocio"

    def __init__(self, detail: str | None = None):
        super().__init__(detail or self.detail)
        self.detail = detail or self.detail


class InvalidObjectIdError(DomainError):
    status_code = 400
    detail = "ID no válido"


class NoChangesError(DomainError):
    status_code = 400
    detail = "No se enviaron campos para actualizar"


class InvalidUnitError(DomainError):
    status_code = 422
    detail = "Unidad de medida no válida"


class IncompatibleUnitError(DomainError):
    status_code = 422
    detail = "No se pueden convertir unidades de distinta naturaleza"


class NotFoundError(DomainError):
    status_code = 404
    detail = "Recurso no encontrado"


class IngredientInactiveError(DomainError):
    status_code = 409
    detail = "El ingrediente está inactivo"


class RecipeInactiveError(DomainError):
    status_code = 409
    detail = "La receta está inactiva"


class InsufficientStockError(DomainError):
    status_code = 409
    detail = "Stock insuficiente"


class InvalidMovementError(DomainError):
    status_code = 422
    detail = "Movimiento de inventario no válido"


class InvalidPurchaseError(DomainError):
    status_code = 422
    detail = "Compra no válida"


class InvalidRecipeError(DomainError):
    status_code = 422
    detail = "Receta no válida"


class SupplierInactiveError(DomainError):
    status_code = 409
    detail = "El proveedor está inactivo"


class InvalidBatchError(DomainError):
    status_code = 422
    detail = "Lote no válido"


class UserAlreadyExistsError(DomainError):
    status_code = 409
    detail = "El usuario o email ya existe"


class InvalidCredentialsError(DomainError):
    status_code = 401
    detail = "Usuario o contraseña incorrectos"


class UnauthorizedError(DomainError):
    status_code = 401
    detail = "Se requiere un token válido"


class ForbiddenError(DomainError):
    status_code = 403
    detail = "No tienes permisos para esta acción"


class InvalidDateRangeError(DomainError):
    status_code = 422
    detail = "Rango de fechas no válido"
