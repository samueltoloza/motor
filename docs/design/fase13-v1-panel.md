# Panel de la Fase 13 — acta sobre el diseño v1

**El diseño v1 no es implementable tal cual.** Los siete jueces coinciden en el
veredicto —«necesita enmiendas»— pero el agregado es peor que cualquiera de ellos
por separado: **23 bloqueantes sobre 53 hallazgos**, y **seis de los ocho
criterios de salida no arbitran**. Un diseño con seis criterios que no separan no
verifica la fase: la aprueba.

| | |
|---|---|
| Jueces | 7 (falsabilidad, presupuesto, escala, arquitectura, identidad, determinismo, alcance) |
| Hallazgos | **53** — 23 bloqueantes, 17 graves, 9 medios, 4 leves |
| Con número ejecutado | **50 de 53** |
| Hipótesis declaradas | 3 (ARQ-4, ARQ-7, DET-6) |
| Bloqueantes sometidos a refutación | **7 de 23** — ver §3 |
| Bloqueantes refutados | **0** |

## 1. Lo que el panel destruyó, en una frase por pieza

- **Seis criterios de ocho no arbitran**: C1, C3, C4, C5, C6 y C8. Los aprueba su
  propio sabotaje declarado, o su premisa es falsa en toda escena existente.
- **El muro de escala está mal identificado por un factor de 10–14×**: no es el
  interés, es el envío, que no está contado en ninguna partida.
- **La simulación SÍ es caótica**, al contrario de lo que el diseño hereda.
- **La simulación depende del orden de fila**, y el ECS borra con swap-remove.
- **El estado que el servidor replicaría no es la partida**: el scratch de módulo
  queda fuera de `snapshot()` y hace divergir 112 de 400 agentes.
- **Un proceso no puede hostear dos `World`**, lo que el subsistema 50 exige.

---

## 2. Bloqueantes que pasaron por refutación y sobrevivieron

La refutación la ejecuté yo (§3 dice por qué). Sesgo declarado: **refutado si hay
duda**. Ninguno cayó.

### C8 es inimplementable — ARQ-1 · FAL-5 · RED-1

**Tres áreas independientes, el mismo defecto.** C8 declara como sabotaje «un
`import socket` en `engine.net` fuera de la frontera», y el §8 del propio diseño
obliga a que el transporte viva en el IOThread con `asyncio`. Ejecutado por mí:

```
socket en sys.modules tras importar asyncio: True
socket ya cargado hoy por engine.assets:     True
control — ecs/spatial/serial arrastran socket: False
```

No existe lista de prohibidos que separe: **sin `socket` en la lista, el sabotaje
pasa; con `socket`, el camino correcto falla.** Y ya pasa hoy en el repositorio,
vía `src/engine/assets/iothread.py`. El control descarta que sea una fuga
general: `engine.ecs`, `engine.spatial` y `engine.serial` no lo arrastran.

**No refutado.** Es el hallazgo B8 de la Fase 12 repitiéndose: una frontera que se
declara y no existe.

### La simulación sí es caótica — DET-1

El diseño hereda del panel de la Fase 12 que 1 ULP da «error constante de 7,63 µm
que nunca supera 1 cm en 300 frames», y de ahí sale el párrafo de que la
evidencia apunta a favor del lockstep. Reproducido por mí con el arnés del juez,
misma máquina, cambiando **solo** la física:

| configuración | divergencia máxima, 1 ULP, 300 ticks a 20 Hz |
|---|---|
| **con `colisionar`** (lo que la colonia mete por omisión) | **74,79 m** · 218 de 300 ticks > 1 m |
| **sin física** | **4,96e−05 m** · 0 de 300 ticks > 1 cm |

**No refutado, y con la atribución cerrada.** Los 49,6 µm sin física son del mismo
orden que los 7,63 µm heredados: **las dos medidas no se contradicen — la vieja se
tomó sin el sistema que amplifica y se heredó como si cubriera la escena
entera.** El juez midió además el ritmo: **1,048× por tick**, 1 ULP → 1 m en 82
ticks.

**Esto refuerza la decisión del diseño**, no la debilita. Lo que hay que borrar de
la v2 es el remordimiento del §3 y la fila del expediente §1.

### La simulación depende del orden de fila — DET-3

`asignar_objetivos` y `recolectar` desempatan con `np.unique(..., return_index=True)`,
que premia al índice de fila más bajo; y `World._remove_from_table`
([world.py:564](../../src/engine/ecs/world.py:564)) borra con swap-remove, así que
**cada despawn permuta filas**. Reproducido por mí:

```
divergencia por agente, m:  max 4.547130e+01  media 2.294983e+00  p99 2.016877e+01
agentes que difieren: 1887 de 2000   con > 1 m: 781
almacenado A=126.0  B=141.0   recolecciones A=6006  B=6027
```

**Intento de refutación:** que la permutación no fuera sana — que estuviera
cambiando la escena y no solo el orden. Leído el reproductor: coloca **los mismos
agentes físicos** (`POS0[perm]`, `FAT0[perm]`) en distinto orden de fila y deshace
la permutación antes de comparar. La escena es idéntica. **El intento falla y el
hallazgo sobrevive.** El juez añade que persiste con `--sin-fisica` (43,11 m) y
con `--sin-fisica --sin-ia` (46,47 m): no son los sospechosos, es el desempate por
fila.

### C1 no arbitra — FAL-1 · IDE-1 · DET-4

**Tres áreas independientes otra vez.** C1 pide «0 colisiones» y declara como
sabotaje «usar el entero de entidad del ECS como identidad de red». Verificado por
mí en el código: `src/engine/ecs/entity.py` documenta

> «Free-list con generaciones saturantes (jamás ABA: el slot que agota su
> generación se retira en lugar de reciclarse).»

**El sabotaje no puede colisionar por construcción**, así que da exactamente el
umbral que el criterio exige. Los tres jueces lo ejecutaron y coinciden en 0
colisiones; discrepan en la segunda mitad (FAL-1 mide 0 irresolubles, IDE-1 mide
60.000), y esa discrepancia es en sí un dato: **«irresoluble» no está definido de
forma que el camino correcto no la cumpla también.**

DET-4 añade la puntilla desde otro ángulo: dos corridas con **identidades
idénticas** —lo comprueba con un `assert`— y estado divergiendo **13,78 m**. C1 da
PASA a las dos.

**No refutado.**

---

## 3. Lo que el panel NO cubrió, dicho

**La fase de refutación del panel no llegó a correr.** Los siete jueces
terminaron; los tres refutadores y el sintetizador murieron con
`You've hit your session limit`. De 11 agentes, 7 completaron y 4 fallaron.

Consecuencia, declarada en vez de disimulada:

- **7 de los 23 bloqueantes pasaron por refutación** (los cuatro grupos del §2,
  que cubren ARQ-1, FAL-5, RED-1, DET-1, DET-3, FAL-1, IDE-1, DET-4).
- **Los 16 restantes están confirmados por su juez y sin refutar.** Se les aplica
  el peso que eso merece: son hallazgos con número ejecutado, no veredictos
  firmes. La v2 los trata como ciertos **salvo** los que la propia v2 pueda
  cerrar midiendo.
- Elegí para refutar los que, de ser falsos, más cambiarían el diseño: el que
  contradice un hecho documentado (DET-1), el más profundo (DET-3), y los dos que
  tres áreas encontraron por separado (C8 y C1). **Un recorte silencioso se lee
  como cobertura completa**, así que aquí está el recorte.

Tampoco se cubrió: el subsistema 49 (predicción) y el 50 (streaming) solo se
juzgaron de refilón, porque el diseño ya los pone en la unidad de recorte.

---

## 4. Los 16 bloqueantes sin refutar, por área

### Escala — el muro está en otro sitio

| id | hallazgo | número |
|---|---|---|
| **ESC-1** | **El radio de interés no está declarado en ninguna parte**, y es el parámetro que decide C4 y el techo de C7 | El coste por cliente se multiplica por **13** entre radio 3 y radio 96. Los 45,6 µs heredados solo se reproducen a radio ~6, o sea un cliente que ve **40 de 20.000** entidades (0,2 % del mundo) |
| **ESC-2** | La extrapolación **es lineal de verdad**, pero la constante es **1,8–4,6× optimista** | 1.000 clientes no son 29–46 ms: son **81–233 ms** solo de interés. Nada rompe la linealidad antes — memoria 0,17→10,51 MB, lineal |
| **ESC-3** | El interés **sí es vectorizable**, contra lo que dice el §6 — y aun así no cabe | Vectorizar compra 1,0–1,6×, y por debajo de ~100 clientes es **peor**. El techo real no es ninguno de los dos de la Constitución: es una cota en **pares cliente-entidad por tick**, ~2,5·10⁵ dentro de 50 ms |
| **RED-2** | **El envío no está contado en ninguna partida**, y es la más cara | — |
| **RED-3** | El muro está mal identificado **por 10–14×**: no es el interés, es el envío | — |

El §6 del diseño se equivoca dos veces sobre el mismo párrafo: dice que al interés
le aplica el techo viejo de ~5.000 por ser bucle de Python (falso: es
vectorizable) y sitúa el muro en el interés (falso: es el envío).

### Presupuesto — mi solución al problema térmico lo empeora

| id | hallazgo | número |
|---|---|---|
| **PRE-1** | **C4 en fracción de `tick − sim` es MÁS inestable que el absoluto en ms que el §2 rechaza** | El denominador es `50 − ruido`, así que la deriva se amplifica en vez de cancelarse. Medido pareado: cv **10,6–11,5 %** contra 5,8–6,3 % del absoluto — **1,83× peor**, en las dos corridas, con acuerdo del 7 % con la predicción algebraica |
| **PRE-2** | El umbral del 35 % cae **dentro de la banda donde decide la temperatura**, y el §2 se contradice | Banda de indecisión **[6,604 ; 9,426] ms**, ancho 2,822. El numerador que el propio diseño espera cae dentro |
| **PRE-3** | **El margen 2,56× del §1 no se reproduce**: medido pareado da **1,15–1,25×** | Y en 1 de 4 corridas el **suelo de plataforma supera a `sim`** (28,23 contra 23,07 ms): el arnés dice que su propio ruido es mayor que la señal |

**Esta es la crítica que más me toca.** El §2 del diseño identificó bien el
problema —la deriva térmica supera al subsistema— y propuso una solución que lo
empeora en 1,83×. FAL-4 llega a lo mismo desde falsabilidad, con el caso concreto:
mismo numerador al 0,06 %, veredicto **0,241 contra 0,286**.

### Identidad y estado — el hallazgo más grave de la fase

| id | hallazgo | número |
|---|---|---|
| **IDE-2** | **El estado que el servidor replica no es la partida.** Con ECS bit a bit idéntico, un cliente con scratch de módulo fresco diverge en 60 frames | sabotaje **0,700023 m** máx, 112 de 400 agentes > 1 cm · **control con scratch restaurado: 0,000000 m**, 400/400 idénticos |
| **IDE-3** | **Un proceso no puede hostear dos `World`**: el scratch es de módulo y los mundos se pisan | **10,849192 m** de divergencia máxima, 346 de 400 agentes afectados por el mero hecho de que exista otro mundo |

IDE-2 trae **control ejecutado** —restaurar el scratch lleva la divergencia a cero
exacto— y descarta el confundidor obvio (el contador de frames). Es metodología
correcta y por eso pesa aunque no pasara por refutador.

IDE-3 mata el subsistema **50 (streaming de zona)** por construcción, y el diseño
no lo menciona ni en subsistemas, ni en riesgos, ni en lo que queda fuera.

### Arquitectura

| id | hallazgo | número |
|---|---|---|
| **ARQ-2** | Añadir `_CHECK_NET` **no cierra B8**: el mecanismo sigue siendo por nombre | Hoy deja **9 de 21** paquetes sin comprobación |
| **ARQ-3** | El patrón de `engine.assets` **no sirve para red**: es pull puro | El poll a 20 Hz añade **25 ms p50** sobre un suelo de 0,02 ms |

### Falsabilidad — los criterios restantes

| id | criterio | por qué no arbitra |
|---|---|---|
| **FAL-2** | **C3** | La premisa «≤10 % cambiando» es falsa en la única escena que existe: cambia el **71,7 %** y el delta pesa el **93,1 %**. Ni a favor ni en contra |
| **FAL-3** | **C6** | El umbral «≤3 ticks» lo concede la estadística: con 5 % iid, la probabilidad de una racha >3 en 300 ticks es **0,002**. El sabotaje pasa el **99,8 %** de las veces. Y «vuelve a 0» es inalcanzable: a 100 ms el cliente va 2 ticks por detrás y los agentes se mueven **0,294 m/tick** |
| **FAL-4** | **C4** | Ver PRE-1 |

Yo marqué C3 como probablemente inservible al escribir el diseño. El panel no solo
lo confirma: da el número que faltaba y **propone un criterio flojo y honesto que
sí arbitra** (umbral sobre el 93,1 % medido, separación 1,07×, dicha en voz alta).

---

## 5. Graves y medios que la v2 tiene que absorber

- **RED-4 — falta el cliente replicador.** Los siete subsistemas son todos el
  servidor. Sin cliente no hay nada que verificar de extremo a extremo.
- **RED-5 — el formato de cable es pieza propia**, no un inciso del 48.
- **RED-6 — los 17 hallazgos aplazados de la Fase 12 no tienen expediente**: la
  afirmación del §9 («listo para retomarse sin volver a medir») es **falsa y
  verificable**. Es mía y hay que corregirla.
- **ESC-6 — ningún criterio acota el ancho de banda**: a radio jugable el envío
  llega a **507 MB/s** antes de que la CPU se rinda.
- **ESC-7 — el techo, con número**: el tick de 20 Hz se rompe entre **179 y 681
  clientes**; bajo el propio C4, entre **38 y 192**.
- **IDE-4 — el suelo fijo de C2 lo rompe `snapshot()`**: **319.200 B** contra un
  umbral de 1.024.
- **PRE-4 — `snapshot()` cuesta hoy 1,33–1,77×** lo que dice el §1, y el §1
  **confunde 20.000 agentes con 20.000 entidades**.
- **ARQ-5/ARQ-6 — C4 deja fuera el transporte**: 8,5–9,2 ms por tick a 50
  clientes, y su sabotaje pasa con 18–23 % contra un umbral del 35 %.
- **DET-2 — el amplificador está aislado**: es `colisionar`, y no la cota de
  pares sino el **conjunto de pares candidatos**.
- **RED-7 — sospecha medida y refutada**: la consulta por radio **sí cabe** dentro
  del 47. El panel también dice lo que NO está roto.

**Hipótesis, no hallazgos** (declaradas por sus jueces): ARQ-4 (`engine.net` en L2
contradice el documento de Arquitectura, que declara Networking en L3), ARQ-7 (el
diseño invoca «TaskGroup, como assets» y assets documenta que **no** usa
TaskGroup), DET-6 (el oráculo de C6 no arbitra en ninguna lectura).

---

## 6. Enmiendas para la v2, en orden

1. **Reescribir los seis criterios que no arbitran** (C1, C3, C4, C5, C6, C8), cada
   uno con el número que derribó al anterior. Sin esto la fase no es verificable.
2. **Declarar el radio de interés** —o la densidad y las vistas/cliente— como
   parámetro normativo, antes que C4 y C7. Todo número de escala se publica como
   terna `(entidades, densidad, radio)`.
3. **Cambiar el presupuesto a `red/sim`**, cociente pareado, que es lo que la
   Constitución §4.2 ya prescribe. Retirar la fracción de `tick − sim`.
4. **Contar el envío** como partida propia y **corregir el muro**: no es el
   interés.
5. **Declarar que la unidad de replicación es `World + scratch declarado +
   contador de frames`**, no `snapshot()`, y meter el scratch en el cable.
6. **Sacar el 50 (streaming) o enmendar `engine.serial.scratch` para que sea
   por-`World`** — trabajo que hoy no está contado en ningún subsistema.
7. **Invertir el §3**: la simulación *sí* es caótica con física, lo que **refuerza**
   la replicación por estado. Borrar el remordimiento y la fila del expediente.
8. **Declarar el orden de fila como parte del estado replicado**, o eliminar la
   dependencia desempatando por `NetId`. Y anotar que el 49 no es implementable
   mientras exista.
9. **Añadir el cliente replicador y el formato de cable** como piezas propias.
10. **Corregir el §1**: `snapshot()` cuesta más de lo que dice, el margen 2,56× está
    caducado, y 20.000 agentes no son 20.000 entidades.
11. **Corregir el §9**: los 17 hallazgos aplazados **no** tienen expediente.
