"""Errores del paquete de geometría sólida y auditoría (L2)."""


class GeometryError(ValueError):
    """Error de entrada, topología o sintaxis en `engine.geometry`.

    Hereda de `ValueError` para que los llamantes que ya esperan validación de
    datos estándar no necesiten conocer un tipo extra, pero permite distinguir
    errores del dominio geométrico cuando sí importa.
    """
