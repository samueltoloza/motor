# Fase 37 · Subsistemas de propósito general

[Diseño](design/fase37-v1.md) · [Panel](design/fase37-panel.md) · [Revisión](fase37-revision.md) · [Ejemplo completo](../examples/engine_systems.py)

El director pidió ofrecer estas capacidades a quien construye juegos
con el motor. La fase amplía el criterio de F36. No modifica partidas
ni reglas de los juegos existentes.

## Reproducción

Desde el repositorio actualizado con CPython 3.14.5 o posterior de la
serie 3.14 y uv. El paso de MSVC es opcional en Windows.

```powershell
uv sync --locked --python 3.14 --group dev
.\.venv\Scripts\python.exe -m scripts.build_native
.\.venv\Scripts\python.exe -m examples.engine_systems --headless --idioma es --codec OPUS
.\.venv\Scripts\python.exe -m examples.engine_systems --headless --idioma en --codec VORBIS
.\.venv\Scripts\python.exe -m pytest tests/test_phase37.py
.\.venv\Scripts\python.exe -m benchmarks.phase37_systems --headless --perfil
```

Una esfera sigue el corredor de 21 triángulos alrededor de una pared.
Un módulo Lua calcula la puntuación y WebAssembly añade una bonificación.
Un pulso de ruido codificado se mezcla y atraviesa AudioRing. El texto
se resuelve en español o inglés. Ambas ejecuciones terminaron con
**213 puntos en 359 pasos**, tanto en el árbol con MSVC como con el wheel
en una instalación limpia de Windows. La prueba no emite sonido al hardware.

## API de uso

### [Navegación · ADR-0021](adr/ADR-0021-navegacion.md)

```python
from engine.ai import NavMesh

nav = NavMesh.from_grid([[True, False, True], [True, True, True]], radius=0.15)
path = nav.find_path((0.2, 0, 0.2), (2.8, 0, 0.2))
if path:
    print(path.points, path.length)
```

Para un nivel existente usar `NavMesh.from_collision(level.collision,
excluded=[2], max_slope=40)`. Excluir solo tipos de superficie que el
juego considere prohibidos. En el Valle se localizaron 1.247 caras con
pendiente máxima de 45 grados y se obtuvo una ruta de `(0, 0, 21)` a
`(0, 0, -10)`. El contrato de horneado requiere
aristas compartidas, suelo ya recortado y espacio para el agente.
`blocked` cierra caras durante una consulta. La salida sin ruta es None.

### [Cuerpos rígidos · ADR-0022](adr/ADR-0022-rigidos.md)

```python
from engine.physics import RigidBody, RigidWorld, add_ragdoll

world = RigidWorld()
world.add_plane()
crate = world.add(RigidBody.box((1, 2, 1), position=(0, 3, 0), mass=2))
crate.apply_impulse((1, 0, 0), point=(0, 4, 0))
parts = add_ragdoll(world, origin=(3, 1, 0))
for _ in range(120):
    world.step(1/60)
print(crate.position, crate.rotation, parts["head"].position, world.native)
```

Esferas, cajas orientadas y planos, restricciones de distancia o pivote
esférico y límite de inclinación. La figura contiene once sólidos y diez
articulaciones. Usar un paso fijo. Los objetos rápidos pueden atravesar
obstáculos finos con pocos subpasos. La API es independiente del
controlador de cápsula. No se simulan sólidos cóncavos arbitrarios.

### [Audio comprimido · ADR-0023](adr/ADR-0023-ogg.md)

```python
from engine.audio import Mixer, OggStream, Voice

mixer = Mixer()
with OggStream("ambiente.ogg") as stream:
    voice = mixer.add(Voice.from_stream(stream, loop=True))
    block = mixer.mezclar().copy()
    voice.seek(0)
```

Admite Ogg Vorbis y Ogg Opus mono o estéreo a 48 kHz. El productor usa
`read_into` o el mezclador para llenar el anillo. La caché de PCM tiene
un máximo de 64 KiB en estéreo. Para reactivar una voz terminada usar
`voice.seek(0)`. Las vistas internas de voz y mezcla pueden reutilizarse
en el bloque siguiente. La reproducción de efectos cortos admite
`load_ogg`. No hay remuestreo implícito.

### [Localización · ADR-0024](adr/ADR-0024-i18n.md)

```python
from engine.i18n import Translator

labels = Translator("es")
labels.install("es", {"items": {"one": "{count} pieza", "other": "{count} piezas"}})
labels.select("es-MX")
print(labels.text("items", count=3))
```

`load(language, path)` lee el mismo diccionario en JSON UTF-8.
Para exigir claves presentes usar `strict=True`. La resolución Unicode
de mensajes está separada de la fuente gráfica del proyecto.

### [Lua y WASM · ADR-0025](adr/ADR-0025-scripting.md)

```python
from engine.scripting import Script

with Script("lua", "function bonus(n) return n + 3 end") as module:
    print(module.call("bonus", 10))

source = '(module (func (export "bonus") (param i32) (result i32) local.get 0 i32.const 3 i32.add))'
with Script("wasm", source) as module:
    print(module.call("bonus", 10))
```

`Script.load` reconoce .lua, .wat y .wasm. Solo módulos locales de confianza.
No hay importaciones WASM ni enlace al mundo del juego. La cuota por
defecto es 100.000 instrucciones de la máquina correspondiente y 4 MiB
de memoria Lua o lineal de WASM. Estos límites no aíslan al proceso.

## Mediciones reproducibles

Servidor Xeon Bronze 3106, Windows, CPython 3.14.5 con GIL y sin ventana.
Estado térmico sin control independiente. Cinco rondas alternas con
control nulo B/B por caso. Tiempos en milisegundos. Delta es la mediana
de las diferencias pareadas. El separador decimal es el del programa.

| Caso | A p50/p99 | B p50/p99 | B/A por ronda | Delta | Suelo | Dispersión |
|---|---|---|---|---|---|---|
| nav B/A | 16.13160/20.20840 | 2.42850/2.61440 | 0.14784 · 0.15118 · 0.15054 · 0.15091 · 0.14687 | -13.703300 | 2.4826 | 1.084 |
| nav B/B | 2.41370/5.36600 | 2.41635/3.60190 | 0.97939 · 0.94878 · 0.97002 · 1.01374 · 0.99608 | -0.009600 | 2.4938 | 1.086 |
| rigid B/A | 17.15355/22.30830 | 3.28535/3.49310 | 0.19047 · 0.19226 · 0.1904 · 0.19159 · 0.19067 | -13.889500 | 2.4818 | 1.184 |
| rigid B/B | 3.24050/3.51640 | 3.24265/5.09410 | 0.98894 · 0.99108 · 0.99297 · 1.00959 · 1.00341 | 0.002300 | 2.4581 | 1.083 |
| VORBIS B/A | 6.85855/11.40600 | 8.29960/10.03030 | 1.2102 · 1.22245 · 1.19476 · 1.20743 · 1.21705 | 1.445200 | 2.4941 | 1.064 |
| VORBIS B/B | 8.32110/12.34310 | 8.31480/15.84980 | 0.99917 · 1.01026 · 1.00226 · 0.98988 · 0.99818 | 0.019300 | 2.4811 | 1.092 |
| OPUS B/A | 9.22215/14.40610 | 11.17405/14.03170 | 1.21995 · 1.22651 · 1.217 · 1.16827 · 1.1999 | 1.972750 | 2.4732 | 1.841 |
| OPUS B/B | 11.19480/18.65250 | 11.17080/22.50800 | 0.92378 · 1.00002 · 0.99693 · 0.99291 · 0.96182 | -0.058600 | 2.4920 | 1.456 |
| i18n B/A | 0.00050/0.00140 | 0.05900/0.13190 | 120.4 · 118.4 · 117.8 · 118.3 · 119.9 | 0.058500 | 2.5262 | 1.189 |
| i18n B/B | 0.05890/0.22000 | 0.05890/0.22780 | 1.0017 · 1.0 · 1.00085 · 0.99661 · 1.0017 | 0.000000 | 2.5597 | 3.297 |
| lua B/A | 0.02260/0.03510 | 0.70775/0.92070 | 31.01766 · 31.27685 · 31.21205 · 31.7471 · 31.82356 | 0.684350 | 2.5308 | 1.043 |
| lua B/B | 0.71055/0.89680 | 0.71490/0.93280 | 0.99003 · 1.01867 · 0.98875 · 1.00784 · 1.04272 | 0.008500 | 2.5551 | 2.683 |
| wasm B/A | 0.02330/0.04050 | 6.75895/11.35070 | 291.24525 · 292.52249 · 297.65179 · 294.2627 · 298.02222 | 6.729700 | 2.6448 | 1.099 |
| wasm B/B | 6.70495/8.50770 | 6.71680/7.75590 | 1.00038 · 1.00014 · 0.9992 · 0.99939 · 1.00655 | 0.002350 | 2.6159 | 1.062 |

- Nav, ocho pares por ronda sobre una rejilla 16 por 16 con una barrera.
  A reconstruye antes de cada ruta y B reutiliza. La búsqueda por sí
  sola supera el presupuesto de 1,5 ms del resto del frame. El perfil
  atribuye a find_path 0,029 de 0,045 s en ocho consultas. Hornear y
  planificar fuera de la actualización por entidad.
- Rigid, doce pares por ronda. Se restaura la misma postura de la figura
  con 18 contactos y ocho iteraciones por subpaso. A es Python y B es
  la extensión C. El coste de restaurar se incluye en ambos. En una
  prueba adicional coinciden las posiciones de todos los sólidos en
  180 pasos. El p99 de 3,49 ms del paso completo supera los 1,5 ms
  previstos para el resto de la CPU, aunque cabe en 6 ms sin otras cargas.
  No se extrapola a escenas más densas.
- Audio, ocho pares por ronda. Cada brazo procesa el archivo estéreo
  completo de 48.001 frames. A entrega un array completo y B lee en
  bloques de 256. El mayor coste compra memoria acotada. Los tiempos
  corresponden al archivo entero, no a un callback de 5,33 ms.
- i18n, cien pares por ronda. A devuelve una constante y B formatea
  el mismo texto con categoría y número. La referencia se acerca a la
  resolución del reloj. Actualizar cuando cambia el contenido.
- Scripts, doce pares por ronda de 64 invocaciones. A usa aritmética
  Python y B cruza la frontera del intérprete cada vez. Antes de guardar
  firmas, WASM midió 9,138 ms p50 y 13,846 ms p99. El coste final sigue
  aconsejando agrupar trabajo en una función de módulo y evitar una
  llamada por entidad. El tiempo de compilar no está en el banco.

Con pocas decenas de muestras p99 se aproxima al máximo observado.

## Distribución comprobada

El wheel portable de 1.358.957 bytes contiene 191 entradas y excluye
binarios locales y cachés. En Windows se instaló en un entorno vacío y
se ejecutó también la partida del Valle, 7 de 7 hitos en 585 pasos.
En Linux se usó el mismo wheel extraído en E, dependencias binarias de
Linux y un contenedor preexistente sin red, en modo de solo lectura.
Se comprobó la ruta de importación. Pasaron las 48 pruebas de F37 y el
ejemplo Opus. La matriz de GitHub incluye ahora F37. No se ha validado
macOS localmente.

## CI local

`./scripts/check.ps1 -Hardware` terminó con código 0. Pasaron Ruff, la
comprobación de formato y el arranque ECS. Pytest registró
`2883 passed, 1 skipped, 3 xfailed in 1513.87s`. La comprobación informativa sin GIL
no se pudo ejecutar porque al entorno `.venv-t` le falta su intérprete.
