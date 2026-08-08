"""Dibujo de la interfaz (L3) — la mitad visible del subsistema 3.

Vive en un módulo aparte de `widgets` **a propósito**: el hit-test es CPU pura y
tiene que poder probarse sin adaptador gráfico, y el criterio C3 mide sus 200
interacciones sin abrir una ventana. Si el import de `engine.ui` arrastrase la
RHI, ese criterio se convertiría en un test de hardware que el CI por defecto
se salta.

El dibujo se apoya en el overlay de texto de la Fase 9: paneles y etiquetas.
No hay un segundo camino de rasterización de interfaz, y no debe haberlo.
"""

from engine.ui.widgets import Ui


def dibujar(ui: Ui, overlay, *, margen: float = 6.0) -> int:
    """Pinta los widgets sobre un `TextOverlayFeature`. Devuelve cuántos.

    Los dibuja **en orden de z creciente**, así que el que gana el hit-test es
    el último en pintarse y por tanto el que se ve encima. Que las dos
    ordenaciones sean la misma no es casualidad: si divergieran, el usuario
    haría clic en lo que ve y contestaría otro.
    """
    orden = sorted(range(len(ui.widgets)), key=lambda i: (ui.widgets[i].z, i))
    for i in orden:
        w = ui.widgets[i]
        if not w.activo:
            continue
        overlay.panel_rect(w.x, w.y, w.ancho, w.alto)
        if w.etiqueta:
            overlay.label(w.x + margen, w.y + w.alto - margen, w.etiqueta)
    return len(orden)


__all__ = ["dibujar"]
