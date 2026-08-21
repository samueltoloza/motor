# Fase 18 — diseño v4

Sustituye a [fase18-v3.md](fase18-v3.md), enmendado por la tercera tanda del panel
— **un juez sobre los frentes de red y los baratos: 3 bloqueantes, 8 graves**, con
reproductor ejecutado en cada cargo.

**El hallazgo que manda, y no lo vio ninguna tanda anterior:**

> **Los frentes «baratos» eran baratos porque estaban vacíos.** El juez midió que
> **cuatro de los seis criterios de U4/U5/U7 los satisface el estado de hoy**, sin
> escribir una línea: el defecto de `_inverse_table` **cumple** su propio
> predicado, los mutantes del suelo **ya mueren** en la batería, `phases` **ya
> coincide bit a bit** a la primera, y el umbral de `force_baseline` **ya está
> batido por un banco del repositorio, por un factor 5**. El presupuesto que el v3
> creía gastar en «U5 y U7» no compraba nada.

**Y un recorte silencioso mío, que es justo lo que este diseño lleva dos versiones
denunciando:** el frente **«reducir el número de llamadas»** desapareció entre el
v2 y el v3 sin una línea que lo dijera. Cero apariciones de la palabra «llamada»
en el v3 entero. Era el punto 3 del Roadmap y **la mitad de la razón escrita** por
la que el derecho al Nivel C sigue sin ganarse.

---

## 0. Qué cambia respecto del v3

| Qué decía el v3 | Qué midió el juez |
|---|---|
| U2/`P5`: «el delta pasa a opcional si `foto / mejor_delta ≤ 1,00`» | **Ya aprobado antes de abrir la fase.** `m61_vale_el_delta.py` mide ese brazo y da `foto/mejor_delta` = **0,20** — IC90 [0,179..0,219], reproducible al 2,3 % |
| El umbral de `P5` es un cociente de CPU | **La puerta de la red es C10, en MB/s.** A base fresca el delta da **8,11 MB/s (CABE)** y la foto **11,09 (NO CABE)**: retirar el delta por un cociente de CPU **mueve C10 de verde a rojo** |
| `P11`: «falla si la memoria crece más que O(entidades vistas)» | **El defecto de hoy lo cumple.** La tabla crece ×666,56 contra ×667,00 de entidades vistas: cociente **0,99934**. El criterio aprueba el bug |
| `P13`: «falla si un mutante del suelo sobrevive la batería» | **Ya es falso hoy**, con cero código: los mutantes del suelo mueren en la batería actual |
| `P15`: «falla si `phases` no coincide bit a bit — y tras U1 no es hipótesis remota» | **Coincide a la primera**, en las tres configuraciones. Y el enlace con U1 **no se sostiene**: U1 es el reparto OpenMP en el kernel C; esto es un `ThreadPoolExecutor` de Python sobre etapas sin conflicto |
| `P12`: «falla si el número de algún banco no cambia» | **Lo cumple el ruido.** Dos corridas de `m60` sin tocar nada mueven el número un **7,3 %** (y `contra_columnas` un **20,4 %**) |
| `P12`: «parámetro normativo del §3» | **El §3 de la Constitución es «Runtime normativo»** y no contiene parámetros de escala: están en el §4. Falta decir documento y sección — la misma forma del «71,7 % que el §3 declara normativo» |
| «Reducir el número de llamadas» (U2 del v2) | **Desaparecido sin declararlo.** Se recorta **con línea y número**, abajo |

---

## 1. Capacidad, y la convención declarada

| fase | producción + instrumento, neto |
|---|---|
| 15 | **2.902** |
| 16 | **3.430** |
| 17 | **1.492** |

`git diff --shortstat <cierre anterior>..<cierre> -- src tests benchmarks games`,
reejecutado por el juez sobre los tres tramos: **2.902, 3.430 y 1.492 exactos**.

**La convención se declara** porque el v3 la dejaba implícita: los extremos son
**cierre de fase a cierre de fase**. Con la otra lectura plausible —el commit de
diseño como apertura— la F17 da 1.474 en vez de 1.492. Son 18 líneas y no cambia
el alcance, pero un extremo sin declarar es un número sin receta.

---

## 2. U1 — La física no es determinista entre números de hilo

Sin cambios respecto del v3, y sigue siendo el primer frente. Divergen **7 de 12
semillas** (1,5e-08 a 4,8e-07) y la divergencia llega al juego: `recolecciones` da
**61.216 / 61.250 / 61.204 / 61.220** con 1/2/4/8 hilos — **46 partidas de 61.250,
el 0,075 %**. Con `hilos=1` el kernel es bit a bit idéntico al escalar, así que lo
que rompe es **el reparto**. La Fase 11 aprobó su C5 con la semilla 7, una de las
cinco que no divergen.

**Y una consecuencia que hay que escribir aquí**: mientras U1 no cierre, **ningún
criterio de esta fase puede pedir «0,0 exacto» como condición de aprobación**. Los
criterios de identidad de los demás frentes se miden **a hilos fijos**.

---

## 3. U0 — La política de espera de OpenMP

Sin cambios respecto del v3. Con `OMP_WAIT_POLICY=PASSIVE` el barrido 1/2/4/8 cabe
en **11,061–11,187 ms (1,1 %)**; sin él va de 11,284 a **21,958 (×1,95)**. El
titular «`PASSIVE` iguala 4 hilos a 1» sigue marcado **NO DEMOSTRADO**: el control
nulo (0,7973) es mayor que el efecto.

---

## 4. U2 — El delta: re-alcanzado

**El frente no se recorta: cambia de pregunta y de puerta.** El v3 acertaba al
precisar que `force_baseline` conserva `pack`, la copia de la foto pendiente y el
`_prune` (`delta.py:218-253`), así que mide **«delta desactivado», no «delta
retirado»** — y luego escribía un criterio que solo medía el brazo desactivado, que
es el que ya está medido.

`P5` — **el veredicto de C10 con el delta y sin él, con la edad de base declarada.**
*Umbral, corregido*: **el cambio de veredicto de C10 (10,0 MB/s)**, no un cociente
de milisegundos. Reejecutado hoy: a la edad normativa **ninguno cabe** (10,89 con
delta, 11,09 sin él); **a base fresca el delta cabe (8,11) y la foto no (11,09)**.
*Falla si*: el criterio se resuelve sin decir **cuál de los dos regímenes manda**.
Ese es el nudo — y `m61` ya lo dice en su propia salida.
*Sabotaje*: forzar el fallback siempre en el brazo del delta; los dos coinciden.

`P6` — **el coste del delta RETIRADO**, que es el número que el expediente del §2
declara ausente y que **ningún criterio de esta fase medía**: `schema.pack` a
secas, sin `_pending`, sin la copia y sin `_prune`, contra `force_baseline`, con
bytes idénticos como oráculo.
*Falla si*: los bytes de los dos brazos no coinciden — entonces no se está midiendo
la misma salida.
*Estado del número*: el juez midió **0,4835× [0,4337..0,5064]** con control nulo
0,9188 y lo reprodujo al 0,7 % entre corridas — **pero su reproductor vivía en el
scratchpad y no está en el repositorio**. Por la regla 13, **entra como hipótesis
con receta, no como hallazgo**: el frente lo re-deriva con su script publicado.

**Y el recuento de instrumento que el v3 llamaba `P6` sale de la lista de salida**:
`grep -rn "DeltaEncoder" tests/` da 64 usos en 8 ficheros. Es un comando, no un
criterio; va al informe.

---

## 5. Lo que se recorta, y se dice: reducir el número de llamadas

**Fuera de la Fase 18, y esta es la línea que faltaba.**

Es el ítem 3 del Roadmap y el primero de los dos que el expediente del §2 declara
sin atacar, y sigue siendo verdad lo que el v2 midió: el **69,6 % del coste es por
llamada** y no escala con los pares, así que ningún rediseño del diff lo quita.

**Por qué no entra**: un formato de una llamada por tick con oráculo e identidad
byte a byte —50 clientes × 60 ticks × varias semillas— lo estima el juez en
**800–1.500 líneas**, y con U1 y U0 dentro la capacidad de la fase (1.492–3.430)
no lo sostiene. **La estimación es una hipótesis, no una medida**, y se declara
como tal: no existe implementación de la que sacarla.

**Y se arregla la numeración, que estaba rota**: había **tres `U2` distintos**
vivos en el repositorio —el «muro» de la Fase 17, «reducir llamadas» del v1/v2 y
`force_baseline` del v3—. En adelante este frente es **`U8 — reducir llamadas`**, y
el Roadmap se corrige al cerrar la fase.

---

## 6. U4, U5 y U7 — reescritos, porque cuatro de seis no medían nada

`P11` — **`_inverse_table`**, con el predicado corregido.
*Falla si*: la memoria por codificador crece más que **O(|base actual|)**, medida
con el conjunto vivo **constante**.
*Por qué cambia*: «entidades vistas» sin decir por quién y cuándo lo cumple el bug
—crece exactamente O(entidades vistas acumuladas), 8,00 B por entidad—. Con el
conjunto vivo fijo en 600, el mismo defecto da **13.340 B por entidad viva**, y ahí
sí dispara. Los 8,00 MB por codificador a NetId 1.000.000 del Roadmap **reproducen
exactos**.
*Se conserva*: es el único de estos frentes con arreglo real en `src/`.

`P12` — **las altas por tick**, con las dos correcciones.
*Falla si*: ningún banco existente lo ejerce, **o** el número del banco nombrado no
se mueve **más que la dispersión entre corridas de ese banco** — que en `m60` es
del **7–20 %** medido, no cero.
*Y declara documento y sección*: el parámetro es del **§4 de la Constitución**
(presupuestos y escalas), no del §3, que es Runtime normativo.

`P13` — **retirado del alcance.**
Su condición de fallo ya es falsa: los mutantes del suelo mueren en la batería de
hoy. La deuda real es otra —`P4`, `P5` y `P6` **de tiempo** viven en
`benchmarks/s17_suelo.py` y el CI no los corre— y meter criterios de cronómetro en
`pytest` empeora justo lo que el informe de la Fase 17 §8 declara roto: **el CI no
es reproducible bajo carga**. Se queda como deuda, con el motivo escrito.

`P14` — **degradado a nota de informe**, salvo que declare su código de salida.
*Falla si* se conserva: los dos criterios inestables emiten **`rc != 0`** bajo carga
inducida, no un texto distinto. Como estaba, era cosmético: `test_net_client.py:833`
ya declara que **SIN VEREDICTO es un fallo, no un skip**, así que cambiar el
booleano por SIN VEREDICTO deja el CI igual de rojo. Y `TestC7` ya publica banda en
vez de número para absorber el ×1,52 térmico: media tarea está hecha.

`P15` — **cerrado por medición, no por implementación.** La deuda 7 lleva siete
fases viva y el juez la resolvió en una maqueta: **bit a bit idéntico** en las tres
configuraciones. Y el motivo por el que no puede romperse está en el mecanismo: el
filtro se aplica dentro de `Schedule.run` y por entrada, **sin recalcular etapas**
(`schedule.py:275`), y un subconjunto de una etapa sin conflictos tampoco los
tiene.
*Lo que se publica en su lugar*: el recuento de que **0 sistemas de producto
declaran `PRESENTATION`** y **0 usan `ThreadPoolExecutor`** fuera de los reexports
— o sea que las dos construcciones son latentes, y cualquier medición sobre ellas
es sobre una maqueta escrita por el propio criterio.
*Lo que queda declarado como no probado*: `phases` con sistemas **estructurales**
(spawn/despawn, comandos diferidos). Si eso divergiera sería un defecto **del
ejecutor**, no de `phases`.

---

## 7. U3 — Física con terreno (subsistema 44)

Sin cambios respecto del v3. Kernel C **48,3–51,8 %**, estáticos 47,8–51,4 %,
frontera 0,30 %. `P7` abre el frente solo si tras U0 y U1 queda **≥ 1,0 ms de
holgura** bajo el §4 —la fuente es el coste medido del muestreo de altura en la
Fase 12, 0,46–1,16 ms—, y hoy dispararía: la física llana cuesta **10,3388 ms**
contra 3,0. El sabotaje de C12 **se re-deriva con script publicado** o no entra.

**Primera unidad de recorte**, corte tras P7.

---

## 8. U6 — Prefabs, morph targets y CUBICSPLINE

Sin cambios respecto del v3. `P16` —el recuento de lo que el importador rechaza hoy
sobre ficheros reales— es su **condición de entrada**, no un anexo.

**Última unidad de recorte.**

---

## 9. El orden

1. **U1 — el determinismo de la física.** Corruptor del motor; condiciona toda
   medida de física posterior.
2. **U0 — la política de espera.** Arregla el denominador con el que se mide todo
   lo demás.
3. **U4 — `_inverse_table`**, con el predicado reescrito. Sube: es el único de los
   «baratos» con arreglo real en `src/`.
4. **U2 — el delta**, re-alcanzado sobre C10 y sobre el brazo retirado.
5. **U3 — subsistema 44.** Primera unidad de recorte; corte tras P7.
6. **U6 — prefabs.** Última unidad de recorte; empieza por P16.

**U5 y U7 dejan de ser un escalón del orden**: lo que quedaba de ellos es `P12`
—que viaja con U4— y tres criterios retirados o degradados.

**Predicción de alcance, con la capacidad arbitrada (1.492–3.430 líneas):** entran
**U1, U0, U4 y U2**. El presupuesto que libera vaciar los frentes falsos lo estima
el juez en **700–1.400 líneas** — hipótesis suya, no medida. **U3 y U6 son las
unidades de recorte, y `U8` ya está recortado con su línea.**

---

## 10. Riesgos declarados

| riesgo | mitigación |
|---|---|
| **Un criterio «barato» vuelve a estar vacío** | Regla 14: antes de aceptarlo, se ejecuta su condición de fallo **contra el estado de hoy**. Cuatro de seis la satisfacían |
| **`PASSIVE` no iguala 4 hilos a 1** | **NO DEMOSTRADO** y declarado: el control nulo (0,7973) supera el efecto |
| **El determinismo no se arregla sin coste** | Se publica el cociente y decide el director con el número delante |
| **Retirar el delta rompe C10** | Es exactamente lo que `P5` mide ahora: el veredicto de C10, no los milisegundos |
| **El 0,4835 del delta retirado no reproduce** | Entra como **hipótesis con receta**: su script se publica en el repositorio antes de usarse |
| **`U8` recortado se lee como cubierto** | Está en §0 y en §5 con su estimación y su motivo, y la numeración corregida |
| **La máquina** | Sensibilidad a contención **×3,09**, y el motor la produce con la espera activa. El juez de esta tanda midió con `_Total` entre **11 y 22 %** y por eso no afirmó ni un absoluto. Los bancos de tiempo se serializan |

---

## 11. Metodología

Las trece del v3, y una decimocuarta que esta tanda obliga a añadir:

14. **Un criterio hay que ejecutarlo contra el estado de HOY antes de aceptarlo.**
    Si el defecto que dice atacar **satisface** su condición de fallo, el criterio
    no mide nada y el frente que lo contiene parece barato porque está vacío. En
    esta tanda le pasó a **cuatro de seis**: `P11` lo cumplía el bug, `P13` la
    batería, `P15` el ejecutor tal cual, y el umbral de `P5` un banco que ya estaba
    en `benchmarks/`. Un criterio que se aprueba sin escribir código no es un
    criterio de salida: es una observación.
