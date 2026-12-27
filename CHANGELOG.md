# Changelog

Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/).
Versionado: [SemVer](https://semver.org/lang/es/).

## [No publicado] — 0.1.0.dev0

**Este paquete no se ha publicado en ningún índice.** El nombre de distribución
es `arcomotor-engine`. `motor` en PyPI pertenece a otro proyecto.

### Mejorado

- [Física 3D](docs/fase37b-informe.md). La extensión opcional agrupa todos los subpasos y reduce el p99 a 0,653 ms en la figura de referencia. Recompilar con `python -m scripts.build_native` para activar la mejora.

### Añadido

- [Subsistemas de propósito general](docs/fase37-informe.md). El motor incorpora NavMesh con A*, dinámica de cuerpos rígidos 3D, streaming Ogg Vorbis y Opus, catálogos i18n y módulos Lua y WebAssembly.

- [Repetición de partidas del Valle](docs/fase36-informe.md). ReplayTape conserva las órdenes de juego y permite verificar la simulación sin ventana. La prueba física del PC guarda y vuelve a ejecutar la sesión manual.

- [Distribución, escenas, red y editor](docs/fase35-informe.md). El paquete arcomotor-engine incorpora lectura progresiva de zonas, transporte autenticado opcional y editor de niveles con grafo de acciones.

- [Iluminación de niveles, materiales e interfaz](docs/fase34-informe.md). Los niveles pueden compartir PBR, IBL y cascadas con las instancias. El motor descarta rangos fuera de cámara, comparte texturas y permite editar campos y navegar por teclado y mando.

- [PNG nativo y colisión por instancias](docs/fase33-informe.md). El desfiltrado PNG opcional en C libera el GIL. DynamicWorld comparte la consulta entre instancias de una rejilla y permite hornear transformaciones afines.

- [El Valle sobre Engine](docs/fase32-informe.md). El Valle del Arco comparte el reloj, la presentación y la escala interna del motor. La cadencia separa CPU activa y espera de envío.

- [Simulación fija en el núcleo](docs/fase31-informe.md) mediante el
  parámetro opcional `game_clock` de `Engine`. Los sistemas de presentación
  reciben el peso de interpolación. El motor informa de los pasos
  confirmados y descartados por iteración. La [sonda](docs/fase31-pc.md)
  compara visualmente ambas cadencias.

- [Ciclo de aplicación del motor](docs/fase30-informe.md) con actualización,
  observación posterior, intervalo de simulación opcional y diagnóstico
  de cada paso. `RenderSurface` administra los destinos y la resolución
  de escena. La [sonda de diagnóstico](docs/fase30-pc.md) funciona sin
  juego, con ventana o sin ella.

- [Resolución interna del valle](docs/fase29-informe.md) elegible con
  `--escala-render` en partida manual y recorrido con ventana. La cadencia
  distingue las dimensiones de escena y de presentación. El nuevo banco
  mide ambas variantes sobre la misma postura.

- [Ventana adaptable del valle](docs/fase28-informe.md). La opción
  `--resolucion ANCHOxALTO` elige el tamaño inicial. La vista se amplía
  en el eje disponible al cambiar de formato. La cadencia registra los
  tamaños inicial y final y el número de cambios entre imágenes.

- [Interpolación del valle](docs/fase27-informe.md) con `--interpolar` en
  la partida manual y el recorrido con ventana. El reloj expone la fracción
  de paso para el dibujo y la simulación sigue avanzando a 60 Hz.

- [Valle del Arco](docs/fase26-informe.md) con simulación a paso fijo,
  controles de teclado y mando, pausa de seguridad, cámara lenta, avance
  paso a paso y marca de práctica. Incluye informes de cadencia y foco
  y un [verificador local para PC](docs/fase26-bloque105-pc.md).

- **Motor** (`engine`): RHI sobre wgpu (L0), núcleo y reloj (L1), ECS con
  columnas de numpy y arquetipos, sistema de trabajos y assets con recarga en
  caliente (L2), renderer instanciado, tabla de materiales con arrays de textura
  por clase de tamaño, y utility AI vectorizada con troceado temporal y consulta
  espacial (L3).
- **Vertical slice** (`games.colonia`): colonia con agentes que deciden, eligen
  montón, caminan, recolectan y depositan. Va **dentro del wheel**.
- `LICENSE` (MIT) y `py.typed` (PEP 561).

### Corregido

- El planificador conserva las barreras de cada fase y aísla los sistemas
  de hilo principal. El guardado integrado conserva el índice de simulación
  y rechaza índices negativos antes de instalar las tablas. La recuperación
  de una recarga fallida restaura los símbolos de módulo anteriores.

- El límite de `Engine.run` se cuenta desde cada arranque del bucle,
  incluso tras restaurar el reloj. Se evita el tick adicional de salida,
  se libera la profundidad sustituida y se preserva el estado previo
  del GC. Una captura fallida o suspendida deja de aparecer en pasos
  posteriores. La RHI incorpora `Frame.abort()` para cancelar la grabación.

- Un fallo al enlazar una nueva textura conserva el origen que realmente
  dibuja `Upscale`. La RHI libera la textura si falla su primera vista y
  reutiliza la vista completa al dibujar en una textura 2D de un solo
  nivel y una sola capa.

- La RHI lee el rectángulo exacto incluso en el borde derecho de
  texturas y superficies de ancho impar. Valida la región, evita
  reconfigurar la superficie durante un dibujo y cuenta los bytes
  devueltos por las capturas.

- El [encuadre del valle](docs/fase27-pc.md) anticipa las paredes y
  protege la silueta de la cabeza en giros y saltos. Las marcas conservan
  la inclinación y el giro visual. Reanudar el reloj sin un dibujo
  intermedio también descarta la pareja anterior.
- La consulta precisa de cámara conserva las caras situadas en el límite
  de una celda al cambiar el alcance del rayo. `FollowCamera` permite
  detectar obstáculos más allá del brazo con `probe_margin`.
- La [cámara del valle](docs/fase27-bloque108-pc.md) puede acercarse a menos
  de 0,8 m del foco para evitar paredes. El dibujo se inclina al acortarse
  el brazo. El mínimo rígido se conserva por defecto en `FollowCamera`.
- La [interpolación del valle](docs/fase27-bloque107-pc.md) comprueba el
  recorrido de la línea de visión y descarta la mezcla cuando podría
  atravesar una cara de la malla estática.

- La [cámara de seguimiento](docs/camara-precision-informe.md) conserva el
  encuadre y la profundidad de los objetos móviles lejos del origen. La
  extensión nativa y la ruta Python calculan las posiciones relativas en
  doble precisión antes de escribir las matrices float32.
- La caché de alturas conserva la precisión de la interpolación directa
  y evita recargas repetidas de celdas en los bordes.
- La carga de recursos aísla las escrituras de diagnóstico, responde a
  las solicitudes canceladas al cerrar y reintenta las recargas vigiladas
  al reiniciar.

### Deuda declarada

Se dice aquí porque un release que la esconde miente:

- **El número de agentes sostenible no está resuelto.** El barrido de la Fase 6b
  (`benchmarks/s13_cierre.py`, 3 rondas round-robin con enfriado) sale **no
  monótono** —5.000 agentes midieron menos que 4.000— y los tres saltos entre
  escalas caen por debajo del ruido del control nulo. **RETRACTADO**: el
  umbral de 1,39 ms no es estable —dos puntos de carga idéntica midieron 0,0950
  y 0,2790 ms— y la regla que lo usa pierde potencia al añadir rondas. Lo
  publicable **no era un rango medido** sino los extremos del barrido,
  `min(ESCALAS)`–`max(ESCALAS)`. La escala declarada del motor es la de la
  Fase 7: **1.000 agentes en un mundo de 220×220**. Lo que decía este párrafo
  era «2.000 a 5.000 agentes» en la máquina de
  referencia, no un número. El «~4.000» del informe de Fase 6 **no se reproduce**.
- **Los presupuestos absolutos no son normativos**: portátil de refrigeración
  pasiva sin control térmico. Lo que viaja son los cocientes pareados.
- **El criterio 5 de la Fase 6 (coste de la IA) sigue sin resolverse**: 1,175 con
  control nulo 1,147.
- Los cocientes del kernel de IA (1,50–2,26× del layout, 0,93× de las curvas)
  **siguen sin verificación independiente**.
- Spawn/despawn de recursos en caliente con objetivos apuntando a índices
  reindexados: sin cubrir, declarado como el escenario más probable de
  corrupción restante.
- Solo Windows 10 + CPython 3.14.6. El wheel es `py3-none-any`, pero `wgpu` y
  `glfw` traen binarios por plataforma: **ninguna otra se ha probado**.
