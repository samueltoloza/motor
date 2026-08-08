"""engine.picking — L3: selección por identificador.

Dos piezas, como pidió el panel (enmienda E4): la de L0 —lectura por región y
`read_buffer`— vive en `engine.rhi`, y esta de L3 es la que dibuja los
identificadores y responde «qué entidad hay bajo el cursor».
"""

from engine.picking.feature import VACIO, PickingFeature

__all__ = ["VACIO", "PickingFeature"]
