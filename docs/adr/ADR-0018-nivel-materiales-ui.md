# ADR-0018 · Iluminación de niveles, materiales e interfaz

Decisión de la fase 34.

LevelFeature(lit=True) delega el pipeline, los grupos de enlace y la extracción
de iluminación a InstancedMeshFeature sin grupos ECS. Se le pueden entregar
lights y shadow. set_camera admite eye, set_pbr recibe PbrParams y
set_environment instala el entorno. El layout del nivel especifica escala
unitaria en ambos pases. La ruta difusa de los diagnósticos conserva los 80
bytes por dibujo. No se cambió el arte ni el modelo de luz del Valle.

El recorte conservador de la caja de cada submalla es predeterminado. Solo
afecta al color. draw_geometry mantiene todos los emisores para el mapa de
sombra. Las capturas aisladas históricas del juego desactivan el recorte para
comparar las mismas llamadas. La partida interactiva lo activa.

Una imagen publicada corresponde a una identidad de TextureAsset. Publicar
una imagen distinta requiere un objeto nuevo. Se conserva la independencia
del color y los parámetros PBR de cada slot. release retira un índice lógico
sin desplazar a otros. No se compara por bytes ni se analizan imágenes en el
frame.

Ui mantiene campos de edición separados de la descripción inmutable del
widget. GLFW registra por orden los puntos de código y las teclas de edición
en un búfer acotado con doble almacenamiento. Ui.update consume el estado de
entrada y el de un Gamepad ya actualizado. El foco y el cursor se consultan
sin mutarlos directamente. La revisión del árbol invalida el único lote de
vértices reutilizable por overlay.
