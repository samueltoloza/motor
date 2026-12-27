# Fase 36 · Repetición de la simulación del Valle

## Necesidad

El Valle permite marcar una postura, volver a ella, avanzar en pausa, perder
foco y reanudar con mando. InformeManual conserva contadores agregados.
Dos partidas con los mismos contadores pueden tener estados físicos distintos.
Si el PC detecta una divergencia, el servidor no puede repetir la secuencia
con esos contadores. Se necesita reproducir el caso sin teclado, GPU ni mando.

Colonia opera sobre objetivos libres en un terreno sin barreras de navegación.
Gargantua ya resuelve la acumulación temporal a cámara fija en su pase de
cine. Plantilla demuestra el ciclo del motor. El Valle emplea cápsula contra
malla y balsa cinemática. No se ha identificado una mecánica o requisito de
esos juegos que necesite ampliar la física, navegación, mezcla, postproceso,
idiomas, accesibilidad, analítica remota o scripting externo. Se abrirá
únicamente la repetición de partidas.

## Diseño previo

- API pública en engine.runtime. Cinta binaria versionada y acotada,
  identidad de juego, versión de reglas y nivel, tamaño fijo de orden, tiempo
  de pared de doble precisión y testigo de estado por ciclo. Rechazar
  truncados, alteraciones, formatos incompatibles e intervalos inválidos.
  Sin deserializar objetos ejecutables. Detección de errores accidentales.
- Captura optativa local de las órdenes efectivas después de combinar mando y
  teclado. Diferenciar pausa de seguridad, espera y reanudación. Conservar
  ciclos sin paso, flancos, marca, retorno, reinicio, cambios de escala y
  descarte de pasos. Sin eventos de texto, identificadores ni envíos.
- Reproducir por Engine con GameClock y la simulación original en modo sin
  ventana. Comparar en cada ciclo el reloj, pasos, pose, cámara, soporte,
  salud y progreso con una tolerancia declarada para flotantes. Informar
  el primer ciclo divergente y rechazar una reproducción parcial.
- CLI --grabar ARCHIVO en ruta automática y manual y --reproducir ARCHIVO
  sin dispositivos. Evitar sobrescribir una grabación existente.

## Criterios de salida

Repetir la ruta automática con 7/7 hitos y la misma pose final, además de
una sesión manual con entrada analógica y discontinuidades. Reproducir
una divergencia intencionada y contrastar los informes agregados originales.
Verificar las rutas de error y el wheel. Cinco rondas pareadas, control
nulo y perfil de CPU comparando la misma simulación con y sin grabación.
ADR propio. Revisión adversarial y CI completo antes de publicar.
