# Fase 35 · Distribución, escenas, red y editor

[Diseño](design/fase35-v1.md) · [Panel](design/fase35-panel.md) · [ADR-0019](adr/ADR-0019-plataforma.md) · [Revisión](fase35-revision.md)

## Verificación por sistema

- Windows Server, CPython 3.14.5 y adaptador de Microsoft. Wheel
  `arcomotor_engine-0.1.0.dev0-py3-none-any.whl` instalado en un entorno
  vacío. Con `python -I` fuera de la raíz importó desde site-packages,
  completó 7/7 hitos en 585 pasos y exportó dos objetos. Pasaron 54 pruebas
  dirigidas de editor, capas y sesión, además del conjunto común de 39.
- Linux en Docker, Python 3.14 sobre Debian bookworm, Xvfb y Mesa.
  Construcción e instalación de wheel en la imagen, Valle 7/7 desde /tmp.
  Pasaron las mismas 39 pruebas con ventana y RHI, incluidas lectura de
  píxeles, iluminación, sesión y UDP en loopback.
- La [matriz de CI](../.github/workflows/platforms.yml) repite instalación
  y pruebas con los [ejecutores de GitHub](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).
  macOS se evalúa en esa matriz al subir. Sin comprobación local en Mac,
  Wayland ni una tarjeta física.

```powershell
docker build -f scripts/platform.Dockerfile -t arcomotor-test:35 .
docker run --init --rm --network none --memory 1024m arcomotor-test:35
docker run --init --rm --network none --memory=128m --memory-swap=128m -e OPENBLAS_NUM_THREADS=1 arcomotor-test:35 python -m benchmarks.phase35_platform --headless --memoria
```

Con 128 MiB de límite y sin intercambio, se leyeron 268.502.652 bytes
en 13.245 registros GLB, cada uno con la misma escena real de dos objetos.
El tamaño del archivo excede dos veces el límite. Se cotejó cada registro
y se descartó. Pico de asignaciones Python de la lectura medido por
tracemalloc de 61.656 bytes. No mide la memoria total del proceso.
La instalación y desalojo de los recursos en GPU corresponden al consumidor.

## Editor reproducible

Ejecutar `python -m engine.ui.editor --archivo nivel.json`. Con ratón o
Tab y Enter, seleccionar un objeto, editar los tres campos y pulsar
POSICION o DIMENSIONES. CAJA y PILAR añaden objetos. GUARDAR persiste
y ABRIR recupera. El documento inicial incluye una base y un pilar.
EJECUTAR DESDE 0 mueve el pilar de x = 1 a x = 0 y lo eleva a 3 de altura.
Para crear otra secuencia, usar LIMPIAR GRAFO, seleccionar el objeto,
introducir el desplazamiento y pulsar NODO MOVER. Introducir tamaños
positivos y pulsar NODO ESCALA. Seleccionar el nodo 0, CONECTAR y después
el nodo 1. EXPORTAR escribe GLB, PNG y zones junto al documento. Escape
cierra la ventana. La vista admite siete nodos visibles y SIGUIENTE desplaza
la selección. La columna exige dimensiones iguales en X y Z.

`python -m engine.ui.editor --headless --archivo nivel.json` crea el ejemplo
si falta, abre, ejecuta y exporta. El JSON conserva el estado anterior a la
ejecución. La exportación reemplaza las tres salidas del mismo nombre.

## Mediciones

`python -m benchmarks.phase35_platform --headless --perfil` sobre Xeon
Bronze 3106, Windows Server, CPython 3.14.5 con GIL, estado térmico sin
control independiente. Cinco rondas alternadas, costes en milisegundos.

| Caso | p50 A/B | p99 A/B | B/A por ronda | Dispersión suelo |
|---|---|---|---|---|
| LocalLink y SecureLink, 256 pares de 1.200 bytes | 0,0083 / 0,0691 | 0,0131 / 0,1262 | 8,826 · 8,826 · 8,903 · 8,759 · 8,890 | 1,061 |
| Control B/B de canal | 0,0690 / 0,0691 | 0,1253 / 0,1286 | 1 · 1 · 1 · 1 · 1 | 1,041 |
| Leer 16 zonas, 24 pares idénticos | 0,6759 / 0,6781 | 2,0806 / 1,7332 | 1,002 · 1,018 · 1,002 · 0,999 · 1,000 | 1,527 |
| Control B/B de lectura | 0,6762 / 0,6792 | 0,9509 / 0,9479 | 1,011 · 1,014 · 0,982 · 1,032 · 0,986 | 1,632 |

El coste mediano adicional del canal establecido es 61 µs por mensaje,
sin apertura ni esperas de red. El banco de lectura es una comprobación
de repetibilidad. No demuestra una ganancia de velocidad.

## Verificación local

CI con hardware, Ruff, formato y arranque ECS en verde. Pytest registró
`2818 passed, 1 skipped, 3 xfailed in 1361.72s`. La comprobación informativa sin GIL no arrancó
por la ausencia del intérprete configurado en el servidor.
