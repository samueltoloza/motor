# Fase 17 — diseño v2

**Un frente que se implementa y un expediente que se escribe.** Sustituye a
[fase17-v1.md](fase17-v1.md), enmendado por
[su panel de cinco jueces y tres refutadores](fase17-v1-panel.md) — **63
hallazgos, 13 bloqueantes**, y de 16 arbitrados **6 sobrevivieron**, dos de ellos
agravados.

| | qué |
|---|---|
| **U1 — el instrumento** | Se implementa. `PRESUPUESTO_MS` pierde el absoluto y el suelo deja de ser un listón corto, **sin cerrar en silencio las puertas que la Fase 16 arregló** |
| **U2 — el expediente de la escalada §2** | Se escribe, no se implementa. Cuatro rediseños medidos y ninguno paga: es lo que el §2 exige tener **antes** de pedir el Nivel C |
| **U3 — subsistema 44** | **Retirado por el director**, con la misma evidencia que retiró el frente del delta |

---

## 0. Qué cambia respecto del v1, y por qué

Seis cosas, y las seis las decidió un número del panel:

| Qué decía el v1 | Qué midió el panel |
|---|---|
| «el 71,7 % que el §3 declara normativo» | **`grep` sobre la Constitución: 0 líneas.** El §3 constitucional es *Runtime normativo*; ese número vive en `fase14-v2.md`, de un banco sintético, y la colonia se midió al **100 %** |
| P5: `delta/foto` | No decía si **bytes** o **tiempo**, y las dos lecturas dan veredictos **opuestos**: bytes 0,9826/0,8849/0,4156 contra tiempo 4,3365/4,1929/3,9128 |
| P6 contra una puerta de 0,60 | El **suelo** de la técnica es **0,5979–0,6092** ideal y **0,6636–0,6763** con relleno: el mejor resultado posible queda **en el umbral o por encima** |
| «U1 va primero porque P6 y P10 se miden contra su suelo» | **Falso**: P6 usa el `_diff` por ordenación y P10 el absoluto `UMBRAL_MS = 0.5`. Ninguno toca el suelo |
| P2: `suelo_p50 ∈ [0,5..2,0]` y `p99/p50 ≤ 2,0` | La ventana **sí** es alcanzable (96 iteraciones, **32 de 32**), pero el `p99/p50 ≤ 2,0` se cumple en **13 de 32** con la máquina al 5 % de carga. **No era artefacto de carga** |
| El sabotaje de P1: «multiplicar el suelo por 4» | `veredicto()` de `s13_cierre` **lee el suelo 0 veces**. El sabotaje no puede matar nada, y además solo ejercería una copia local |

**Y el contra-número que ninguna acta buscaba, que es el que crea un criterio
nuevo:** *aterrizar P2 sin tocar `K` pasa la batería entera con `rc = 0`* — subir
el suelo **cierra las dos puertas de la colonia en silencio**.

**Un error propio que conviene nombrar.** La cita del 71,7 % la copié del informe
de la Fase 16 en vez de abrir la Constitución. Es la misma forma del defecto que
ese informe denunciaba —el v1 de la 16 citó «§3» tres veces para una escalada que
es §2— cometida por quien lo estaba citando. Regla 6 del §7 del Estado del motor.

---

## 1. U3 se retira, y con qué números

Decisión del director del 2026-08-18, tomada sobre esto:

| medida | número |
|---|---|
| Física llana, colonia headless a 20.000 | **10,3388 ms** p50, contra los 3 ms del §4 |
| `partida_ecs_3ms` hoy, **sin terreno** | **False** |
| Margen para el subsistema 44 | **−1,16 / −5,48 / −7,34 ms** según montaje |
| Lo que P10 cronometraba | `HeightCache.update` — **ni una línea de física**: el 43c, ya entregado |
| Llamantes de `HeightCache` fuera de su banco | **0** |
| Módulos de terreno en 630 frames de colonia | **0** de 40 `engine.*` cargados |

Es la misma evidencia con la que el frente del delta se dejó fuera: **el producto
no usa lo que el subsistema entregaría**. La deuda sigue viva en el Roadmap, y
ahora con números de hoy en vez de los de la Fase 12.

**Lo que esto NO dice**: que la física con altura no valga. Dice que el
presupuesto está gastado antes de empezar y que el criterio que debía avisarlo
medía otro subsistema. Quien la abra tendrá que atacar antes por qué la física
llana cuesta 10,34 ms cuando la Fase 11 la dejó en 1,27 ms con kernel nativo.

---

## 2. U1 — el instrumento

### Subsistema 61 — `PRESUPUESTO_MS` pierde el absoluto

**P1 — la puerta del N sostenible es una conjunción, y su sabotaje ejerce el
camino embarcado.**

Estado de partida medido: `suelo` aparece 4 veces en `benchmarks/s13_cierre.py` y
**ninguna en una comparación**; `veredicto()` lo lee **0 veces**; `cumple_mediana`
vive dentro de `main()`; y `tests/test_slice._punto` **reimplementa la regla con
su propio `3.0`**. Antes de que la puerta pueda ser conjunción, la regla tiene que
existir **en un solo sitio y embarcada**.

*Criterio*: la decisión vive en una función pública del banco, `test_slice` la
llama en vez de reimplementarla, y **el sabotaje se aplica a la constante
embarcada**: multiplicar el suelo por 4 cambia el veredicto en **4 de 4** corridas.
*Verificación estructural*: `veredicto()` referencia el suelo, comprobado **por
AST**, no por lectura.
*Mutante*: `p1-suelo-no-leido` — devolver la comparación a `p50 <= 3.0`.
Detector declarado: el test de AST anterior. Si no lo mata, el mutante entra igual
y se declara sin detector.

**P2 — ninguna puerta se cierra en silencio.** Es el criterio que nace del
contra-número del panel.

*Criterio*: el veredicto de `partida_ecs_3ms` y `python_total_6ms` en el régimen
normativo declarado está **fijado por un trinquete**: si cambia —en cualquier
dirección— el CI falla y obliga a declararlo. Hoy `partida_ecs_3ms` sale **False**
a 20.000 agentes, y eso también se fija: el trinquete registra el estado real, no
el deseado.
*Sabotaje*: aterrizar el suelo nuevo sin rederivar `K`. Con el trinquete puesto
tiene que salir `rc ≠ 0`; hoy sale **0**.
*Mutante*: `p2-cierre-silencioso`.

**P3 — el banco sale con `rc ≠ 0` cuando no es SUPERADO.** La regla la declaró la
Fase 16 y la cumple **1 de 5** bancos; `s13_cierre` —el banco de P1— **no tiene
ninguna rama con `rc ≠ 0`**.
*Criterio*: `s13_cierre` sale distinto de 0 en NO SUPERADO **y** en SIN VEREDICTO.
Medido sobre los 15 bancos descubiertos, el recuento de cumplidores sube y se
publica.
*Mutante*: `p3-rc-cero-siempre`.

### Subsistema 62 — el suelo, con la ventana que sí es alcanzable

**P4 — el suelo mide en la ventana del frame normativo.**
*Umbral declarado*: `suelo_p50 ∈ [0,5 … 2,0] ms` con **n ≥ 30**. El panel midió
que **96 iteraciones** (`SUELO_FLOPS` 720.000 → 5.760.000) dan **32 de 32** dentro
de la ventana; ese es el punto de partida, y se recalibra **in situ**, no aislado.
*Sabotaje*: volver a las 12 iteraciones de hoy.
*Mutante*: `p4-suelo-corto`. **Detector ya existente y verificado**: el assert de
la identidad `iteraciones × 2 × muestra == flops` lo mata.

**P5 — el suelo separa dos motores de coste distinto.** Sustituye al
`p99/p50 ≤ 2,0`, que el panel midió inalcanzable: **13 de 32** con la máquina al
5 % de carga, mediana 2,0550 [1,61..2,54]. Un criterio que no puede cumplirse
midiera lo que midiera el motor no es un criterio — regla 14.

*Criterio nuevo, que mide lo que un suelo existe para medir*: el cociente
`sim/suelo` entre **3.000 y 20.000 agentes** separa **≥ 1,5×**, que es lo que la
regla de publicabilidad pide. Referencia: con 12 iteraciones la Fase 16 midió
**6,14×**, y el suelo-espejo que la 15 retiró separaba **1,02×**.
*Y el `p99/p50` se publica al lado, informativo y sin puerta*, con su IC90 — que
es lo que se debía haber hecho desde el principio.
*Mutante*: `p5-suelo-espejo` — devolver el suelo a la recalibración de la Fase 15.

**P6 — el suelo no contamina el frame que mide.** Deuda 23 del Estado del motor,
que la Fase 15 dejó SIN VEREDICTO con `0,9650 [0,6297..1,2983]`.
*Criterio*: `sim_p50` con bloque intercalado contra sin bloque, **IC90 bootstrap
de la mediana pareada** (20.000 remuestreos, semilla fija), **contiene 1,0** con
**anchura ≤ 0,10**.
*n declarado antes de medir*: **≈160 rondas pareadas**, ~7 minutos — el panel
midió que con el suelo nuevo la anchura parte de 0,1859 y que ese n es
alcanzable.
*Coste declarado*: el bloque intercala **600 muestras**, no 20; con el suelo nuevo
roba **+578 ms, el +59,4 % del wall**. Si P6 suspende por culpa de P4, la salida
**no** es bajar el suelo —eso es elegir el parámetro por su resultado, regla 11—
sino **retirar el bloque intercalado** y medir el suelo en corrida aparte.
*Mutante*: `p6-suelo-dentro-del-sim`.

**P7 — ninguna puerta por absoluto queda sin salida.** Las dos que el barrido de
la Fase 16 destapó —`s9_texturas` y `s10_materiales`, ambas contra 1.000 ms—
salen de `descubierta`.
*Y con el agujero que el panel midió cerrado*: hoy el criterio «0 descubiertas» se
supera **cambiando dos cadenas**, porque `retirada` no exige nada. Ahora cada
salida tiene carga de prueba: `cociente` exige denominador **verificado por AST
contra el código del banco**, y `retirada` exige que el banco **afirme por test que
no arbitra**.
*Mutante*: `p7-retirada-de-palabra`.

---

## 3. U2 — el expediente de la escalada (§2)

**No se escribe optimizador.** El panel midió que el suelo de la técnica queda en
el umbral o por encima, y que el 0,60 era heredado de una ablación que la tabla
inversa de la Fase 16 ya agotó — un solo número para tres mecanismos distintos.
Lo que la fase entrega es **lo que la Constitución §2 exige tener antes de pedir
el Nivel C**, que es exactamente lo que hoy no existe escrito en ningún sitio.

**P8 — los cuatro rediseños, con su número reproducido hoy.**

| camino | publicado | puerta |
|---|---|---|
| Lote (F14/F15) | **0,8798×** [0,8087..0,9836] | 0,25 |
| Marcado por entidad (F15) | **0,6640×** [0,6101..0,7027] | 0,60 |
| Tabla inversa densa (F16) | **0,8482×** | 0,60 |
| Vectorización del eje de clientes (suelo por ablación, F17) | **0,5979–0,6763** | — |

*Criterio*: cada uno reproduce hoy dentro de su IC90 declarado, **o** se publica el
número de hoy junto al de entonces y se dice cuál manda. Nada se copia de un
informe sin reejecutarlo — que es el defecto que este mismo diseño cometió con el
71,7 %.
*Mutante*: `p8-numero-copiado` — citar sin reejecutar. Detector: el propio banco
tiene que producir los cuatro números en una corrida.

**P9 — el perfil que el §2 pide.** Sobre presupuesto de frame real, con dispersión
y estado térmico, y con el reparto interno de `_diff` medido con control nulo:
**39,9–41,0 %** es coste puro por llamada, IC90 [0,3890..0,4109], y **59–60 %** sí
escala con pares. El expediente dice **las dos cosas**, porque el nombre del
frente —«el trabajo por par»— era incompleto, no falso.
*Mutante*: `p9-sin-control-nulo`.

**P10 — el expediente declara lo que NO se ha descartado.** Con nombre y con
estimación: **reducir el número de llamadas** es la vía que ninguna fase ha
atacado directamente, y el 39,9–41,0 % dice cuánto hay ahí. Un expediente que
solo enumera lo que falló se lee como «no queda nada», que es justo lo que el §2
prohíbe suponer.

---

## 4. Predicciones de alcance, escritas antes de medir

1. **Si `suelo_p50` con 96 iteraciones no cae en [0,5…2,0] en ≥ 28 de 30 corridas
   in situ**, el suelo no se recalibra hasta que entre: se declara la ventana real
   medida y se rederiva `K` sobre ella.
2. **Si P6 no alcanza anchura ≤ 0,10 con 160 rondas**, el bloque intercalado se
   retira. No se amplía el n indefinidamente hasta que salga.
3. **Si al rederivar `K` la conjunción no discrimina en ningún régimen**, la puerta
   se declara **retirada a informativa** y se dice. El panel midió que sí hay
   régimen: `K ∈ [2,20..3,41]` decide en 16–31 de 32, y `K = 3,0/suelo = 3,41` —la
   misma receta con que se derivó el 15,6— abre en 16 de 32.

---

## 5. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **Rederivar `K` mueve la portería** | La receta es la declarada (`3,0 / suelo_medido`), escrita **antes** de medir el suelo nuevo, y el trinquete de P2 hace visible cualquier cambio de veredicto |
| **P4 y P6 se estorban** | Salida escrita: se retira el bloque intercalado, no se baja el suelo |
| **El expediente de U2 se lee como derrota** | Es al revés: es el requisito 1 del §2. Sin él, el Nivel C no se puede ni pedir |
| **7 de los 10 mutantes del v1 no se ejecutaron en el panel** | El «≥ 3 con detector» era cota inferior. En el v2 **cada mutante nombra su detector o se declara sin él**, y eso se comprueba al cerrar |
| **La máquina** | Portátil pasivo no controlado. Deriva medida por el panel: 1,13× en reposo, 1,75× bajo carga, 2,00× en C14. Ningún veredicto sobre absolutos sin declarar la carga |

---

## 6. Criterios de salida

| id | qué decide | umbral declarado |
|---|---|---|
| P1 | la puerta lee el suelo y su sabotaje la mata | veredicto cambia 4 de 4; `veredicto()` referencia el suelo, por AST |
| P2 | ninguna puerta se cierra en silencio | con el suelo nuevo y `K` viejo, `rc ≠ 0` |
| P3 | el banco sale rojo cuando no aprueba | `rc ≠ 0` en NO SUPERADO y en SIN VEREDICTO |
| P4 | el suelo mide en la ventana del §4 | `suelo_p50 ∈ [0,5…2,0]`, n ≥ 30 |
| P5 | el suelo separa dos motores | `sim/suelo` entre 3.000 y 20.000 separa **≥ 1,5×** |
| P6 | el suelo no contamina | IC90 contiene 1,0, anchura ≤ 0,10, n ≈ 160 |
| P7 | ninguna puerta sin salida | 0 `descubierta`, y cada salida con carga de prueba |
| P8 | los cuatro rediseños reproducen | cada uno dentro de su IC90, o el número de hoy publicado |
| P9 | el perfil del §2 existe | reparto de `_diff` con control nulo y dispersión |
| P10 | el expediente dice qué queda sin descartar | la vía de reducir llamadas, nombrada y estimada |

---

## 7. Metodología, normativa para esta fase

1. Cociente pareado intra-proceso, con control nulo **en posición sorteada**.
2. Número par de rondas con inversión de orden.
3. **IC90 bootstrap de la mediana pareada**, 20.000 remuestreos, semilla fija.
   Existe ya en `benchmarks/m56_diff.ic_bootstrap` y lo usan **5 de 15** bancos,
   con **3 definiciones divergentes** en el repositorio: esta fase las unifica o
   declara por qué no.
4. Estado térmico declarado en toda corrida publicada.
5. Todo banco sale con `rc != 0` si no es SUPERADO, incluido SIN VEREDICTO — y
   esta vez **es criterio (P3)**, no promesa.
6. Todo criterio entra con su mutante en `benchmarks/m63_mutantes.py`, sobre
   `git worktree` aislado, con `git status` idéntico antes y después.
7. **Cada mutante nombra el test que lo mataría, o se declara sin detector.**
8. Un sabotaje se valida contando los valores que movió.

---

## 8. Lo que promete y lo que no

**Promete**: un instrumento con el que los presupuestos del §4 se puedan juzgar
sin que el denominador regale margen ni las puertas se cierren sin avisar, y el
expediente que la Constitución §2 exige antes de pedir el Nivel C.

**No promete**: ni optimizador de red ni física con altura. Los dos frentes que
los traían se cerraron con número: uno porque su técnica no llega al listón, el
otro porque el presupuesto está gastado antes de empezar.
