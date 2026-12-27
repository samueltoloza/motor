# Fase 31 · Simulación a paso fijo y presentación independiente en Engine

Base local `842775a`. El ciclo de la fase 30 ejecuta una simulación por
iteración, incluso al proporcionar un intervalo constante. El reloj
`GameClock` y la partición `SystemPhase` ya existen, pero las aplicaciones
tienen que coordinarlos por su cuenta. El guardado de Engine solo conoce
el índice de aplicación. El filtrado de etapas construye listas en cada
pasada. La hoja de ruta no asigna otro alcance a esta fase.

## Propuesta al panel previo

Incorporar a `Engine` un reloj de simulación opcional, también accesible
desde su contexto. Mantener el contrato actual al omitirlo. En este modo,
el intervalo de la iteración alimenta el acumulador existente. El parámetro
`fixed_dt` de `run` permite inyectar esa cadencia de entrada de forma
reproducible. El reloj de aplicación sigue midiendo tiempo real.

Procesar eventos, entrada y recursos una vez. Permitir una función de
control antes de planificar. Ejecutar de cero a ocho pasos fijos con
`update` y sistemas SIMULATION, cada uno con su índice consecutivo.
Ejecutar PRESENTATION una vez, incluso en pausa, con acceso al peso de
interpolación y a ambos índices. Extraer y dibujar a lo sumo una vez.
Permitir pausa, reanudación, escala y avance explícito de un paso en
pausa. Publicar pasos ejecutados, descartados e interpolación. No
acreditar pasos futuros cuando se produzca un error. Conservar las
barreras de comandos y la protección de la recarga en caliente.

Guardar y restaurar el índice de simulación. Al cargar, invalidar el
resto temporal de la sesión anterior y cualquier avance pendiente.
Conservar el formato de partida. Preparar las selecciones de sistemas
una vez por construcción del plan. Proporcionar una sonda pública y
reproducible del núcleo con y sin ventana. La integración se prueba
con sistemas ECS, estado real, serialización y RHI. No se toca contenido
de juego.

## Criterios de salida

- T1. Con cadencias de 30, 60, 120 y 144 Hz, un segundo simulado a 60 Hz
  da 60 índices consecutivos, mismo estado y mismo checksum. Comparar
  DEV y PERF, ejecución manual y automática. Verificar el camino histórico.
- T2. Sesenta iteraciones en pausa conservan el mundo si presentación
  solo lee. Paso suelto, escala cero, media y doble, reanudación sin
  deuda, fracciones y parón de un segundo con la cota de ocho pasos.
- T3. Orden por ejecución, entrada una vez, barreras y selección por fase
  con ejecutores secuencial y de hilos. Presentación independiente del
  número de pasos, incluso sin superficie. Comprobar píxeles en ventana.
- T4. Restaurar el siguiente índice correcto sin cambiar el reloj de pared.
  Forzar fallos, parada y recarga durante una ráfaga de pasos. Verificar
  contadores, limpieza y ausencia de simulaciones ficticias.
- T5. Medir CPU sin ventana en cinco rondas pareadas AB/BA en el mismo
  proceso, con calentamiento, p50 y p99, incrementos y razones por par,
  dispersión, estado térmico y perfil aparte. Comparar trabajo equivalente
  y comprobar reutilización de etapas. Investigar si la integración
  añade más de 0,02 ms medianos por iteración frente al control equivalente.
  Separar las observaciones de ventana de las medidas de CPU.

Una sola fase y un solo commit local. Proceso de diseño, panel previo,
implementación, revisión adversarial con refutación, ADR, informe, CI
completo y verificación del ZIP. Identificadores nuevos en inglés.
Sin publicación.
