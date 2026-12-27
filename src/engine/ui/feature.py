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


def draw(ui: Ui, overlay, *, margen: float = 6.0, margin: float | None = None) -> int:
    """Pinta los widgets sobre un `TextOverlayFeature`. Devuelve cuántos.

    Los dibuja **en orden de z creciente**, así que el que gana el hit-test es
    el último en pintarse y por tanto el que se ve encima. Que las dos
    ordenaciones sean la misma no es casualidad: si divergieran, el usuario
    haría clic en lo que ve y contestaría otro.
    """
    if margin is not None:
        margen = margin
    batch = getattr(type(overlay), "enqueue_widgets", None)
    if batch is not None:
        return batch(overlay, ui, margen, _paint)
    return _paint(ui, overlay, margen)


def _paint(ui, overlay, margen):
    orden = ui.draw_order
    for i in orden:
        w = ui.widgets[i]
        if not w.activo:
            continue
        overlay.panel_rect(w.x, w.y, w.ancho, w.alto)
        label = ui.text(i) if w.editable else w.etiqueta
        if i == ui.focus:
            label = label[: ui.cursor] + "|" + label[ui.cursor :] if w.editable else "| " + label
        width = getattr(overlay, "glyph_width", None)
        if isinstance(width, (float, int)) and width > 0:
            capacity = max(0, int((w.ancho - 2 * margen) // width))
            start = max(0, ui.cursor + 1 - capacity) if w.editable and i == ui.focus else 0
            label = label[start : start + capacity]
        if label:
            overlay.label(w.x + margen, w.y + w.alto - margen, label)
    return len(orden)


__all__ = ["draw"]
