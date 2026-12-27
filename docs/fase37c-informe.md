# Fase 37c · Comprobación de compatibilidad sin GIL

[Diseño](design/fase37c-v1.md) · [Panel](design/fase37c-panel.md) · [Revisión](fase37c-revision.md) · [ADR-0001](adr/ADR-0001-runtime.md)

## Resultado

El entorno aislado de Windows con **CPython 3.14.11t** ejecutó un
frame completo y alcanzó el estado STOPPED con el GIL inactivo en
los siete puntos de comprobación. El entorno principal conserva
CPython 3.14.5 con GIL.

El iniciador anterior buscaba un intérprete inexistente instalado en
otro perfil de Windows. También había una versión de wgpu fuera del
intervalo del proyecto. Se conservó el entorno anterior como respaldo
local y se reconstruyó `.venv-t` desde el archivo de bloqueo.

## Repetir en Windows

Desde el repositorio, con PowerShell y uv disponible, ejecutar

```powershell
.\scripts\setup_freethreaded.ps1
```

Si uv está fuera del PATH, pasar `-Uv` con la ruta absoluta de
`uv.exe`. La primera ejecución necesita acceso a los paquetes y a un
CPython 3.14t compatible. Reservar `.venv-t` para esta prueba. Si se ha
copiado desde otra máquina, conservarlo antes con otro nombre. El script
sincroniza solo el grupo `free-threaded` con `--locked --no-build`.
Si no puede preparar el entorno o la comprobación falla, devuelve error.
Se probó con uv 0.14.0.

Para repetir sin descargar paquetes ni sincronizar el entorno

```powershell
.\.venv-t\Scripts\python.exe -I -X utf8 scripts\smoke_freethreaded.py
```

Para verificar el proyecto completo

```powershell
.\scripts\check.ps1 -Hardware
```

El CI distingue omisión, error y éxito de la prueba opcional. En GitHub
Actions se debe consultar el paso de comprobación del trabajo
`free-threaded`, ya que su fallo no bloquea el resultado global.

## Qué se comprobó

El grupo resolvió GLFW 2.10.2, NumPy 2.5.1, wgpu 0.31.1, cffi 2.1.0,
pycparser 3.0 y rendercanvas 2.7.2 en Windows. `uv pip check` confirmó
su compatibilidad y `uv lock --check` comprobó el bloqueo de 32 paquetes.
El cambio en uv.lock solo añade las entradas del grupo.

El script exige un build de CPython 3.14t desde 3.14.5 y comprueba que
el GIL esté desactivado por defecto. Rechaza forzarlo por argumento. El
modo aislado ignora las variables PYTHON_GIL y PYTHONPATH del usuario.
Las tres bibliotecas gráficas deben proceder del entorno y coincidir
con el lock. Se verifica el núcleo del árbol de trabajo. Los controles
siguen activos al optimizar Python con `-O`.

El objetivo de esta prueba es validar el arranque y el ciclo del núcleo
con el conjunto de dependencias del ADR. Quedan fuera la concurrencia
de todos los subsistemas, las extensiones de física y cámara en ABI
cp314t, los presupuestos de rendimiento y la validación de hardware físico.

## Validación local

El CI completo de Windows con `-Hardware` terminó con código 0.
Ruff y formato pasaron, incluidas comprobaciones explícitas del script.
Pytest registró `2905 passed, 1 skipped, 3 xfailed in 1342.70s`.
Las once pruebas nuevas pasaron. También pasaron el arranque ECS y la
prueba real de CPython 3.14.11t. Se verificó la línea de éxito específica
de la prueba sin GIL en la salida del CI.
