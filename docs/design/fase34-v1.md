# Fase 34 · Render, materiales e interacción

## Diseño previo

- LevelFeature recibirá iluminación de escena opcional con el mismo generador
  WGSL, recursos y extracción de InstancedMeshFeature. Las mallas de nivel
  conservan coordenadas mundiales, escala unitaria, UV y slots por rango.
  Se mantiene la ruta económica existente para diagnósticos sin iluminación
  avanzada, con sus 80 bytes de uniforme. No duplicar PBR, IBL ni cascadas.
- AABB por submalla, calculada una vez. Probar los seis planos homogéneos
  de WebGPU al cambiar la cámara. El recorte de la vista se aplica al color,
  sin quitar del mapa de sombras un emisor fuera de la cámara. Conservar la
  opción de emitir todos los rangos en los bancos históricos.
- MaterialTable reutilizará capas por identidad de imagen publicada. Contar
  referencias, separar en recarga, cancelar escrituras antiguas al soltar la
  última referencia, reutilizar huecos y mantener válida la tabla tras crecer.
- Ui ya compila perezosamente. Verificar linealidad, retirar trabajo repetido
  de la ruta de dibujo y medir antes de considerar el empaquetado en C.
  Añadir foco visible, avance y retroceso por teclado y cruceta, activación y
  edición Unicode por caracteres GLFW con cursor, borrado y límite.

## Salida falsable

Una escena real muestra respuesta a PBR, IBL y sombras, sin reducir el
nivel a media escala. Un rango fuera de frustum deja de emitir draw de color
y puede seguir proyectando sombra. Ocho slots con el mismo asset ocupan una
capa y pagan una carga. Probar separación, reencuentro y recarga con subidas
pendientes. Mostrar coste y conteo de compilaciones con 200 y 1.000 widgets.
Probar foco, campos editables, desactivados, repetición y mando simulado.
Revisión adversarial y CI con hardware antes de publicar.
