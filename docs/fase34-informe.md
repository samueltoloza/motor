# Fase 34 · Iluminación de niveles, materiales e interfaz

[Diseño](design/fase34-v1.md) · [Panel](design/fase34-panel.md) · [ADR-0018](adr/ADR-0018-nivel-materiales-ui.md) · [Revisión](fase34-revision.md)

Base ed48b76. La prueba sobre tres bandas coloreadas confirma respuesta
al cambiar la profundidad de un atlas de dos cascadas, los parámetros PBR
y el entorno. La iluminación se activa con `LevelFeature(..., lit=True)`
o con luces o mapa de sombras. En la prueba de desplazamiento vertical se
emite un rango de tres en color y los tres como emisores. La geometría
completa cubre más de 3.900 píxeles de 4.096. El recorte no subdivide
submallas enormes que atraviesan toda la vista.

Ocho materiales con una textura 256² pasaron de ocho capas y 72 subidas
a una capa y nueve subidas. Esto ahorra 7/8 de almacenamiento de esa
imagen. En un presupuesto de 16 bytes la secuencia compartir, separar y
reunir produjo 3, 6 y 3 subidas pendientes. No se promete el mismo factor
para imágenes distintas con contenido idéntico.

## Interacción

Usar `Widget(..., editable=True, max_length=256)` y `ui.update(state, pad)`
una vez por lectura. Tab y Mayús+Tab recorren los controles activos. Enter
y A devuelven el comando. Las flechas horizontales editan la posición del
cursor y la cruceta recorre el foco. `ui.text(index)` entrega el valor.
Las pruebas usan una fuente de mando simulada. No se amplió el repertorio
del atlas ni se implementó composición IME.

## Medidas sin GPU

Xeon Bronze 3106, CPython 3.14.5 con GIL y temperatura no controlada.
`python -m benchmarks.phase34_ui --headless --perfil`. Cinco rondas de
32 pares para construir y consultar y cuatro pares por ronda para encolar.
Los controles de construcción comparan el mismo camino consigo mismo.
La compilación ya era diferida. Se conserva una compilación por conjunto.
La ordenación estable se calcula al compilar con claves enteras de 64 bits.

| Caso | Medianas A/B ms | p99 A/B ms | B/A por ronda | Dispersión suelo |
|---|---|---|---|---|
| Compilar 200 | 0,777 / 0,761 | 1,772 / 1,464 | 0,892 · 0,981 · 1,000 · 0,979 · 0,942 | 1,979 |
| Compilar 1.000 | 2,796 / 2,784 | 3,922 / 4,127 | 0,999 · 0,998 · 0,998 · 0,999 · 0,994 | 1,049 |
| Encolar 200 | 17,437 / 0,013 | 20,883 / 0,029 | 0,00080 · 0,00107 · 0,00061 · 0,00072 · 0,00060 | 1,046 |
| Encolar 1.000 | 87,367 / 0,046 | 101,395 / 0,065 | 0,00034 · 0,00058 · 0,00040 · 0,00053 · 0,00069 | 1,059 |

Control B/B al encolar 200, 0,995 · 1,035 · 1,005 · 1 · 1. Con 1.000,
1,002 · 1,012 · 1,002 · 1 · 1,017. Dispersiones 1,018 y 1,045.
Las mediciones de encolado son sobre etiquetas sin cambios, antes del
ajuste de recorte del cursor. Se contrastaron los vértices completos. La
copia de un lote estático ya queda en NumPy y no justifica un kernel C.
Un conjunto que cambie cada frame aún paga la reconstrucción.

## Verificación local

CI con hardware, Ruff, formato y arranque ECS en verde. Pytest registró
`2804 passed, 1 skipped, 3 xfailed in 1336.84s`. La comprobación informativa sin GIL no arrancó
por la ausencia del intérprete configurado en el servidor. Pasaron además los 146 casos dirigidos tras la revisión.
