# Fase 17 — panel de jueces sobre el diseño v1

**63 hallazgos · 13 bloqueantes · 16 pasados por refutador.** De los arbitrados,
**6 sobreviven** (dos de ellos **agravados**), **8 bajan de severidad** y **2 caen
en su literal**. Sigue la tendencia de las dos fases anteriores: cuando el
refutador ejecuta, la gravedad casi siempre baja — pero esta vez **dos hallazgos
empeoraron al arbitrarlos**, y los dos tocan el alcance, no la redacción.

**Veredicto: el v1 NO puede pasar a implementación.** Y no principalmente por
defectos del plan: **la mayoría de los 13 bloqueantes son defectos del documento**
—una cita inventada, un criterio sin unidad, un sabotaje contra un mecanismo que
el banco no tiene, un orden justificado con una dependencia que no existe—. Esos
se arreglan en un v2. Los que no se arreglan escribiendo mejor son tres, y dos de
ellos exigen decisión del director.

---

## 1. Composición y método

Cinco áreas en la primera tanda, tres refutadores en la segunda — el reparto que
la Fase 13 aprendió a base de perder la refutación por quedarse sin sesión.

| área | hallazgos | bloq. | graves | medios | leves |
|---|---|---|---|---|---|
| U1 — el instrumento | 9 | 3 | 3 | 2 | 1 |
| U2 — el muro | 12 | 3 | 6 | 2 | 1 |
| U3 — la deuda de la 12 | 11 | 2 | 4 | 3 | 2 |
| Metodología | 15 | 2 | 4 | 6 | 3 |
| Alcance y citas | 16 | 3 | 4 | 5 | 4 |
| **total** | **63** | **13** | **21** | **18** | **11** |

Norma impuesta a todos: **un hallazgo sin número ejecutado es una hipótesis y se
marca literalmente así**; la máquina estaba cargada por el propio panel, así que
ningún veredicto se apoya en un absoluto de tiempo sin declarar la carga.

---

## 2. Lo que el refutador tumbó o rebajó

Va primero porque es la mitad que da valor, y porque **una de las cosas tumbadas
la había publicado yo dos veces como firme**.

| hallazgo | veredicto | el número que lo arbitra |
|---|---|---|
| «El 1,1249× de entrada **no reproduce**» (dos jueces) | **REBAJADO a medio** | Medido bien —pareado en un proceso, 40 rondas con inversión— da **1,1527× IC90 [0,9975..1,3228]** y 1,1468× [0,8604..1,4237]: **1,1249 cae dentro de los dos**. Lo que sobrevive no es «no reproduce» sino **«no arbitra»**: el intervalo contiene 1,00 |
| «Al subsistema 44 le quedan 0,24 ms de 3» | **REFUTADO en el número, mecanismo reforzado** | Los «2 ms de física llana» no existen: la colonia headless a 20.000 da **10,3388 ms** de física p50. El margen no es +0,24 sino **−1,16 / −5,48 / −7,34** según montaje |
| «El sabotaje de P8 no separa» | **REBAJADO a grave** | Con relieve **sí** separa: 307.818 de 1.000.000 (30,78 %). Pero solo bajo la lectura «acumulador f64»; bajo «término f64, acumulador f32» da 0 en todo terreno. El defecto real: **el criterio no dice cuál de las dos es, ni contra qué terreno** |
| «Solo el 32,4 % de `_diff` escala con el conjunto» | **REBAJADO a medio** | Ablación propia: coste por llamada **39,9–41,0 %**, IC90 [0,3890..0,4109]; **59–60 % sí escala con pares**. El nombre del frente queda **incompleto, no falso** |
| «`suelo_p50` 0,90–1,09 ms en 33 de 34» | **REFUTADO en su literal** | Reproduce 11/32 (34 %). Lo que sí reproduce, y es lo que el diseño necesita: **32/32 dentro de [0,5..2,0]** |
| «El 0,46–1,16 de C14 no reproduce, dispersión 8,40×» | **REBAJADO a medio** | Con la máquina tranquila cae **entero dentro** del rango (0,5187–1,0357) y la dispersión es **2,00×**. Lo que sobrevive: **16 de 16 corridas por encima de 0,5 ms** |
| «6 de 10 mutantes sin detector» | **REBAJADO** | 3 de 3 muestreados **mueren** hoy (`p2-suelo-corto`, `p4-salida-decorativa`, `p8-orden-permutado`). Recuento corregido: **≥ 3 de 10 con detector**, y es cota inferior — 7 sin ejecutar |
| «P2 cierra las dos puertas de la colonia» | **REBAJADO a grave** | El cierre reproduce (`partida_ecs_3ms` True **0 de 32**, presupuesto efectivo 13,73 ms), **pero queda régimen discriminante**: con `K ∈ [2,20..3,41]` la conjunción decide en 16–31 de 32, y `K = 3,0/suelo = 3,41` —la misma receta con que se derivó el 15,6— la abre en 16/32 |
| «143 tests, 28 de red» | **REBAJADO a leve** | 143 reproduce bit a bit; de red son **27**. El 28.º es de render |

---

## 3. Los bloqueantes que sobreviven al arbitraje

### B1 — `p99/p50 ≤ 2,0` es inalcanzable en esta máquina *(sobrevive, agravado)*

Con la máquina **al 5 % de carga**, el criterio se cumple en **13 de 32 corridas
(41 %)** a 96 iteraciones, mediana **2,0550** [1,61..2,54]; a 12 iteraciones, 6 de
32. Quitar los atípicos no mueve nada (12/30). **No era artefacto de la carga del
panel**: el juez lo midió con carga y salió peor, el refutador sin carga y sigue
suspendiendo.

Un criterio que no puede cumplirse midiera lo que midiera el motor no es un
criterio. Es la regla 14 otra vez.

### B2 — El sabotaje de P1 no puede matar nada *(sobrevive)*

`suelo` aparece 4 veces en `benchmarks/s13_cierre.py` y **ninguna en una
comparación**; `veredicto()` lo lee **0 veces**. Multiplicarlo por 4 da veredictos
**idénticos**. Probado también el camino indirecto con ×8:
`sim_p50(96)/sim_p50(12)` = **0,9980 IC90 [0,9657..1,0208]**.

Escribí un sabotaje contra un mecanismo que ese banco no tiene. Y hay más: el
sabotaje solo ejercería una **copia local** —`cumple_mediana` vive dentro de
`main()` y `test_slice._punto` reimplementa la regla con su propio `3.0`—, que es
literalmente el defecto «P7 no ejerce el camino embarcado» de la Fase 16.

### B3 — P5 está mal enunciado, no ambiguo *(sobrevive)*

`delta/foto` no dice si es **bytes** o **tiempo**, y las dos lecturas dan
veredictos **opuestos y constantes** en los tres regímenes: bytes 0,9826 / 0,8849
/ 0,4156 (nunca dispara) contra tiempo 4,3365 / 4,1929 / 3,9128 (siempre dispara).

El refutador cerró cuál es la correcta: **el proyecto usa bytes sin excepción**
—C3 es `bytes_sent/bytes_full`, N6 hereda su magnitud, C10 va en MB/s, y **el P1
de la Fase 16 declara el mismo denominador y el mismo umbral 1,00**—. Con eso el
defecto es barato de arreglar. Y de paso tumbó la objeción de que en bytes el
criterio sería tautológico: en la colonia mide **1,000000 exacto** con 0 deltas y
551 fallbacks, o sea **dispara**.

### B4 — El umbral 0,60 de P6 está donde la técnica no llega *(sobrevive, reforzado)*

El suelo de la vectorización, por ablación independiente del refutador:
**0,5979–0,6092 ideal** y **0,6636–0,6763 con relleno**. Es decir, **el mejor
resultado posible de la técnica queda en el umbral o por encima**. Tal como está
escrito, **P6 no puede aprobar**.

Y el umbral es heredado: 0,60 salía de la ablación de `argsort`/`searchsorted`,
que la tabla inversa de la Fase 16 ya agotó. Un solo número para tres mecanismos
distintos —marcado **0,6640**, tabla **0,8482**, vectorización **0,60–0,68**—
nunca re-derivado. Dos ablaciones independientes discrepan **0,127**, 4,7× el
margen reclamado: **ni el signo está determinado**.

### B5 — P10 no vigila lo que U3 entrega *(sobrevive)*

`test_terrain.py` cronometra `HeightCache.update` y **no menciona
`CollisionWorld` ni un solo `.step()`**. Vigila el subsistema **43c**, que ya está
entregado, no el **44**, que es lo que el frente promete. El subsistema entra
**sin criterio de coste**.

Y el escape que escribí en §5 —«si sigue cruzando el umbral entre frío y
caliente…»— **no dispara nunca**: son **16 de 16** corridas por encima de 0,5 ms,
así que «en frío pasa» es falso y la cláusula está redactada sobre un supuesto que
no ocurre.

### B6 — La cita del 71,7 % es inventada *(sobrevive)*

`grep` sobre `docs/00-CONSTITUCION.md` da **0 líneas**: el §3 constitucional es
«Runtime normativo» y no habla de fracción móvil. Ese número vive en el §3 de
`docs/design/fase14-v2.md`, de un banco sintético del 56, y **la colonia se midió
al 100 %**. El documento mezcla dos numeraciones de «§3» en el mismo texto,
mientras §2 y §4 sí son constitucionales.

Es el error del v1 de la Fase 16 repetido, y lo cometí copiando la frase del
informe de esa fase en vez de abrir la Constitución.

### B7 — La dependencia que ordena la fase no existe *(sobrevive)*

«U1 va primero porque P6 y P10 se miden contra su suelo» es **falso**: P6 usa el
`_diff` emparejando por ordenación y P10 el absoluto `UMBRAL_MS = 0.5`. **Ninguno
toca el suelo.** El orden que el v1 defendía «por dependencia, no por comodidad»
no tiene dependencia que lo sostenga.

---

## 4. El contra-número que ninguna acta buscaba

Lo aportó el refutador de U1 y es el más incómodo del panel:

> **Aterrizar P2 sin tocar `K` pasa la batería entera con `rc = 0`.**

Es decir: subir el suelo a la ventana nueva **cierra las dos puertas de la colonia
en silencio**. No hay test que avise. El CI seguiría verde mientras el motor deja
de tener puerta.

---

## 5. Estado de los tres frentes

| frente | veredicto del panel |
|---|---|
| **U1 — el instrumento** | **Reparable en v2, y sigue siendo el frente más sano.** Exige: rederivar `K` con la misma receta con que se derivó (3,0/suelo → 3,41), retirar o sustituir `p99/p50 ≤ 2,0`, reescribir el sabotaje de P1 contra el camino embarcado, y **un test que falle si las puertas se cierran** |
| **U2 — el muro** | **No puede abrirse tal como está.** Su criterio de entrada está mal enunciado (barato) y **su umbral está donde la técnica no llega** (caro). Decisión del director |
| **U3 — la deuda de la 12** | **El presupuesto está gastado antes de empezar** y el criterio de coste mide otro subsistema. Decisión del director |

Sobre U3 hay que añadir lo que el refutador confirmó y es el espejo de una
decisión ya tomada: **`HeightCache` tiene 0 llamantes fuera de su propio banco**, y
la colonia headless carga **40 módulos `engine.*` y ninguno de terreno** en 630
frames. U3 entregaría altura a un producto que no la usa — **la misma evidencia
con la que el frente del delta se dejó fuera**, y sin el predicado de entrada que
el v1 sí le exige a U2.

---

## 6. Lo que el panel NO cubrió

Declarado, porque un recorte silencioso se lee como cobertura completa:

- **7 de los 10 mutantes no se ejecutaron.** El «≥ 3 con detector» es cota
  inferior, no medida.
- **`s13_cierre.py` no se ejecutó** por ninguno de los dos que lo juzgan (~7 min
  por invocación). P1 se juzga por lectura del código y por las puertas de la
  colonia.
- **La fusión de U2 no se implementó**: los dos suelos publicados son por
  ablación, no medidas de la técnica real.
- **U3 se midió con kernel nativo**, o sea el mejor caso; el coste del 44 ya
  implementado no se midió en absoluto.
- **Sin arbitrar**: 6 hallazgos de U3 y la mayoría de los medios y leves de las
  cinco áreas. Su gravedad no está determinada.

---

## 7. Estado térmico

Portátil pasivo, **no controlado**. La primera tanda corrió con **cinco agentes
sobre la misma máquina** —ellos eran la carga— y la segunda con la máquina al
**5 %**. Deriva medida entre corridas del mismo script: **1,13×** (U2), **1,75×**
(U2, primera tanda), **2,00×** (C14). Un refutador declara además dos rondas
atípicas por entrada de Defender (wall 7.729 y 9.889 ms), publicadas con y sin
ellas.

Ningún veredicto del panel se apoya en un absoluto de tiempo sin declarar la carga
bajo la que se midió.

---

## 8. Qué exige el v2

**Reparaciones de documento** (no necesitan decisión):

1. Retirar la cita del 71,7 % y fijar el régimen normativo con la fuente real, o
   declarar el 100 % de la colonia como lo que es.
2. **P5 en bytes**, con el mismo denominador y umbral que el P1 de la Fase 16.
3. Rederivar `K` para el suelo nuevo con la receta declarada, y **añadir el test
   que falla si las puertas se cierran**.
4. Sustituir `p99/p50 ≤ 2,0` por un criterio alcanzable, medido antes de
   declararlo.
5. Reescribir el sabotaje de P1 contra el camino embarcado.
6. Retirar la justificación de orden U1→U2/U3, o sustituirla por la real.
7. P8: declarar **cuál** de las dos lecturas del sabotaje y **contra qué terreno**.
8. Cada mutante, con el detector que lo mataría nombrado — o declarado inexistente.

**Decisiones del director** (el v2 no puede escribirse sin ellas): las dos de la
sección 5.
