"""Errores del sistema de assets (L2)."""


class AssetError(RuntimeError):
    """Fallo genérico del sistema de assets."""


class AssetNotFound(AssetError):
    """La ruta o el UUID pedidos no están en la base de datos."""


class ImportError_(AssetError):
    """El importador no pudo procesar el fichero fuente."""


class DependencyCycle(AssetError):
    """El grafo de dependencias tiene un ciclo: nunca se tolera en silencio."""
