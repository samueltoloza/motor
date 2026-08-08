# Panel de jueces — Fase 11 v1

**Fecha:** 2026-08-08 · **Diseño juzgado:** [fase11-v1.md](fase11-v1.md) ·
**Seis jueces**, cada uno con obligación de ejecutar código.

---

## Veredicto

**El diseño se rechaza en su forma actual. Seis bloqueantes, y ninguno es un
riesgo de los que el propio diseño declaraba.**

Los riesgos que §6 listaba —contención de bus en iGPU, coste de la rejilla en
GPU— **no existen**: los dos jueces que los midieron los cerraron con número. Lo
que mata la fase son tres cosas que el diseño no vio: **la escala objetivo es
autoimpuesta y contradice la Constitución**, **dos de sus criterios son
mutuamente incompatibles**, y **el cuello de botella real no es la física**.

La forma del fallo es la de siempre en este proyecto: *los riesgos que se
declaran no son los que matan*.

---

## Los seis bloqueantes

### B1 — La escala objetivo no la pide nadie, y contradice la Constitución

`C1` fija «20.000 agentes» citando «la misma regla que la Fase 6b». **La cita
está invertida.** Verificado en el repositorio:

| Fuente | Qué dice |
|---|---|
| `docs/00-CONSTITUCION.md:72` | «Lógica por-entidad en Python puro: **techo de diseño ~5.000 entidades activas**» |
| `docs/fase6-informe.md:37` | «El slice sostiene ~4.000 agentes dentro del presupuesto, **no los ~20.000**» |
| `docs/fase6b-informe.md:109` | «El punto de 20.000 agentes es **el control positivo** que faltaba: un efecto que tiene que verse» |
| `games/colonia/__main__.py:33` | `20_000` es el valor por omisión de `argv` |

O sea: 20.000 es un **sabotaje del instrumento**, elegido por desproporcionado, y
está **4× por encima del techo que la Constitución declara**. El diseño lo
convirtió en objetivo y además lo blindó con una cláusula —«bajar agentes lo
invalida»— que no protege del autoengaño sino **del cuestionamiento de la
escala**.

### B2 — C1 y C2 no pueden aprobar a la vez

`C2` exige **cero bytes de readback por frame**. Pero los sistemas de gameplay
que se quedan en Python **necesitan las posiciones**:

| Escenario | Readback/frame | Frame | C2 | C1 |
|---|---|---|---|---|
| §3 tal cual (gameplay en Python) | 240 KB, 1 lectura | 6,86 ms | **falla** | **falla** |
| Sin compartir la lectura (3 sistemas) | 720 KB | 8,95 ms | falla | falla |
| Portar los 3 sistemas a compute | 0 B | ~5,81 ms | cumple | cumple |

**La tercera columna es la única que satisface los dos criterios, y es trabajo
que §3 no lista, no presupuesta y no tiene spike.**

### B3 — Contradicción interna: atómicos prohibidos y necesarios

`asignar_objetivos` resuelve el desempate de reserva con
`np.unique(return_index=True)` (`games/colonia/gameplay.py:417` y `:533`): una
reducción por clave «gana el primero». En GPU **necesita atómicos**.

Y §3 del diseño dice, literalmente: «**Nada de `atomics`**».

Portar el sistema es obligatorio para B2 e imposible bajo la propia regla del
diseño. **Esa contradicción no está escrita en ninguna parte.**

### B4 — El cuello de botella real no es la física

Dos jueces convergen por caminos independientes sobre el mismo sistema:

| | Juez 2 | Juez 5 |
|---|---|---|
| `asignar_objetivos` | 4,306 ms · **65,5 %** de lo no-físico | 4,648 ms · **83,6 %** de lo no-colisión |
| Sobre el presupuesto de 6,0 ms | **56 % él solo** | — |

Medido **de verdad** (sistema `colisionar` fuera del schedule, no restado): con
la física a cero el frame cuesta 5,82 ms en máquina cargada, banda normalizada
**4,3–5,3 ms**.

Consecuencia: **el margen de C1 no es 0,19 ms sino 0,05–1,05 ms**. En palabras
del juez: *«C1 aprueba o suspende según el día, y eso no es un criterio, es una
moneda»*. Y ningún trabajo sobre la física lo arregla, porque no está en la
física.

### B5 — C1 es manipulable: la mediana premia el truco

Con la física corriendo **cada 4 frames**, `python_total` p50 cae a **5,13 ms** y
C1 **aprueba**. Pero tres de cada cuatro frames no hacen física y el cuarto
cuesta ~27 ms; amortizado son 5,5 ms y el residuo se **duplica** (0,814 contra
0,442).

Un criterio sobre la mediana que se pasa sin ganar nada no es un criterio.

### B6 — El guardado quedaría bit-idéntico sobre un mundo falso

`checksum()` lee `tabla.columns[...]` **directamente de la memoria del ECS**. Con
la verdad en GPU esa columna es una copia rancia: el ciclo guardar→cargar daría
**bit-idéntico sobre datos que no son el estado**. Es el modo de fallo
característico de este proyecto —el observable que miente sin lanzar— y `C6`, tal
como está escrito, no lo impide.

Arreglarlo exige que `World.snapshot()` (L1/L2) sincronice desde `engine.sim`
(L3): **una inversión de capa**.

*Hipótesis no medida (el subsistema no existe):* si la rejilla del subsistema 13
reordena el estado residente in-place, el orden de filas de la GPU deja de
coincidir con el del ECS y el checksum deja de ser reproducible sin guardar
además la permutación. `C4` no dice nada al respecto.

---

## Lo que el panel confirmó: los riesgos declarados se evaporan

| Riesgo de §6 | Veredicto | Número |
|---|---|---|
| La rejilla en GPU no está medida y puede no caber | **cerrado** | **0,1646 ms** p50; física completa en GPU **0,7129 ms**. Repetido al final del trabajo: 0,7178 (**0,7 % de deriva**) |
| Contención de bus en iGPU (§4.4 midió ~4×) | **C7 pasa** | **+2,2 %** sobre los pases de render (mediana de 3 corridas), umbral 20 %. Una corrida dio **0,90** —el render *más barato* con compute— o sea que el efecto está bajo el ruido |
| El picking se rompe con el estado residente | **falso** | `src/engine/picking/feature.py` **no lee posiciones**: cero coincidencias. §3 exageraba el daño |

El juez de la rejilla validó su kernel contra numpy **antes** de medir (`inicio`
idéntico al `cumsum`, `orden` permutación exacta) y sesgó contra sí mismo (57.600
celdas cuando las reales son 48.400). Su número es sólido.

---

## Lo que el panel refutó

**La vía de «reducir el trabajo» no existe**, y el juez que la defendía la
refutó con su propio número: **con el solver entero apagado (cero pasadas), la
física sigue costando 15,6 ms**. El 72 % del coste no es resolver pares sino
materializar la lista de candidatos.

| Variante | Física | Cociente | Penetración honesta |
|---|---|---|---|
| base (3 pasadas) | 21,64–22,40 ms | 1,00× | 0,442 |
| 2 pasadas | 18,97–19,62 | 0,88× | 0,599 (+35 %) |
| **0 pasadas (suelo)** | **15,58–15,94** | **0,72×** | 1,000 |
| 6 pasadas | 27,48–29,63 | 1,30× | 0,381 (−14 %) |

Y dos hallazgos laterales: **el 85,3 % de los agentes se mueve por la física cada
frame**, así que «dormir» a los quietos no ahorra nada (mediana de dormidos:
**0,0**); y la celda ya es la correcta —reducirla un 30 % baja los candidatos un
54 % y solo ahorra un 16 %—.

---

## Las medidas limpias, con la máquina en silencio

Tras el panel, con los seis jueces terminados:

| Agentes | `python_total` p50 | Física p50 | ¿Cabe en 6,0? |
|---|---|---|---|
| 4.000 | **5,8088 ms** | 3,1948 | **sí** |
| 5.000 | **8,0971 ms** | 4,5027 | no, por **1,35×** |
| 20.000 | 27,0789 | 21,9207 | no, por 4,5× |

Y el kernel en C —ya compilado, validado contra numpy y determinista— a esas
escalas:

| Agentes | numpy | **C, 4 hilos** | Cociente | Penetración residual |
|---|---|---|---|---|
| 4.000 | 4,3507 ms | **1,1242 ms** | 3,87× | 0,00001 / **0,00001** |
| 5.000 | 4,8771 ms | **1,2704 ms** | 3,84× | 0,00001 / **0,00001** |

**A 5.000 agentes, con el kernel en C: 1,27 ms de física + ~3,60 ms de lo demás
= ~4,87 ms contra una puerta de 6,0.** Cabe con un 19 % de margen, sin tocar el
ECS, sin readback, sin inversión de capas y sin los criterios C2, C3, C6, C7 y
C8 que la vía GPU arrastra.

> Ese 4,87 es una **suma**, no una medición: 1,27 medido más 3,60 derivado de
> restar. Es exactamente el tipo de estimación que el panel le critica al diseño,
> y va marcado como tal. Medirlo de verdad es el primer trabajo de la v2.

---

## Enmienda propuesta para la v2

1. **La fase cambia de nombre y de objetivo.** No es «la simulación vive en la
   GPU». Es **«la simulación cabe en el presupuesto a la escala declarada»**.
2. **C1 se reescribe**: `python_total` p50 ≤ 6,0 ms a **5.000 agentes** —el techo
   de la Constitución §4—, con la escala máxima que cumple publicada como
   **resultado, no como aprobado**. 20.000 vuelve a su papel de **control
   positivo**.
3. **C1 se blinda contra B5**: la física tiene que correr en **todos** los
   frames, o el criterio se publica amortizado.
4. **La vía es el Nivel C**, que la enmienda 1 del ADR-0002 ya autoriza y cuyo
   kernel está medido, validado y es determinista bit a bit entre 1, 2, 4 y 8
   hilos. El fallback de numpy se mantiene como referencia y test.
5. **`asignar_objetivos` entra en la fase con criterio propio.** Es el 56 % del
   presupuesto y ningún trabajo en física lo toca. Sin esto, la fase arregla lo
   que no era el problema.
6. **La GPU no se descarta: se aplaza con su número.** 0,7129 ms para la física
   completa y C7 en +2,2 % son resultados buenos y quedan en el expediente. El
   día que el slice pida partículas o multitudes por encima del techo declarado,
   esta fase ya está medida.

---

## Coste del panel y lo que recortó

Seis jueces en paralelo sobre la misma máquina, ~13 minutos de reloj. **Todos los
absolutos del panel están contaminados por contención** —un juez midió el frame
un 26 % por encima de la referencia— y por eso los veredictos se apoyan en
**cocientes y comparaciones pareadas**, que son robustos a carga compartida. Las
medidas decisivas se repitieron con la máquina en silencio (tabla de arriba).

Lo que ningún juez midió, y queda para la v2: el desglose **dentro** de
`asignar_objetivos` (cuánto es consulta de rejilla y cuánto lógica de reserva),
que es lo que decide si se puede bajar; el frame completo con ventana; y el
kernel en C integrado de verdad en el motor en vez de medido en un banco.
