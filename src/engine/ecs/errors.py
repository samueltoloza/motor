"""Errores del ECS (L2)."""


class EcsValidationError(ValueError):
    """Schema, tipos o uso inválido, detectado antes de tocar el almacenamiento."""


class EcsStructuralError(RuntimeError):
    """Cambio estructural directo durante una iteración: usa ``world.commands()``."""


class EntityNotAlive(RuntimeError):
    """Operación sobre una entidad muerta o aún no materializada por ``apply()``."""
