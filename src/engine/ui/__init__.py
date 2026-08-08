"""engine.ui — L3: interfaz interactiva.

La resolución de widgets es **CPU pura y sin GPU**: `engine.ui.widgets` no
importa la RHI. El dibujo lo hace `engine.ui.feature`, que sí es render y vive
aparte precisamente para que el hit-test se pueda probar sin adaptador.
"""

from engine.ui.feature import dibujar
from engine.ui.widgets import NADA, Ui, Widget

__all__ = ["NADA", "Ui", "Widget", "dibujar"]
