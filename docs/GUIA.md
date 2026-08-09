# Guía del motor: conceptos, flujo y cómo usarlo

> **Este documento es anterior al [manual de uso](manual/manual.html) y está
> parcialmente desfasado**: describe el motor hasta la Fase 5, así que no cubre
> assets cocinados, PBR, sombras, física, animación, partículas, entrada de
> mando, audio, escenas, guardado ni tiempo de juego. Para *cómo se usa el motor
> de hoy*, ve al manual. Esta guía se conserva porque tiene dos cosas que el
> manual no repite: las analogías largas y el recorrido del frame línea a línea.

Este documento explica **todo lo que hay dentro del motor** con analogías sencillas, sin dar por sabido nada. Está pensado para leerse de arriba abajo la primera vez y luego usarse como referencia.

Los otros documentos tienen otro propósito: la [Constitución](00-CONSTITUCION.md) dice *qué está permitido*, los [ADRs](adr/) dicen *por qué se decidió así*, y los informes de fase dicen *qué se midió*. Este dice **qué es cada cosa y cómo se usa**.

---

## 1. Qué es esto (y qué no)

Es un motor de videojuegos escrito en Python 3.14. Hoy sabe: abrir una ventana, mantener un mundo con cientos de miles de entidades, simularlas con sistemas que tú escribes, y dibujarlas en pantalla a 60 fps.

No sabe todavía: cargar modelos de archivos, sonido, física de colisiones, editor visual, red. Eso llega en fases posteriores.

**La idea rectora es «CPU delgada, GPU gorda»**: Python decide *qué* pasa, pero el trabajo bruto lo hacen la tarjeta gráfica y numpy. Python es el director de orquesta, no el que toca los instrumentos.

---

## 2. La idea que lo explica todo: el frame y su presupuesto

Un juego a 60 fps dibuja una imagen nueva cada **16,6 milisegundos**. Ese número manda sobre absolutamente todas las decisiones del motor.

> **Analogía.** Imagina un cocinero que debe servir un plato cada 16,6 milisegundos, sin parar, para siempre. No puede improvisar, no puede buscar ingredientes, no puede fregar en medio del servicio. Todo lo que haga tiene que caber en ese hueco. Si un plato tarda 20 ms, el comensal ve el tirón.

A cada imagen se le llama **frame** (fotograma). El **frame loop** (bucle de frames) es el corazón del motor: repetir «actualizar el mundo, dibujarlo» para siempre.

De esos 16,6 ms, el motor se reserva un **presupuesto** de 6 ms para el código Python, repartido así (Constitución §4):

| Partida | Presupuesto | Qué incluye |
|---|---|---|
| Simulación (ECS) | 3,0 ms | mover, chocar, decidir, envejecer… |
| Render CPU | 1,5 ms | preparar las órdenes para la tarjeta gráfica |
| Resto | 1,5 ms | eventos de ventana, limpieza, contabilidad |

El resto del frame es de la GPU y de esperar al monitor. Cuando en los informes lees «cabe en presupuesto», es esto.

---

## 3. Las capas: por qué el código está donde está

El motor está dividido en pisos, y hay una única regla: **cada piso puede usar los de abajo, nunca los de arriba**.

> **Analogía.** Un edificio donde las ventanas solo miran hacia abajo. El del quinto ve el patio del primero; el del primero no sabe siquiera que existe un quinto. Así, cambiar el quinto piso jamás rompe el primero.

| Piso | Nombre | Qué vive ahí | Ejemplo del repo |
|---|---|---|---|
| **L0** | Frontera de plataforma | Lo que toca el hardware: ventana, teclado, tarjeta gráfica | [`engine.platform`](../src/engine/platform/), [`engine.rhi`](../src/engine/rhi/) |
| **L1** | Core | Infraestructura pura: arranque, reloj, eventos, registro | [`engine.core`](../src/engine/core/) |
| **L2** | Runtime | El corazón de datos: entidades y planificación | [`engine.ecs`](../src/engine/ecs/), [`engine.jobs`](../src/engine/jobs/) |
| **L3** | Dominio | Render, física, audio… y la composición del motor | [`engine.render`](../src/engine/render/), [`engine.runtime`](../src/engine/runtime/) |
| L4/L5 | Herramientas y productos | Editor, launcher (aún no existen) | — |

**Por qué importa:** el ECS (L2) no sabe que existe una tarjeta gráfica. Eso permite simular sin GPU (para tests, o para un servidor de juego), y permite cambiar de tarjeta gráfica sin tocar la simulación. Hay un test que lo verifica automáticamente: [`test_layering.py`](../tests/test_layering.py).

---

## 4. El lado de la tarjeta gráfica

### 4.1 GPU, draw call e instancing

La **GPU** (tarjeta gráfica) es un ejército de obreros muy tontos pero millones a la vez. Sabe hacer una sola cosa —matemáticas simples sobre montones de datos— pero increíblemente rápido.

Un **draw call** («orden de dibujo») es cada vez que la CPU le dice «dibuja esto».

> **Analogía.** Encargar sellos a una imprenta. Cada encargo lleva papeleo: rellenar formulario, mandarlo, esperar acuse. Si pides 100.000 sellos en **100.000 encargos separados**, te pasas la vida rellenando formularios. Si pides **un solo encargo de 100.000 sellos**, el papeleo se hace una vez.

Ese «un solo encargo de muchas copias» se llama **instancing** (instanciación). Es la técnica central del motor: en la demo de 100.000 cubos hay **un** draw call, no cien mil.

Medimos que cada llamada a la API gráfica cuesta ~1,5 µs. Con 1,5 ms de presupuesto, eso son ~1.000 llamadas como máximo absoluto. Por eso el motor está construido para hacer **decenas**, no miles.

### 4.2 Las piezas de un dibujo

| Concepto | Analogía | Para qué sirve |
|---|---|---|
| **Buffer** | Una caja de datos en la memoria de la GPU | Guardar cualquier cosa: posiciones, colores, índices |
| **Vertex buffer** | La lista de esquinas de una figura | Decir dónde están los puntos del cubo |
| **Index buffer** | La receta de «une el punto 0 con el 1 y el 2» | Reutilizar esquinas sin repetirlas |
| **Shader** | El obrero de la cadena de montaje, con su instrucción única | Programa que corre en la GPU, una vez por vértice o por píxel |
| **Vertex shader** | El que coloca cada esquina en pantalla | Transforma posiciones 3D → 2D |
| **Fragment shader** | El que pinta cada píxel | Decide el color final |
| **Pipeline** | La configuración completa de la cadena de montaje | Qué shaders, qué formato de datos, si mira profundidad… |
| **Bind group** | La bandeja de materiales extra que el obrero necesita | Pasar la cámara, texturas, parámetros al shader |
| **Render pass** | Una sesión de trabajo sobre un lienzo | Agrupar dibujos que van al mismo destino |
| **Depth buffer** | Una hoja paralela anotando «qué tan lejos está lo que ya pinté aquí» | Que lo cercano tape lo lejano |

### 4.3 RHI: el traductor universal

Existen varias marcas de «idioma» para hablar con tarjetas gráficas: Vulkan, DirectX 12, Metal, OpenGL, WebGPU. Cada una habla distinto.

> **Analogía.** Un adaptador de enchufe universal. Tú enchufas siempre igual; el adaptador se encarga de que funcione en cualquier país.

La **RHI** (*Render Hardware Interface*) es esa capa. El motor **nunca** habla con la tarjeta directamente: pide cosas a la RHI, y la RHI traduce. Hoy la implementación usa WebGPU por debajo, pero el resto del motor no lo sabe — y hay un test que lo comprueba.

**Para qué sirve de verdad:** si mañana la biblioteca que usamos desaparece o queremos DirectX nativo, se reescribe la RHI (un módulo) y no el motor entero.

---

## 5. El lado de los datos: el ECS

Esta es la parte más importante y la menos intuitiva. Merece la pena entenderla bien.

### 5.1 El problema que resuelve

La forma «natural» de programar un juego es con objetos: una clase `Enemigo` con su posición, su vida y sus métodos. Funciona con 100 enemigos. Con 100.000 en Python, es inviable: cada objeto es una cajita dispersa en memoria y tocarlos uno por uno cuesta demasiado.

### 5.2 La solución: piensa en hoja de cálculo, no en fichas

> **Analogía.** Tienes 100.000 fichas de cartón, una por personaje, cada una con nombre, posición y vida. Para mover a todos tienes que coger ficha por ficha. **Alternativa:** una hoja de cálculo con una fila por personaje y una columna por dato. Para mover a todos, seleccionas la columna «posición X» entera y le sumas la velocidad de golpe. Una operación, no 100.000.

Eso es un **ECS** (*Entity Component System*). Sus tres palabras:

- **Entity** (entidad) — **el número de fila**. No es un objeto: es solo un identificador. Un enemigo, una bala y una nube son todos «una entidad».
- **Component** (componente) — **una columna**. Datos puros, sin comportamiento. `Position`, `Velocity`, `Vida`.
- **System** (sistema) — **una fórmula que se aplica a columnas enteras**. «A todas las posiciones, súmales su velocidad».

```python
@component
class Position:
    xyz: tuple[f32, 3]     # define una columna de 3 números por entidad

@component
class Vida:
    restante: f32 = 1.0    # con valor por defecto
```

**Por qué es tan bueno:** el estado vive en columnas, no en objetos. Eso permite operar sobre todo a la vez (rápido), y además —ventaja enorme para el futuro— **recargar el código sin perder los datos**, porque los datos nunca estuvieron dentro de las clases.

### 5.3 Arquetipos: por qué hay varias tablas

No todas las entidades tienen los mismos componentes. Una bala tiene posición y velocidad; un cartel solo posición.

> **Analogía.** Formularios en una oficina. En vez de un archivador gigante con huecos vacíos, los separas por tipo: «los que rellenaron nombre+dirección» en un cajón, «los que además pusieron teléfono» en otro. Cada cajón tiene todas sus casillas llenas.

Cada combinación de componentes es un **arquetipo**, y cada arquetipo tiene su propia **tabla** de columnas compactas. En el tutorial verás esto en acción:

```
mundo inicial: {'archetypes': 1, ...}    ← todas iguales
mundo final:   {'archetypes': 2, ...}    ← unas recibieron el tag `Agotada`
```

**Consecuencia importante:** añadir o quitar un componente **muda la entidad de tabla** (se copia su fila). Es barato si pasa de vez en cuando, caro si pasa cada frame para miles de entidades.

### 5.4 Query: la consulta guardada

Un **query** es «dame todas las entidades que tengan estos componentes».

> **Analogía.** Un filtro guardado en la hoja de cálculo. No copias los datos: te da una vista sobre las filas que cumplen la condición.

```python
q = world.query(Position, Velocity, write=(Position,))
for pos, vel in q:            # una vuelta por TABLA, no por entidad
    pos.xyz += vel.xyz * dt   # opera sobre columnas enteras
```

Lo que recibes (`pos`, `vel`) no son entidades: son **columnas completas**. Por eso una línea mueve a todas.

Parámetros útiles:

| Parámetro | Qué hace |
|---|---|
| `write=(Position,)` | Declara que vas a escribir. Sirve para planificar y para detectar cambios |
| `entities=True` | Te da también los identificadores de las entidades |
| `changed=(Position,)` | Solo entrega tablas donde algo cambió (optimización) |
| `with_tags=(Congelado,)` | Solo entidades que tengan ese tag |
| `without_tags=(Muerto,)` | Excluye las que lo tengan |

### 5.5 Tag: la marca sin datos

Un **tag** es un componente vacío. No guarda nada; solo marca.

> **Analogía.** Una pegatina de color en la carpeta. No añade información dentro, pero te deja separarlas de un vistazo.

```python
@tag
class Agotada: ...

world.add(entidad, Agotada())            # ahora se puede filtrar por ello
```

### 5.6 Las dos rutas: columnas vs una a una

El motor ofrece **dos maneras** de recorrer entidades, y elegir bien es la diferencia entre 1 ms y 5 ms.

**Ruta rápida (`world.query`)** — operas sobre columnas con numpy. Para todo lo que se pueda expresar como matemáticas masivas:
```python
for (pos,) in q:
    np.add(pos.xyz, paso, out=pos.xyz)
```

**Ruta fría (`world.iter`)** — cuando necesitas lógica con `if` por entidad (la IA de un jefe, por ejemplo). Te entrega **listas de Python** normales:
```python
for t in world.iter(Vida, write=(Vida,)):
    vidas = t.vida_restante        # lista Python: <clase en minúsculas>_<campo>
    for i in t.rows():
        if vidas[i] < 0.5:
            vidas[i] = 0.0
```

> **Por qué existen dos.** Medimos que la ruta fría cuesta ~200 ns por entidad. Con 5.000 entidades son 1 ms: aceptable. Con 100.000 serían 20 ms: imposible. La regla práctica: **lo masivo va por columnas, lo excepcional va una a una**.

### 5.7 Command buffer: cambios estructurales seguros

Crear o destruir entidades **mientras las estás recorriendo** es como reorganizar las sillas de una reunión mientras la gente se sienta: caos.

> **Analogía.** Durante la reunión apuntas las decisiones en una libreta. Al terminar, las ejecutas todas de golpe.

Esa libreta es el **command buffer**:

```python
@system(reads=(Vida,), records_commands=True)   # ← hay que declararlo
def segador(ctx):
    for entidades, vida in ctx.queries[0]:
        for e in entidades[vida.restante <= 0.0].tolist():
            ctx.commands.despawn(e)             # se anota, no se ejecuta
# el planificador lo aplica solo en un punto seguro
```

Si intentas hacer `world.despawn()` directamente durante una iteración, el motor te lo impide con un error claro (`EcsStructuralError`) que te dice que uses `commands()`.

---

## 6. Orquestación: el planificador

### 6.1 Read/write sets

Cada sistema **declara** qué componentes lee y cuáles escribe.

> **Analogía.** Una cocina donde cada cocinero anuncia qué ingredientes va a tocar. El jefe de cocina lee los anuncios y sabe al instante quiénes pueden trabajar a la vez (tocan cosas distintas) y quiénes deben esperar (uno usa lo que el otro prepara).

```python
@system(
    queries=[dict(comps=(Position, Velocity), write=(Position,))],
    reads=(Position, Velocity),
    writes=(Position,),
)
def mover(ctx): ...
```

### 6.2 Etapas

Con esas declaraciones el motor agrupa los sistemas en **etapas** (turnos). Dentro de una etapa nadie se pisa; entre etapas hay una barrera.

En el tutorial el resultado es:
```
(('gravedad', 'envejecer'), ('mover', 'marcar_agotadas'), ('rebotar',))
```
`gravedad` y `envejecer` van juntas porque tocan cosas distintas (velocidad y vida). `mover` espera porque necesita la velocidad que `gravedad` acaba de escribir.

**La propiedad clave:** ejecutar por etapas da exactamente el mismo resultado que ejecutar uno detrás de otro. Eso es lo que permitirá, en el futuro, repartirlos entre varios núcleos sin cambiar el comportamiento.

### 6.3 Ejecutores

Un **ejecutor** decide *cómo* se corren los sistemas de una etapa:

- **`SequentialExecutor`** — uno detrás de otro. Es **el contrato**: determinista y sobre el que se calculan todos los presupuestos. Es el que se usa por defecto.
- **`ThreadPoolExecutor`** — en paralelo. Experimental: en Python el paralelismo real es limitado, así que está para medirlo, no para confiar en él.

---

## 7. La unión: extracción y el Engine

### 7.1 Extracción

La simulación produce columnas de posiciones. La GPU necesita esas posiciones en su memoria. La **extracción** es el momento de copiarlas.

> **Analogía.** El camarero que lleva el pedido de la cocina a la mesa. No cocina ni come: solo transporta, y cuanto menos toque, mejor.

El truco de rendimiento: si el componente guarda `xyz: tuple[f32, 3]`, la columna en memoria **ya tiene exactamente la forma** que la GPU espera. La copia es directa, sin reorganizar nada.

### 7.2 El Engine

El **Engine** es quien junta todas las piezas: ventana, RHI, mundo, planificador y features de render.

> **Analogía.** El director de orquesta. No toca ningún instrumento; marca el orden y el tiempo.

---

## 8. Glosario rápido

| Término | Qué es | Para qué sirve |
|---|---|---|
| **Frame** | Una imagen del juego | La unidad de tiempo de todo el motor (16,6 ms a 60 fps) |
| **Frame loop** | El bucle que repite «simula y dibuja» | El corazón del motor |
| **dt** (delta time) | Segundos transcurridos desde el frame anterior | Que el movimiento sea igual en máquinas rápidas y lentas |
| **Paso fijo** | Usar siempre el mismo `dt` | Simulación determinista y reproducible |
| **Entity** | Un identificador numérico | Nombrar una cosa del mundo sin ser un objeto |
| **Component** | Una columna de datos | Guardar el estado de forma compacta |
| **System** | Una función sobre columnas | Toda la lógica del juego |
| **Tag** | Componente sin datos | Marcar y filtrar |
| **Arquetipo** | Grupo de entidades con los mismos componentes | Tener tablas densas, sin huecos |
| **Query** | Consulta guardada de entidades | Acceder a las columnas que te interesan |
| **Command buffer** | Lista de cambios pendientes | Crear/destruir sin romper una iteración |
| **Read/write set** | Declaración de qué toca un sistema | Que el planificador ordene los sistemas |
| **Etapa** | Grupo de sistemas sin conflictos | Base para el paralelismo futuro |
| **RHI** | Capa que abstrae la tarjeta gráfica | No depender de una marca concreta |
| **Draw call** | Orden de dibujo a la GPU | Cada una cuesta ~1,5 µs: hay que minimizarlas |
| **Instancing** | Dibujar N copias con una orden | 100.000 cubos con 1 draw call |
| **Shader** | Programa que corre en la GPU | Colocar vértices y pintar píxeles |
| **Buffer** | Bloque de datos en la GPU | Vértices, índices, posiciones, colores |
| **Pipeline** | Configuración completa de dibujo | Decirle a la GPU cómo trabajar |
| **Bind group** | Conjunto de recursos para el shader | Pasar cámara y parámetros |
| **Render pass** | Sesión de dibujo sobre un destino | Agrupar el trabajo de un lienzo |
| **Extracción** | Copiar del ECS a la GPU | Puente entre simulación y render |
| **Feature** | Módulo que extrae y dibuja algo | Organizar el render por piezas |
| **Hot path** | Código que corre cada frame | Donde cada microsegundo cuenta |
| **GC** | Recolector de basura de Python | Libera memoria; hay que controlarlo en el frame |
| **Headless** | Correr sin ventana ni GPU | Tests, servidores, medir CPU sin interferencias |
| **p50 / p99** | Mediana / percentil 99 | El p99 revela los tirones que la media esconde |

---

## 9. Flujo del código: un frame paso a paso

Todo ocurre en [`Engine.step()`](../src/engine/runtime/engine.py). Esto es exactamente lo que pasa 60 veces por segundo:

```
┌─ FRAME ────────────────────────────────────────────────────────────┐
│                                                                    │
│  1. poll_events()          ¿cerró la ventana? ¿la redimensionó?    │
│         ↓                                                          │
│  2. schedule.run()         SIMULACIÓN                              │
│         │                   · etapa 0: sistemas sin conflicto      │
│         │                   · barrera: aplicar sus commands        │
│         │                   · etapa 1: los siguientes              │
│         │                   · barrera: aplicar sus commands…       │
│         ↓                                                          │
│  3. gfx.begin_frame()      Pedir el lienzo a la GPU                │
│         │                   (si la ventana está minimizada → None, │
│         │                    se salta al paso 6)                   │
│         ↓                                                          │
│  4. feature.extract()      EXTRACCIÓN                              │
│         │                   · subir la cámara                      │
│         │                   · subir las columnas de posición       │
│         ↓                                                          │
│  5. render_pass + finish() DIBUJO                                  │
│         │                   · un draw_indexed con N instancias     │
│         │                   · submit + present                     │
│         ↓                                                          │
│  6. escalera de GC         Limpieza, solo si toca y hay margen     │
│                                                                    │
└────────────────────────────────────────────────────────────────────┘
```

Y el arranque, que ocurre una sola vez y **en este orden por una razón**:

```
ventana → GPU → mundo → registrar sistemas → calcular etapas
   → POBLAR LA ESCENA → congelar el GC → sincronizar reloj → correr
```

El punto crítico es que **la escena se puebla antes de congelar el GC**: congelar significa «lo que existe ahora es permanente, no lo revises más». Si se congelara con el mundo vacío, no serviría de nada.

### Dónde está cada cosa

| Si buscas… | Mira en |
|---|---|
| Cómo se define un componente | [`ecs/components.py`](../src/engine/ecs/components.py) |
| Cómo se guardan las columnas | [`ecs/storage.py`](../src/engine/ecs/storage.py) |
| Queries, spawn, commands | [`ecs/world.py`](../src/engine/ecs/world.py) |
| Cómo se calculan las etapas | [`jobs/schedule.py`](../src/engine/jobs/schedule.py) |
| Cómo se dibuja instanciado | [`render/instanced.py`](../src/engine/render/instanced.py) |
| El bucle del frame | [`runtime/engine.py`](../src/engine/runtime/engine.py) |
| Cómo se habla con la GPU | [`rhi/_wgpu.py`](../src/engine/rhi/_wgpu.py) |

---

## 10. Cómo usarlo

### Preparar el entorno (una vez)

```bash
uv sync --group dev
```

### Ver que funciona

```bash
uv run python examples/tutorial_particulas.py
```

Otras demos:

```bash
uv run python examples/ecs_cubes.py 100000
```

Variantes útiles: `--headless` (sin ventana, para medir solo CPU), `--dev` (modo con validaciones), `--threads` (ejecutor paralelo).

### Comprobar que no rompiste nada

```bash
.\scripts\check.ps1 -Hardware
```

Corre el linter, los 149 tests (incluidos los de GPU real) y una prueba del build experimental de Python sin GIL.

---

## 11. Ejemplo comentado: tu primera simulación

El archivo [`examples/tutorial_particulas.py`](../examples/tutorial_particulas.py) es un programa completo y funcionando. Aquí está su esqueleto explicado; ábrelo para ver la versión íntegra.

### Paso 1 — Define los datos

```python
from engine.ecs import component, f32, tag

@component
class Transform:
    xyz: tuple[f32, 3]      # el nombre `xyz` es lo que busca el renderer

@component
class Vida:
    restante: f32 = 1.0

@tag
class Agotada: ...
```

### Paso 2 — Escribe los sistemas

Un sistema recibe un `ctx` con todo lo que necesita: `ctx.world`, `ctx.dt`, `ctx.frame`, `ctx.queries` y `ctx.commands`.

```python
from engine.ecs import system
import numpy as np

@system(
    queries=[dict(comps=(Transform, Velocity), write=(Transform,))],
    reads=(Transform, Velocity),
    writes=(Transform,),
)
def mover(ctx):
    for tr, vel in ctx.queries[0]:          # una vuelta por tabla
        paso = _buffer(len(tr.xyz))         # memoria reutilizada, no nueva
        np.multiply(vel.xyz, ctx.dt, out=paso)
        np.add(tr.xyz, paso, out=tr.xyz)    # out= evita crear arrays temporales
```

> **Detalle que importa:** `out=` le dice a numpy «escribe aquí» en vez de «crea un array nuevo». Con 30.000 entidades, un array nuevo por frame son 360 KB de basura 60 veces por segundo. Es la diferencia entre un motor y un juguete.

### Paso 3 — Puebla la escena

```python
def poblar(mundo):
    rng = np.random.default_rng(7)
    mundo.spawn_batch(                      # crea 30.000 de golpe, vectorizado
        30_000,
        Transform(xyz=rng.uniform(-40, 40, (30_000, 3)).astype(np.float32)),
        Vida(restante=1.0),                 # un escalar se replica a todas
    )
```

`spawn_batch` acepta **un array** (un valor distinto por entidad) o **un escalar** (el mismo para todas).

### Paso 4 — Monta el motor y corre

```python
from engine.runtime import Engine
from engine.render import InstancedMeshFeature, cube_mesh

engine = Engine(EngineConfig(app_name="mi-juego"), window_config=WindowConfig())

engine.add_system(gravedad)                 # el ORDEN de registro importa
engine.add_system(mover)
engine.add_system(marcar_agotadas)

feature = InstancedMeshFeature(engine.gfx, cube_mesh(), Transform)
engine.add_feature(feature)

engine.start(scene=poblar)                  # ordena todo el arranque

for _ in range(240):
    feature.set_camera(mi_matriz_de_camara())
    engine.step(1 / 60)                     # paso fijo = determinista
engine.close()
```

Si no necesitas controlar el bucle a mano, `engine.run()` lo hace por ti hasta que cierres la ventana.

### Qué imprime

```
etapas del planificador: (('gravedad', 'envejecer'), ('mover', 'marcar_agotadas'), ('rebotar',))
mundo inicial: {'entities': 30000, 'archetypes': 1, ...}
último frame: sim 1.61 ms · extract 0.00 ms · render 0.00 ms
mundo final: {'entities': 30000, 'archetypes': 2, ...}
```

Fíjate en el paso de **1 arquetipo a 2**: las partículas que se quedaron sin vida recibieron el tag `Agotada` y el motor las mudó a su propia tabla.

---

## 12. Errores comunes y qué significan

| Mensaje | Qué pasó | Solución |
|---|---|---|
| `EcsStructuralError: cambio estructural durante una iteración` | Llamaste a `spawn`/`despawn`/`add` mientras recorrías un query | Usa `ctx.commands` |
| `ScheduleError: … no lo declara en writes=` | Tu query escribe algo que el sistema no anunció | Añade el componente a `writes=` |
| `ScheduleError: un query usa componentes no declarados` | Tu query lee algo fuera de `reads=`/`writes=` | Complétalos |
| `EcsValidationError: … sin declararlo` (solo en modo dev) | Usaste `world.get()`/`world.iter()` sobre algo no declarado | Declara el componente o usa el modo perf |
| `EcsValidationError: add de componente ya presente` | La entidad ya tenía ese componente | Escribe los campos con `world.get()` en vez de `add` |
| `EntityNotAlive` | Operaste sobre una entidad ya destruida | Comprueba con `world.alive(e)` |
| `ScheduleError: add(...) después de build()` | Registraste un sistema una vez ya arrancado | Registra todos antes de `start()` |

---

## 13. Reglas de oro para escribir código de juego

1. **Lo masivo, por columnas.** Si puedes expresarlo como una operación de numpy sobre toda la columna, hazlo así.
2. **Reutiliza memoria.** `out=` en numpy y buffers preasignados. Nada de crear arrays por frame.
3. **Declara la verdad.** Los `reads=`/`writes=` no son burocracia: de ellos sale el orden de ejecución.
4. **Los cambios estructurales, por command buffer.** Siempre.
5. **Paso fijo para la simulación**, reloj real solo para la cámara y los efectos.
6. **Mide, no supongas.** Todo número de este proyecto salió de un benchmark; los tuyos también deberían.

---

## 14. Dónde seguir leyendo

- [Constitución](00-CONSTITUCION.md) — las reglas que gobiernan el proyecto y por qué existen.
- [Arquitectura](01-ARQUITECTURA.md) — el mapa completo de capas y módulos.
- [Roadmap](02-ROADMAP.md) — qué viene después.
- Diseños detallados: [RHI](design/rhi-v1.md), [ECS](design/ecs-v1.md), [frame y scheduler](design/frame-v1.md).
- Informes con todos los números medidos: [Fase 1](fase1-informe.md), [2](fase2-informe.md), [3](fase3-informe.md), [4](fase4-informe.md).
