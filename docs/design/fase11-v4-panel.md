# Panel de jueces — Fase 11 v4

**Fecha:** 2026-08-08 · **Diseño juzgado:** [fase11-v4.md](fase11-v4.md) ·
**Seis jueces**, cada uno con obligación de ejecutar código.

---

## Veredicto

**El diseño se rechaza. Diez bloqueantes.** El primero es el mismo defecto
estructural que el [panel de la v1](fase11-v1-panel.md) encontró en su B2, y que
yo creía corregido: **dos afirmaciones del pliego que no pueden ser ciertas a la
vez**.

Pero el panel también **salvó dos subsistemas** que el diseño daba por
arriesgados, y **corrigió tres números míos que estaban mal**. El saldo no es
«todo mal»: es que el diseño acertó en lo que temía y falló en lo que no miraba.

---

## Los bloqueantes

### B1 — C1 se mide donde el transform no existe

`CLAUDE.md` ordena medir CPU siempre `--headless`. Y en headless, verificado en
`src/engine/runtime/engine.py`:

```
:197    self.gfx = None
:463    if self.gfx is not None:        ← todo el extract cuelga de aquí
        extract_ms = 0.0 · written = 0
```

**El transform completo cuesta exactamente 0,0 ms y 0 bytes en la configuración
donde C1 se juzga.** Toda la tabla de §5 —los 640 KB por frame, los 37 MiB/s,
los 73 µs de `write_buffer`— vive en el camino que headless excluye.

Y la salida no existe: medirlo con ventana rompe `CLAUDE.md` y choca con la
enmienda §4.4 de la Constitución (la misma simulación cuesta 1,07 ms headless y
~4,5 ms con la GPU dibujando), con lo que C1 fallaría por construcción.

**C1 y §5 no pueden ser ciertos a la vez.** Es el B2 de la v1 reencarnado.

### B2 — El orden de recorte no rescata nada

El orden declarado es U7 → U6 → U5 → U4 → U3. **Ninguna de esas unidades corre
en el banco headless de 5.000 agentes con el que se juzga C1** — el único
criterio que §7 admite que puede fallar.

Recortar en el orden declarado **no baja C1 ni un microsegundo**. El mecanismo
de recorte está desacoplado del riesgo que dice mitigar.

Y hay un segundo defecto encima: la unidad marcada como «más barata de recortar»
(U4, escenas) es **la que exige tocar el asignador de entidades y el contrato de
generaciones**. Si la fase llega viva hasta ahí, se encuentra el trabajo duro con
el presupuesto gastado. **Hay que reordenar por coste real, no por valor
percibido.**

### B3 — Son dieciocho subsistemas, no diecisiete

C14 exige **dibujo indirecto**. La RHI no lo tiene:

```
AttributeError: 'WgpuRenderPass' object has no attribute 'draw_indirect'
```

Métodos reales de `RenderPass`: `draw`, `draw_indexed`, `end`, `set_bind_group`,
`set_index_buffer`, `set_pipeline`, `set_vertex_buffer`. Y está **declarado como
no-objetivo** en `docs/design/rhi-v1.md:11` y pospuesto «hasta el render graph»
en `docs/fase2-informe.md:75`. **Ese aplazamiento nunca se levantó y la v4 lo da
por hecho.**

Además arrastra una decisión que nadie ha tomado: con dibujo indirecto,
`RhiFrameStats.instances` deja de ser calculable sin readback — o se redefine, o
se convierte en **mentira silenciosa**.

### B4 — El subsistema 23 no es un subsistema, es una fase

Verificado: `src/engine/assets/gltf.py` **no lee `nodes` ni `scenes`**; `skins` y
`animations` aparecen solo en `_warn_unsupported`. No hay `JOINTS_0`,
`WEIGHTS_0` ni `inverseBindMatrices` en todo `src/`. Y el sistema de assets es
**1:1 fuente→cocinado con dos tipos** (`_SUFIJO_COCINADO = {"mesh", "texture"}`);
un `.glb` con malla + esqueleto + N clips exige una relación **1:N que no
existe**.

**Y el riesgo que yo declaré estaba mal atribuido.** Escribí que el precedente de
la Fase 5b era el coste de re-cocinar. Medido por el juez: re-cocinar **todo el
parque cuesta ~5 ms**. Lo que partió aquella fase fue subir la versión sin
meterla en la clave del cocinado —3 de 3 arranques rotos, permanente— y **esa
herida ya está cerrada** (`server.py:415-426`, `formats.py:34`).

El riesgo real es el importador, y mi mitigación («el layout se decide antes de
U3») resuelve el 20 % del problema.

**Defecto vivo hoy, de propina:** `VERTEX_FLOATS` existe en cuatro espacios de
nombres **sin una sola aserción que los ligue**. Demostrado ejecutando: subirlo a
16 a medias tumba **15 de 50 tests** sin que nada avise.

### B5 — C15 falla hoy, por 25×, y no por lo que yo temía

Cien ciclos de poblar 5.000 entidades y vaciar, ECS puro sin GPU:

| Camino | RSS ciclo 1 → 100 | Crecimiento | Puerta |
|---|---|---|---|
| `spawn_batch` | 29,77 → **67,04 MiB** | **+125,15 %** | 5 % → **falla 25×** |
| `spawn` escalar | 29,68 → 30,36 MiB | +2,30 % | pasa |

Causa exacta, declarada en el propio código (`src/engine/ecs/entity.py:49-55`):
«**la free-list se ignora a propósito**». `spawn_batch` **nunca recicla**, y es
justo el camino que usa una escena.

El contraste escalar/batch aísla la causa: no son las texturas de la Fase 5c —mi
diseño advertía de eso— sino el asignador. **La fuga del ECS sola ya incumple la
puerta 25 veces.**

Y el `World` **no tiene `clear`, `unload` ni `reset`**: vaciar exige meter la
mano en privados.

### B6 — C18 falla hoy con la pausa obvia

60 frames con `dt = 0`, 1.000 entidades:

```
columna Pos.x: datos iguales = True
checksum: 3256d83744d33231 → 9252b3d45d9b0f42     BIT-IDÉNTICO: False
versiones: {'Pos': 2} → {'Pos': 62}
```

**Los datos no se movieron ni un bit y el checksum sí**, porque `write=`
incrementa la versión **al entregar la tabla** (`world.py:196-198`) y las
versiones **viajan en el checksum** (`serial/formato.py:75`).

«Pausa = dt 0» **no puede** cumplir C18 con el oráculo que el proyecto declaró
canónico. La pausa exige **no ejecutar** los sistemas de simulación, o sea partir
el `Schedule`: refactorización del bucle de frame, no una línea.

Y un problema fino que C18 **no cubre**: en pausa, `frame_index` o avanza —y el
troceado sale en otra fase, divergencia conductual que el checksum no caza— o se
congela, y entonces `save_game` guarda un contador que no corresponde al tiempo
jugado. **Nadie ha decidido cuál.**

### B7 — La cláusula de sustitución de C8 hace indefinible a U1

C8 dice: «si C7 dice que `nearest` no es la partida dominante, este criterio se
cambia por el de la que sí lo sea».

Un criterio que, tras medir, **se sustituye por otro que la propia medición
elige**, no es falsable: es una redefinición *post hoc*. Y vive en **U1, la
unidad declarada no recortable**. O sea: **el contenido real de la única unidad
intocable es desconocido en tiempo de diseño.**

### B8 — Tres errores de aritmética, y un recorte que no existe

| Lo que escribí en §5 | Lo correcto |
|---|---|
| 32 B por instancia, 2,7× | **40 B, 3,33×** (12 + 16 + 12) |
| 640 KB/frame a 20.000 | **781,2 KB** |
| «escala uniforme → 28 B» | **32 B** |
| «cuaternión en dos floats → 24 B» | **32 B**; los 24 exigen los dos recortes a la vez |

Y el recorte de dos floats **no es representable**: un cuaternión unitario tiene
3 grados de libertad y dos floats cubren 2. Medido sobre 20.000 rotaciones:
**error angular p50 51,44°, máximo 179,29°**. C9 lo falsaría por construcción.

La alternativa con número: *smallest-three* cuantizado en un `u32` — **4 B**,
error p50 **0,0849°**. La mitad de bytes que mi propuesta rota.

### B9 — §7 promete sin condición lo que §3 declara recortable

«Cosas que giran, personajes que se animan, **partículas**, **escenas que se
cargan**, **sonido que se aleja** y **un mando que responde**».

**Cinco de esas seis viven en U3, U4 y U5, que el propio documento declara
diferibles.** Es la contradicción más limpia del pliego.

### B10 — El diseño perdió la cuenta de sus propios criterios

Dice «**Dieciocho**. Todos falsables… **ninguno depende de otro**». Hay
**veintidós**, y la independencia se contradice dos veces en la misma sección:
C7 «es requisito de C8» y C10 «sigue cumpliendo C1».

---

## Criterios defectuosos, uno a uno

Además de los bloqueantes:

| Criterio | Defecto |
|---|---|
| **C3** | **Ya está obtenido antes de abrir la fase** (desviación 0,0 entre 1, 2, 4 y 8 hilos, medido en S19b). Un criterio ya cumplido no es una puerta |
| **C4** | Su «sabotaje» es el criterio reenunciado, no una mutación que deba fallar |
| **C5** | Exige «una máquina sin toolchain» y el proyecto declara **una sola** máquina de referencia. Inejecutable como está escrito |
| **C6** | **Sin umbral y sin sabotaje**: «reproducible» no está definido. No puede fallar |
| **C7** | Declara no tener puerta. Nada comprueba que las partidas **sumen** el total. Arreglo mínimo: exigir cierre de la suma dentro de X % y un sabotaje que infle una partida |
| **C9** | Bien construido, pero su oráculo lee un render target y la revisión de la Fase 10 confirmó que `read_texture_region` devuelve píxeles de otra columna cerca del borde. Con tolerancia de 1 px, **C9 mediría ese defecto** |
| **C12** | **`dt` no está fijado**: a 1/60 Euler explícito da ≈1,67 % y suspende; a 1/240 da ≈0,42 % y aprueba. Manipulable por el paso de tiempo. Y «el integrador declarado» no está declarado en ninguna parte |
| **C13** | Umbral 10⁻⁴ en **unidades absolutas** sin acotar dónde está la malla: en el origen aprueba siempre. Debe ser relativo a la caja envolvente. Y el sabotaje del orden de huesos **no separa** si el esqueleto de prueba es simétrico o de un hueso — el defecto que la Fase 10 encontró cuatro veces |
| **C14** | «Coste por partícula publicado» **sin umbral**. Y U3 mete dos cargas nuevas de GPU **sin ningún criterio de presupuesto de GPU**, porque C1 es headless. No es un criterio defectuoso: es **un criterio que falta** |
| **C15** | **Su sabotaje está refutado por su propia cita**: el texto recuerda que `destroy` devuelve 0,0 MiB al proceso, o sea que no liberar texturas **no reproduce** crecimiento de RSS. Enuncia un umbral que él mismo declara inválido |
| **C16** | Con doble de mando **no se ejerce una sola línea de gamepad real**. Y el gamepad en glfw es **sondeo obligatorio** (el único callback es conexión/desconexión), lo que choca con la tesis de `input.py`: «`just_pressed` es inimplementable sondeando». El caso sub-frame no es cumplible; hay que declarar el dominio |
| **C17** | Umbral **sin dominio**: «una década» no dice desde dónde, y `1/d` diverge en d→0 sin distancia de referencia. Y **colisiona con un criterio ya entregado**: el ≤0,5 dB de potencia constante de la Fase 10 deja de cumplirse por diseño con `1/d²` |
| **C20** | Dos líneas base con **denominador distinto** (18/296 contra 6/379): ¿cuenta bruta o tasa? 6,1 % contra 1,6 %. Sin dispersión ni repeticiones |
| **C22** | «La escala máxima es un resultado, no un aprobado» — correcto, y por eso **no puede fallar**. Cuéntese como medición; entonces son 21 criterios |

---

## Lo que el panel salvó y lo que corrigió

**El backbuffer SÍ se puede leer.** El riesgo que declaré no se materializa:
configurar la superficie con `COPY_SRC` y leer **entre el submit y el present**.
Demostrado por color, no por «no lanzó»: un clear a (0,25 · 0,5 · 0,75) leído da
BGRA (225, 187, 137, 255), la codificación sRGB exacta.

Con tres restricciones duras que el diseño debe escribir:

1. **Leer después del `present()` panica en Rust y mata el intérprete** — no es
   defendible con `try/except`; la RHI tiene que imponer el punto de lectura.
2. **Leer antes del submit devuelve ceros en silencio** — el modo de fallo peor:
   un test de tonemap que lea pronto **compara negro contra negro y pasa**.
3. Los píxeles vienen en **BGRA** y **ya codificados en sRGB**. Un test sobre
   grises pasaría por accidente con el orden invertido.

Coste: 3,65 ms una región de 64×64, 8,90 ms el frame entero. Instrumento de
test, no de frame.

**C14 es alcanzable**, y el plan B que yo insinuaba **no lo es**. Verificado por
píxeles (74.240 verdes al 100 % de vivas, 0 al 0 %) con cero readback. Y medido:

| Vivas | Indirecto | Coste fijo | Cociente |
|---|---|---|---|
| 100.000 | 1,338 ms | 0,982 | 0,73 |
| 10.000 | 0,177 | 0,818 | **4,62×** |
| 1.000 | 0,081 | 0,837 | **10,35×** |

**C1 sobrevive al transform con holgura — si se mide donde se ve.** Con la física
nativa el margen es de **1,1352 ms**, y el transform en **tres streams** consume
el 3–5 % de él (+0,032 a +0,052 ms), contra el 12–17 % si se entrelaza.

**Y el hallazgo que reordena §5: yo vigilaba la variable equivocada.** Los bytes
cuestan 0,018 ms; **el entrelazado en numpy cuesta 0,114 ms**. Cambiar de un
stream a tres ahorra **4–6× más que cualquiera de mis recortes**, y es gratis:
`GEOMETRY_LAYOUTS` ya declara dos streams por instancia.

También descartó con número la opción que parecía mejor —una columna ya
entrelazada en el ECS, +0,0093 ms—: deja la posición como vista *strided* y **la
física paga 8,06×**.

**Y una corrección a mi encargo**: le dije al juez que el subsistema 27
contradecía el ADR-0007. **Falso.** La frase «sería inventar física» está en
`src/engine/audio/mixer.py:58`, no en el ADR, y es **condicional** — «sin
criterio que la mida». C17 *es* ese criterio: satisface la condición en vez de
contradecirla.

---

## El tamaño, contra el historial

| Fase | Piezas | ¿Cerró su alcance? |
|---|---|---|
| 5 | assets | **No** — se partió en 5a, 5b y 5c |
| 6 | slice de IA | **No** — hubo que abrir la 6b |
| 7 | física | **3 de 8 criterios caídos** |
| 9 | texto y overlay | ✅, pero **6 de 10 criterios rehechos** tras la revisión |
| **10** | **11 subsistemas** | **✅ sin diferir ninguno** |
| **11 v4** | **17 (18 con el indirecto)** | — |

**Hay una sola muestra de fase grande entregada intacta**, y es la inmediatamente
anterior, tras nueve fases de aprender. Todo lo que antes pasó de ~5 piezas se
partió o cerró con criterios caídos.

Y el ratio real no es «1,5×»: **17/11 = 1,55 en subsistemas y 22/13 = 1,69 en
criterios**.

**Sobre la tesis.** «Nada puede girar» es verdad y está verificada. Pero explica
**4 de los 17** subsistemas (21, 22, 23, 24). No explica U1 —y de hecho la
contradice: la tesis dice «la razón no es el rendimiento» mientras U1 son cinco
subsistemas de rendimiento **declarados no recortables**—. Ni 25, 26, 27, 28, 29,
30, 31, 32. **Alrededor de trece subsistemas, la tesis es pegamento.**

Y el roadmap titula la fase con la tesis *anterior*: «La simulación cabe en el
presupuesto». **Dos tesis mutuamente excluyentes para la misma fase.**

---

## Lo que el panel recomienda

1. **Arreglar B1 antes que nada.** O C1 se mide por un camino que ejerza el
   `extract` (un headless que sí escriba buffers, o un criterio de extracción
   aparte con su propia puerta), o §5 se cae. Como están, se anulan.
2. **Reordenar el recorte por coste real.** Y aceptar que si el recorte no toca
   C1, el recorte no es una mitigación de C1.
3. **Declarar el dibujo indirecto como subsistema.** Son 18.
4. **Partir el 23**: importador de esqueletos y clips (con su tercer tipo de
   asset y la relación 1:N) por un lado, skinning con bump de layout por otro. Y
   la aserción que ligue los cuatro `VERTEX_FLOATS` **es prerrequisito barato y
   no listado**.
5. **C15 y C18 no se arreglan con umbrales**: exigen trabajo de ECS
   (`alloc_reusable_block` o `World.clear`) y de `Schedule` (partición sim/UI)
   que el diseño no lista.
6. **Quitar la cláusula de sustitución de C8**, dar puerta a C7, fijar `dt` en
   C12, hacer relativo el umbral de C13, poner umbral a C14, declarar el dominio
   de C16 y C17, y elegir denominador en C20.
7. **Reescribir §7** en condicional: promete alcance recortable como si no lo
   fuera.
8. **Y sobre el tamaño: el historial dice que 17 no aterriza.** La única
   evidencia de fase grande entregada es de 11 piezas. Recortar a ese orden de
   magnitud es lo que la evidencia sostiene; mantener 18 es una decisión del
   director contra la evidencia, y debería declararse como tal.
