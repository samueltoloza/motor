# Fase 32 · Acta física de Windows

En tu PC, inicia sesión en el escritorio local con la GPU activa y usa la
copia actualizada del proyecto. Desde su raíz en PowerShell prepara el entorno
con CPython 3.14.5 o posterior de la rama 3.14. Se requiere uv y para generar
las extensiones, MSVC con el SDK de Windows.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m scripts.build_native
```

Deja enfriar el equipo, cierra otras cargas y conecta un mando compatible con GLFW.

```powershell
.\.venv\Scripts\python.exe -m scripts.verificar_fase32
```

El verificador abre ventanas sucesivas. Déjalas terminar, sin minimizar ni
cerrar. Primero ejecuta F25 en frío con exigencia de GPU física, después
el Valle a 100, 75 y 50 %, las superficies de F30, las cadencias de F31
y los tests de píxeles. En la comparación a 10 Hz revisa que la marca
turquesa se desplace más suavemente que la ámbar.

## Prueba manual

Al aviso pulsa Intro. Con la ventana activa y el mando en reposo, camina
con el stick, suéltalo, cambia el tamaño y comprueba el encuadre. Cambia a
otra aplicación con Alt+Tab y vuelve. Deja el mando en reposo. La partida
debe permanecer pausada hasta que pulses y sueltes Start. Da varios pasos,
espera un segundo y usa Esc. Un resultado incompleto no acredita el mando.

Conserva la carpeta anunciada en `build/fase32-pc-*`, incluidos JSON, XML y
registros. Añade modelo de GPU y mando, controlador, resolución, frecuencia,
estado térmico y resultado visual. Revisa que no se hayan omitido pruebas,
que el adaptador sea físico, que haya siete hitos en 585 pasos y compara p50
y p99 de CPU activa y espera de envío por separado en cada JSON de cadencia.
El envío incluye trabajo del driver. No mide exclusivamente tiempo de GPU.
Desde F36 el verificador conserva las órdenes de juego de la prueba
manual en `manual.rpl` y repite la simulación sin ventana. Guarda el
resultado en `repeticion.txt`. La cinta sirve para reproducir esa partida
en un segundo equipo con la misma versión y nivel. Consulta la
[guía de repetición](fase36-informe.md). El script no publica ningún dato.

Más detalle en [F29](fase29-pc.md), [F30](fase30-pc.md) y [F31](fase31-pc.md).
