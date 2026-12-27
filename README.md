# Motor

Motor de videojuegos profesional en Python 3.14. Arquitectura modular conceptualmente comparable a Unreal Engine; nicho competitivo: **el motor de iteración más rápida del mundo** para juegos de sistemas y simulación en PC.

**Fase 37 · Subsistemas de propósito general.** El motor incorpora NavMesh con A*, dinámica de cuerpos rígidos 3D, streaming Ogg Vorbis y Opus, catálogos i18n y módulos Lua y WebAssembly. [Guía y resultados](docs/fase37-informe.md) · [Estado del motor](docs/03-ESTADO-DEL-MOTOR.md) · [Pruebas en PC](docs/fase32-pc.md).

### Instalar el paquete y abrir el editor

Con Python 3.14.5 o posterior de la serie 3.14, desde la raíz del código fuente y en un entorno virtual limpio, ejecuta lo siguiente.

```powershell
python -m pip wheel --no-deps --wheel-dir dist .
python -m pip install dist/arcomotor_engine-0.1.0.dev0-py3-none-any.whl
python -m games.plataformas.jugar_valle
python -m engine.ui.editor --archivo nivel.json
```

La distribución `arcomotor-engine` todavía no está publicada en PyPI. El wheel usa las rutas Python portables. Consulta el [flujo de edición y las comprobaciones por plataforma](docs/fase35-informe.md).

### Probar el motor

Desde la raíz del proyecto, con el entorno instalado, comprueba el paso fijo sin ventana o compara la posición confirmada y la interpolada con tu GPU.

```powershell
.venv\Scripts\python.exe -m examples.simulation_clock --headless --hz 144 --frames 1440
.venv\Scripts\python.exe -m examples.simulation_clock --ventana --tiempo-real --simulacion-hz 10 --frames 1800
```

El primer comando debe producir 600 pasos y 1.440 presentaciones lógicas. La [guía de la fase 31](docs/fase31-pc.md) explica cómo interpretar el movimiento de las dos marcas y los contadores. También puedes probar la [superficie de render](docs/fase30-pc.md) o consultar la [guía del valle](docs/fase29-pc.md) y el [formato del nivel](docs/adr/ADR-0008-niveles.md).

### Probar las capacidades del motor

Desde el repositorio con el entorno activo, la demostración integra los cinco subsistemas y se ejecuta sin GPU ni dispositivo de audio.

```powershell
python -m examples.engine_systems --headless --idioma es --codec OPUS
python -m examples.engine_systems --headless --idioma en --codec VORBIS
```

En Windows con MSVC puedes compilar o actualizar la extensión de física con `python -m scripts.build_native`. [Verificar el presupuesto de 1,5 ms](docs/fase37b-informe.md). El wheel conserva la ruta Python. [API y límites de los subsistemas](docs/fase37-informe.md).

### Repetir una partida

Para guardar las órdenes de juego en una cinta local, elige un archivo nuevo y ejecuta el primer comando. El segundo verifica cada ciclo sin abrir la ventana. El [informe de repetición](docs/fase36-informe.md) describe las comprobaciones y límites.

```powershell
python -m games.plataformas.jugar_valle --manual --grabar partida.rpl
python -m games.plataformas.jugar_valle --reproducir partida.rpl
```

### Jugar y comprobar el valle

Con las dependencias instaladas, desde la raíz en PowerShell:

```powershell
.venv\Scripts\python.exe -m games.plataformas.jugar_valle --manual
```

La ventana abre a 1280 × 720. Añade `--resolucion 801x603` para elegir otro tamaño inicial en `--manual` o `--ventana`. También puedes arrastrar los bordes. Con `--cadencia` el informe guarda los tamaños inicial y final en píxeles y los cambios entre dibujos.

Para dibujar menos píxeles, añade `--escala-render 75`. En una ventana de 1280 × 720 el motor dibujará una escena de 960 × 540 y la ampliará a toda la ventana. Se admite un porcentaje entero de 25 a 100 por eje. Una escala menor puede suavizar contornos y perder líneas finas. El informe de cadencia registra tanto la resolución de escena como la de ventana.

Cruza el puente, pasa bajo el arco y sube a la balsa dorada. Deja que te transporte y alcanza la línea dorada del patio. WASD mueve al personaje, espacio salta, P pausa o reanuda, R reinicia y Escape sale. La placa roja quita vida y la amarilla impulsa. El hielo prolonga el deslizamiento y el barro reduce la velocidad.

Añade `--interpolar` para suavizar el movimiento de la cámara, el personaje y la balsa. El dibujo queda un paso por detrás del tiempo de juego. Si la línea de visión puede cruzar una pared durante la mezcla, los tres pasan a la postura física actual. La pausa y la inspección con X también muestran la postura exacta. Sin la opción se dibuja el último paso ejecutado.

Al cambiar de aplicación o minimizar la ventana, la partida manual se pausa. Cuando vuelvas, espera a ver el valle y pulsa P para seguir. Suelta y vuelve a pulsar las direcciones que mantenías al reanudar.

**Para practicar un salto**, pulsa B para jugar a un cuarto de velocidad. Pulsa P para pausar y X para avanzar un paso de 1/60 s. Pulsa espacio y X juntos para iniciar el salto en ese paso. El título muestra la velocidad y el número de paso en pausa. [Guía de cámara lenta y avance paso a paso](docs/fase26-bloque101-pc.md).

**Para repetir una maniobra**, pulsa C para marcar y Z para volver. En mando usa LB y RB. Ambas órdenes dejan el juego en pausa. Puedes probar otra dirección con X o continuar con P o Start. La marca se conserva si caes, se sustituye al marcar otra vez y se borra al reiniciar manualmente o salir. [Guía para el PC](docs/fase26-bloque102-pc.md).

Para jugar con mando, añade `--mando` al comando manual. Deja los controles en reposo al conectar. Usa la palanca izquierda o la cruceta para caminar, A para saltar, Start para pausar o seguir e Y para reiniciar. Al desconectar el mando la partida se pausa y puedes continuar con P.

| Tarea | Comando con el entorno activado |
| --- | --- |
| Probar la fase 29 con ventana | `python -m pytest tests/test_phase29.py tests/test_phase29_pixels.py --hardware -ra` |
| Medir la proyección a tamaño estable | `python -m benchmarks.phase29_scale --headless --perfil` |
| Comparar el 100 % y el 50 % en la misma ventana | `python -m benchmarks.phase29_scale --ventana --escala-render 50 --pares 12` |
| Verificar la fase 28 con ventana | `python -m pytest tests/test_phase28.py tests/test_phase28_readback.py --hardware -ra` |
| Auditar el encuadre en seis formatos | `python -m benchmarks.phase28_viewport --headless --auditar --perfil` |
| Medir cambio de tamaño, dibujo estable y captura | `python -m benchmarks.phase28_viewport --ventana --rondas 6` |
| Probar la fase 27 sin ventana | `python -m pytest tests/test_phase27.py tests/test_block107.py tests/test_block108.py tests/test_block109.py tests/test_phase27_framing.py -ra` |
| Verificar el encuadre completo en 98 giros | `python -m benchmarks.phase27_framing --headless --auditar` |
| Medir el coste de anticipar paredes | `python -m benchmarks.phase27_arm --headless --aviso --perfil` |
| Comprobar las oclusiones en 48 giros | `python -m benchmarks.phase27_occlusion --headless --auditar` |
| Medir el coste de interpolar y calcular las matrices | `python -m benchmarks.phase27_view --headless --perfil` |
| Verificar la fase 26 sin GPU | `python -m scripts.verificar_fase26 --headless` |
| Verificar las ventanas y recoger la cadencia en el PC | `python -m scripts.verificar_fase26 --ventana` |
| Ver el recorrido automático | `python -m games.plataformas.jugar_valle --ventana` |
| [Medir la cadencia de dibujo en el PC](docs/fase26-bloque103-pc.md) | `python -m games.plataformas.jugar_valle --ventana --cadencia` |
| Comparar velocidad normal y lenta en una partida | `python -m games.plataformas.jugar_valle --manual --cadencia` |
| Validar la ruta sin ventana | `python -m games.plataformas.jugar_valle` |
| Comparar cadencias y medir el paso con reloj | `python -m benchmarks.fase26_valle --headless --perfil` |
| [Comprobar el cambio de ventana en el PC](docs/fase26-bloque99-pc.md) | `python -m games.plataformas.jugar_valle --manual --informe` |
| [Probar el mando y el regreso con Start](docs/fase26-bloque100-pc.md) | `python -m games.plataformas.jugar_valle --manual --mando --informe` |
| Medir la entrada y la simulación manual | `python -m benchmarks.fase26_control --headless --perfil` |
| Comparar teclado y mando simulado | `python -m benchmarks.fase26_control --headless --mando --perfil` |
| Comparar velocidad normal, cámara lenta y paso suelto | `python -m benchmarks.fase26_tiempo --headless --perfil` |
| Medir la creación y recuperación de una marca sobre la balsa | `python -m benchmarks.fase26_marca --headless --perfil` |
| Medir el coste del informe de cadencia sin dibujar | `python -m benchmarks.fase26_cadencia --headless --perfil` |
| [Comprobar el terreno y la carga de recursos](docs/fase26-bloque104-pc.md) | `python -m pytest tests/test_bloque104.py tests/test_assets.py::TestAssetServer tests/test_terrain.py` |
| Comparar la caché de alturas y el cálculo directo con 32.000 agentes | `python -m benchmarks.fase26_estabilidad --headless --perfil` |
| Regenerar el GLB versionado y su vista de inspección | `python -m games.plataformas.valle --png valle.png` |
| Probar una recocción sin reemplazar el GLB del juego | `python -m games.plataformas.valle --salida copia.glb` |
| Medir la simulación y perfilar la ruta | `python -m benchmarks.fase25_valle --headless --perfil` |
| Medir el bucle con dibujo en GPU física | `python -m benchmarks.fase25_valle --ventana --exigir-gpu` |
| [Comprobar el presupuesto de la fase 25 en un PC con GPU](docs/fase25-prueba-pc.md) | `.\scripts\verificar_fase25.ps1 -EnFrio` |

### Otros ejemplos

Pruébalo: `uv run python examples/visor_glb.py --editar` (WASD para moverte, ratón derecho para mirar; la pirámide se reescribe sola cada 2 s y la verás cambiar sin reiniciar).

Para desarrollar: `uv sync --group dev` y `.\scripts\check.ps1 -Hardware` (CI local).

En Windows, `.\scripts\setup_freethreaded.ps1` prepara y comprueba el entorno opcional `.venv-t` sin cambiar `.venv`. [Prueba sin GIL y alcance](docs/fase37c-informe.md).
Demos: `uv run python examples/ecs_cubes.py 100000` (motor completo; añade `--headless` para medir CPU sin GPU compitiendo, `--dev` para el modo con validaciones) · `examples/instanced_cubes.py` · `examples/clear_window.py`.
Benchmarks: `s5_ecs.py` (escenario ECS), `s5_ecs_overhead.py` (coste de la abstracción, medición pareada), `s6_layout.py` (layout CPU vs GPU).

## Empieza aquí

**[Manual de uso](docs/manual/manual.html)** — cómo se construye un juego con este motor: el paradigma, cada término explicado, código de todas las piezas e ilustraciones. Si es tu primer contacto con el proyecto, este es el documento.

En PDF: `python scripts/build_manual.py` genera `docs/manual/Motor-Manual.pdf` (26 páginas). **Todos sus ejemplos se ejecutan** con `python examples/manual_verificado.py`, y el generador se niega a producir el PDF si alguno falla.

Ejemplos acompañantes: `uv run python examples/tutorial_particulas.py` (paso a paso comentado) y `examples/manual_verificado.py` (los bloques del manual, uno a uno).

**[Guía del motor](docs/GUIA.md)** — anterior al manual y **parcialmente desfasada** (llega hasta la Fase 5). Conserva las analogías largas y el recorrido del frame línea a línea, que el manual resume.

## Documentos fundacionales

| Documento | Contenido |
|---|---|
| [Constitución](docs/00-CONSTITUCION.md) | Normas supremas: misión, nicho y renuncias; política de frontera nativa; runtime; presupuestos p99; reglas de hot path; GC; modos de ejecución; proceso |
| [Arquitectura global](docs/01-ARQUITECTURA.md) | Principio «CPU delgada, GPU gorda»; capas L0–L5 y regla de dependencia; plugins; ciclo de vida del frame; mapa de módulos |
| [Roadmap](docs/02-ROADMAP.md) | Fases 0–7+ con criterios de salida medibles; registro de riesgos vivos |

## Diseños de subsistema

- [RHI v1](docs/design/rhi-v1.md) — API gráfica del motor (Fase 2)
- [ECS v1](docs/design/ecs-v1.md) — arquetipos columnar y queries duales (Fase 3)

## Decisiones registradas (ADRs)

1. [ADR-0001](docs/adr/ADR-0001-runtime.md) — CPython ≥3.14.5 estándar; GC gestionado; free-threading como upside
2. [ADR-0002](docs/adr/ADR-0002-frontera-nativa.md) — Política de frontera nativa de tres niveles
3. [ADR-0003](docs/adr/ADR-0003-stack-grafico.md) — wgpu-py tras una RHI de tres niveles; arquitectura GPU-driven
4. [ADR-0004](docs/adr/ADR-0004-ecs.md) — ECS de arquetipos con columnas numpy SoA; API de queries dual
5. [ADR-0005](docs/adr/ADR-0005-concurrencia.md) — Scheduler declarativo con ejecutores intercambiables
6. [ADR-0006](docs/adr/ADR-0006-modos-ejecucion.md) — Modos desarrollo/rendimiento como contrato de primera clase
7. [ADR-0007](docs/adr/ADR-0007-audio.md) — Audio
8. [ADR-0008](docs/adr/ADR-0008-niveles.md) — Escenas con representación visual y física independiente

Las decisiones se fundamentan en una investigación multi-agente con verificación adversarial (2026-07-25) sobre el estado real de Python 3.14 (free-threading, subinterpretadores, JIT, reversión del GC incremental en 3.14.5), el ecosistema gráfico Python (wgpu-py/WebGPU) y los precedentes históricos de motores en Python.
