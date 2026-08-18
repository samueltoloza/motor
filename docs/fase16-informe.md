# Fase 16 — informe

**Frentes cerrados:** cuatro de los cinco abiertos. El quinto (**U4**, escalada a
Nivel C del emparejamiento) **no se implementó, y no por falta de tiempo**: la
predicción de alcance que el diseño v2 dejó escrita disparó sobre una medida.

**Lo que la fase entrega:** un testigo de replicación que verifica el esquema
entero, un emparejamiento por tabla densa que gana al de ordenación, un suelo de
plataforma que ya no es un espejo del frame, el expediente que la Fase 12 nunca
escribió, y un registro de puertas por absoluto de tiempo que un mutante ya no
puede burlar.

**Lo que la fase NO entrega, y hay que decirlo primero:** el subsistema de delta
**no produce ni un delta** en la colonia, y eso lo destapó un banco de esta fase
midiendo si merecía existir.

---

## 1. La predicción de alcance que disparó, por primera vez, sobre una medida

El v2 declaró antes de medir: *«si el emparejamiento por tabla no baja del 0,60
del de ordenación, U4 no se abre — una escalada a C sobre un 15 % no paga su
propio coste de mantenimiento»*.

**P4 midió 0,8482.** La predicción disparó y U4 quedó fuera del alcance sin
discusión. Es la primera vez en el proyecto que un criterio de alcance escrito
por adelantado decide, en vez de racionalizarse después.

Qué habría costado abrirlo igualmente: la Constitución §2 exige, antes de bajar a
C, descartar **rediseño algorítmico** y **vectorización**, con un oráculo en
Python puro preservado. La tabla densa **es** el rediseño algorítmico, y su
ganancia sobre el camino que sustituye es del 15 %.

*(El v1 citaba §3 para esto, tres veces. §3 es «Runtime normativo»; la escalada a
Nivel C es §2. Corregido.)*

---

## 2. U1 — el lazo de red de la colonia, y el testigo que certificaba el 0,72 %

`games/colonia/red.py` monta el escenario normativo completo: 50 clientes sobre
un `LocalLink`, uno de ellos verificador real y 49 espejos que ejercen el
protocolo sin materializar el mundo.

### Lo que la revisión adversarial midió, y era cierto

`_ClienteVerificador.divergencia` **leía una columna de cinco**. Un servidor que
corrompiera `accion`, `fatiga`, `carga` y `objetivo` —el 80 % del esquema—
producía **0 divergencias de 52**, con el peor error de posición idéntico al del
servidor honesto (0,9903 cm). Reproducido en régimen normativo: **0 de 814**.
Cobertura efectiva de P1 sobre el estado replicado: **0,72 %**.

Y medía la divergencia **una sola vez, fuera del bucle**: un servidor que
entregara 1 de 8 ticks daba también 0 de 52, porque la foto completa del último
tick barre el mundo del cliente y lo deja idéntico.

### Lo que se arregló, y los dos defectos que el arreglo tapaba

El recorrido pasa por `ESQUEMA` entero con tolerancia por tipo de cable
(`pos` 0,011 m por el int16, `fatiga`/`carga` 1e-3 por el float16,
`accion`/`objetivo` igualdad estricta), la divergencia se acumula tick a tick, y
el desglose se publica **por columna**.

Con eso escrito, la campaña de mutantes destapó dos cosas más que ningún test
veía:

1. **El desglose por columna no discriminaba por columna.** La rama «esta fila no
   está» sumaba en las cinco a la vez. Con el bucle reducido a `pos`, el recuento
   seguía dando **50 en las cinco**: un testigo que dice «todo roto» sin haber
   comparado nada. Las filas ausentes van hoy a su propio cubo, `_ausentes`.
2. **Separado ese cubo, el sabotaje de `carga` cayó a 0 divergencias** — y la
   causa no era el testigo. `carga` nace en `np.zeros` y ningún agente la mueve
   en 8 ticks: **ponerla a cero no cambiaba ni un valor**. El sabotaje era vacío
   para `carga` y casi vacío para `accion` (7 de 399 filas tenían algo que
   romper). Se corrompe sumando 1; hoy las cuatro columnas dan **349 cada una**.

Números finales del sabotaje de las cuatro columnas: `_ausentes` 50 · `accion`
349 · `carga` 349 · `fatiga` 349 · `objetivo` 349 · `pos` 0, sobre 8 ticks.
Antes de la revisión, este mismo sabotaje daba **0 de 52**.

### Deuda declarada de U1

- **`_espejo` devuelve la prueba sin las guardas del cliente real**, y afecta a
  **49 de 50 clientes**. `LocalLink()` va sin parámetros: **la única red en la
  que U1 se ha medido es la perfecta**. Está dicho en la cabecera del banco.
- **`marcado` y `columnas` no son dos brazos.** Dentro de `_diff`, 55 llamadas
  con base: elegidas por marca 7.886 (100 %), por columnas 7.886 (100 %),
  **discrepan 0 filas**. El subsistema 56 aporta **cero medido**, no «poco».
- El **1,4479×** que U1 publicó en su primera corrida no reproduce: con 6
  corridas por brazo y orden invertido sale **1,2267 [0,8375..1,4080]**, y el
  rango **cruza 1,0** — en 2 de 6 el brazo «marcado» fue más rápido.

---

## 3. U2 — el emparejamiento por tabla densa

Sustituye la ordenación por una tabla inversa densa, dimensionada al mayor NetId
de la base, que se rellena y se limpia **solo en las posiciones tocadas**.

**P4: 0,8482** (tabla / ordenación, pareado intra-proceso, rondas pares con
inversión de orden). El camino de ordenación se conserva íntegro como **oráculo**
de la identidad byte a byte, y `pairing` es parámetro público del constructor.

### Los dos defectos del banco que hubo que arreglar antes de creer el número

La primera medición de P6 dio **1,0917× — una regresión del 9,2 %**, y era un
artefacto: `una_ronda()` construía 50 codificadores por ronda, y **solo el brazo
de la tabla paga la reserva del scratch**. Montados los escenarios una vez:
**0,9299×**.

Lo encontró `m62` **refutando** mi propia hipótesis de densidad. Y `m62` tenía a
su vez **dos** defectos: el mismo arnés recreando codificadores, y `np.sort(ids)`
regalándole al brazo de ordenación su mejor caso (5,67 µs contra 44,14 µs).
Corregidos los dos, `m62` reproduce y **coincide con P4**: 0,8597 contra 0,8482.

### Deuda declarada de U2, grave

**`_inverse_table` crece con la edad de la sesión, no con lo que ve el cliente**
—que es exactamente lo contrario de lo que su docstring afirmaba—. Se dimensiona
al mayor NetId, y el contador es monótono y jamás reemite. Memoria por
codificador: NetId 600 → 0,01 MB · 1.000.000 → **8,00 MB** · 100.000.000 → **800
MB**; ×50 clientes = 40 GB.

**Latente en la colonia** (el spawn es solo de arranque), inmediato en cualquier
juego con altas — y el codificador es **de motor**, no del juego.

Y el motivo por el que ningún banco podía verlo: **los 4 bancos de U2 congelan el
conjunto de entidades.** Ninguno mueve el contador de NetId.

---

## 4. U3 — el suelo de plataforma, y las puertas que yo mismo aflojé

### El defecto heredado

El suelo del subsistema 55 **no era un suelo**: se recalibraba contra
`median(total)` hasta caer en [0,95..1,05], así que valía lo que el frame **por
construcción**. Medido por el panel: `suelo_iteraciones` iba de 12 a
**753..1594** entre corridas del mismo commit (2,1×), y `sim/suelo` daba mediana
**1,0879** con **0 de 6** por encima del 1,5 que la regla de publicabilidad pide.
La regla no podía cumplirse midiera lo que midiera el motor.

Hoy el bloque hace trabajo **fijo y declarado**: 12 vueltas de dos `ufunc` sobre
30.000 `float32` = 720.000 operaciones por muestra. Separa: cocientes 0,25× y
2,90× → **11,39×**, contra el suelo-espejo que separaba **1,02×**.

### Lo que la revisión midió contra mí, y era cierto

**Las dos puertas de la colonia sí se aflojaron, 1,7–2,1×.** Los umbrales 15,6 y
31,2 salen de dividir por un suelo de **0,1925 ms** que **no tiene corrida
publicada en el repositorio**. El denominador que el código divide de verdad mide
0,3802 ms [0,3076..0,4740] n=31 · 0,3325 [0,2459..0,4480] n=14 · 0,3982 n=4.
Contra 0,1925: **1,69×–2,07×**.

Presupuesto efectivo: 15,6 × 0,3982 = **6,21 ms**, donde la Constitución §4 dice
**3,0**. A 3.000 agentes `partida_ecs_3ms` salía True en **8 de 8** corridas con
`sim_p50` mediana 4,1560 ms = **1,39×** el presupuesto absoluto, un régimen que
suspendía en 8 de 8. La frase «es el mismo presupuesto en otra unidad» era falsa
sobre la máquina que la fase declara.

**Arreglo:** las dos puertas son hoy una **conjunción** —el cociente **y** el
presupuesto efectivo ≤ el absoluto del §4—, y `partida_ecs_presupuesto_efectivo_ms`
se publica al lado del booleano. Un denominador que crece ya no compra margen.

### El mutante que sobrevivió hasta el final, y lo que enseñó

`SUELO_ITERACIONES` de 12 a 50 —una línea— cuadruplica el denominador de las dos
puertas y **pasaba la batería entera con 0 fallos**. Los dos asertos de P7
comprobaban que el suelo es un entero fijo y que no persigue al frame; **ninguno
miraba su valor**. Los «720.000 flops» eran prosa en tres comentarios y dos
entradas de `PUERTAS`, sin nada que los atara al código.

Hoy son `SUELO_MUESTRA = 30_000` y `SUELO_FLOPS = 720_000`, con la identidad
`iteraciones × 2 × muestra == flops` comprobada. Subir el trabajo sin declararlo
rompe el CI; tocar ambos es un diff que se ve.

### Deuda declarada de U3

El suelo volvió a **12 iteraciones fijas**, que es la configuración que la Fase 15
retiró. El expediente de por qué eso no valía sigue escrito dos pantallas más
arriba en el mismo fichero. El defecto del espejo se cambió por el contrario: un
listón corto (`suelo_p50` 0,1848 ms contra un frame de 36,14 ms) que el motor
supera siempre, con la cola relativa **empeorando** (`p99/p50` de 1,90 a 3,25).
Fijarlo a una ventana del orden del frame **normativo** (3,0 ms del §4) queda
pendiente.

---

## 5. P9 — el expediente que la Fase 12 nunca escribió

Rehecho sobre el código de hoy, no sobre el de entonces. La revisión midió que su
afirmación central —«ninguna de las **dieciséis** correcciones está muerta,
comprobado por ejecución, reintroduciendo **cada** defecto»— no tenía la
evidencia que decía tener: la tabla traía **13 filas**, una no era de las 16, y
solo **5** eran reintroducción real (31 %).

**La conclusión era cierta; la evidencia no la sostenía en 4 de 16 casos.** Las
cuatro huérfanas (A3, IBL-2, IBL-4, T3) se reintrodujeron y las cuatro
correcciones están vivas: A3 → 0,202829 m, el mismo dígito que la Fase 12 · T3 →
`assert 0.0 > 10.0` · IBL-2 → 0,17686 contra 0,16139 · IBL-4 → 18,01 % contra un
listón del 5 %.

---

## 6. El hallazgo que ninguno de los cinco frentes buscaba

El banco `m61_vale_el_delta.py` se escribió para responder si el subsistema de
delta merecía existir antes de escalarlo a C. Midió esto:

- **El delta no produce ni un delta en la colonia.** `deltas = 0`; **251 de 301**
  encodes caen al fallback de foto completa.
- Y por eso el criterio de bytes de P1 **no podía fallar**: el fallback
  (`if len(data) >= full_size` → foto) acota `bytes_delta <= bytes_foto` **por
  construcción**. Régimen normativo, 60 ticks: marcado 42.007.412 == columnas
  42.007.412 == foto 42.007.412, **los tres bit a bit**. Desactivando el
  fallback: 1,0014× → NO SUPERADO. **Rango dinámico completo del criterio:
  0,14 %**, aportado por una guarda que U2 no escribió.
- El delta **solo gana con base fresca**. El 8,84 MB/s que la Fase 15 publicó
  como C10 se midió con **B=1**, mientras el §3 declara **B=18 tick-bases**.

Esto no invalida el subsistema, pero sí invalida la afirmación de que la colonia
lo ejercita. **Queda declarado y sin resolver.**

---

## 7. P8 — el registro de puertas por absoluto de tiempo

La revisión coló una puerta por **cinco vías distintas**, todas con EXIT = 0:
indulto por nombre suelto, magnitud `"cuenta"` para un umbral en milisegundos,
denominador de prosa, banco que imprime «CUMPLE», banco fuera de las carpetas
barridas. Y el barrido AST encontró **46 ficheros fuera de los 12** publicando
veredicto con otra palabra.

Cerrado: el indulto es por la pareja **(fichero, constante)**; `constante` y
`fichero` se comprueban **por AST contra el código**, así que una entrada no
puede describir algo que no existe; el conteo de bancos está congelado en 15; y
el nombre de una puerta registrada **solo puede vivir en su fichero**.

Ese último cerró el caso que la revisión había encontrado y que ampliar carpetas
**no arreglaba**: `examples/ecs_cubes.py` publicaba la clave `partida_ecs_3ms`
—el nombre exacto de la puerta de la colonia— **sin imprimir ninguna palabra de
veredicto**, así que el descubridor no podía verla por muchas carpetas que se le
dieran. Renombrada a `ecs_cubes_sim_3ms`.

**Deuda:** `PRESUPUESTO_MS` de `s13_cierre.py` tiene salida **«enmienda»**.
Ejecutada, la puerta da **N = 4.000**; la Constitución §4 declara **~5.000**. A
5.000 el p50 es 3,0922 ms contra 3,0 — falla por 0,0922 con un ruido nulo de
0,7415 (**8,0×** el margen). Lo que hay que decidir es **el número de la
Constitución**, no el de la puerta, y enmendar el documento fundacional es
decisión del director. **Sin decidir.**

---

## 8. La campaña de mutantes, y los cuatro defectos que tenía ella misma

El §2 del v2 declaró normativo: *«todo criterio entra con su mutante en
`benchmarks/m59_mutantes.py`, y el mutante corre antes de dar el criterio por
cerrado»*. La revisión midió que **el fichero no existía**. Ocho criterios
cerrados, cero entradas en el fichero que la propia fase declaró obligatorio.

Creado. Veredicto final: **7 mutantes muertos de 7, 2 controles vivos,
`git status` idéntico antes y después, EXIT = 0.**

Pero llegar ahí exigió arreglar cuatro defectos **del arnés**, y tres de ellos
habrían pasado por cobertura:

| defecto | cómo se veía | qué era |
|---|---|---|
| `games` no vive en `src` | `p1-solo-pos` SOBREVIVE, 0 fallos | `pyproject.toml` declara `packages = ["src/engine", "games"]`; el mutante editaba una copia que **nunca se importó** |
| el worktree no copiaba `examples/` | el test de unicidad fallaba en **todos** los mutantes, control incluido | `git worktree add HEAD` saca el último commit, no el árbol de trabajo — tercera vez que esta trampa cobra |
| `u3-suelo-no-gobierna` era un no-op | SOBREVIVE, 0 fallos | la sonda devuelve 12 y la constante vale 12: sustituir una por otra no cambia nada |
| `p8-nombre-duplicado` apagaba su detector | SOBREVIVE, 0 fallos | mutaba el `assert` en vez del producto; un mutante que desactiva a su detector sobrevive por construcción |

Un arnés que sobrevive por vacío se lee igual que uno que no encuentra nada. Los
dos controles existen exactamente para eso, y **uno de ellos también estaba
invalidado** por la primera trampa: `CONTROL-inocuo` sobrevivía porque su fichero
no se importaba, no por ser inocuo.

---

## 9. Estado térmico y dispersión

Portátil pasivo, **no controlado**, y durante la revisión adversarial **con otros
agentes trabajando en la misma máquina** (worktrees `wt-p9`, `wt16u1`, `wt16u3`
vivos). Deriva medida de `sim_p50` sobre 6 corridas: **1,96×**.

Por eso ningún veredicto de la revisión se apoya en un absoluto de tiempo: todos
son cocientes pareados, recuentos deterministas o memoria. Los cocientes de esta
fase van con IC bootstrap percentil de la mediana pareada (20.000 remuestreos,
semilla fija), que sustituyó a la dispersión poblacional p10–p90 — **esta última
no encoge con n**, y por eso decía lo mismo con 10 muestras que con 1.000.

---

## 10. El CI

`.\scripts\check.ps1 -Hardware` en verde: **1.600 passed · 1 skipped · 4 xfailed**
en 245,96 s, EXIT = 0. La Fase 15 cerró con 1.514; la 16 añade 86 tests.

---

## 11. Lo que queda abierto

| id | qué | por qué no se cerró |
|---|---|---|
| **U4** | escalada a Nivel C del emparejamiento | la predicción de alcance disparó sobre P4 = 0,8482 > 0,60 |
| **U5** | recortado del alcance en el v2 | decisión del director tras el panel |
| `_inverse_table` | crece con la edad de la sesión | grave, latente en la colonia, inmediato con altas |
| el suelo a 12 iteraciones | listón 195,6× más corto que el frame | el espejo se cambió por el contrario |
| el delta sin deltas | 0 deltas, 251 de 301 fallbacks | destapado por un banco de esta fase; nadie lo buscaba |
| `PRESUPUESTO_MS` | salida «enmienda», N = 4.000 contra ~5.000 | **decisión del director**: enmendar el §4 |
| P5 | cubre el 2,7 % de su alcance declarado | 400 paquetes contra 15.000 |
| P6 | reproduce SUPERADO en 2 de 5 corridas | el arreglo del arnés no le dio poder de arbitraje |

**16 de 33 hallazgos de severidad corruptor o grave de la revisión no pasaron por
refutador.** Su gravedad no está arbitrada, y el historial de esta misma revisión
dice que **7 de 7 gravedades arbitradas bajaron**: es razonable esperar que
varios de esos 16 estén sobrevalorados por la misma vía. No se dice que estén
cerrados; se dice que no se midieron.
