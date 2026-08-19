# Fase 17 — informe

**Qué mide el motor hoy que no medía antes**, que es de lo que va esta fase: era
la del instrumento.

**El resultado que manda, y no estaba en ningún criterio:** en esta máquina, a las
escalas que el juego usa, **la puerta que decide el presupuesto no la decide el
motor**. El brazo del cociente —el que compara la simulación contra el suelo— no
llegó a arbitrar **en 48 de 48 corridas** (1,29–2,61 contra un umbral de 3,03).
Lo que mueve el veredicto es la deriva térmica del denominador. La fase deja la
puerta honesta —cuando el suelo se va, dice SIN VEREDICTO— pero la conclusión de
fondo es que **el instrumento tiene más resolución que señal**.

---

## 1. Los dos frentes que se abrieron, y los dos que no

El director eligió tres frentes y el panel retiró dos **antes de escribir una
línea de código**, con número:

| frente | qué pasó |
|---|---|
| **U1 — el instrumento** | Implementado: subsistemas 61 y 62 |
| **U2 — el muro** | Cerrado con expediente: el suelo de su técnica queda **en** el umbral (0,5979–0,6763 contra 0,60), así que el criterio no podía aprobar ni escribiéndolo bien |
| **U3 — subsistema 44** | Retirado: la física llana ya cuesta **10,3388 ms** contra los 3,0 del §4, y `HeightCache` tiene **0 llamantes** — el producto no usa lo que entregaría |

Es la primera fase que retira frentes por medición previa en vez de recortarlos a
mitad de implementación, que es lo que la 12 hizo con este mismo subsistema 44.

---

## 2. Lo que la puerta mide hoy

**Antes**: la regla vivía en tres sitios —`main()`, `veredicto()` y un test con su
propio literal `3.0`—, y `veredicto()` **leía el suelo cero veces**. El sabotaje
que el diseño declaraba —multiplicar el suelo por 4— daba veredictos idénticos.

**Hoy**: una sola función embarcada que las tres llaman, con dos brazos y una
guarda:

```
cociente ≤ 3,03  Y  3,03 × suelo ≤ 3,0 ms        (los dos brazos del §4)
deriva > 1,10  →  SIN VEREDICTO                  (la guarda de validez)
```

La guarda es la corrección del defecto más caro de la fase: la primera versión
metía la deriva **dentro** de la conjunción, lo que subía el techo real del §4 a
`absoluto × 1,40`. Medido sobre 40 corridas: aprobaba **16 de 40** donde la regla
de antes aprobaba **0 de 40**. Con la guarda por encima: **24 SIN VEREDICTO, 16
NO CUMPLE, 0 falsos CUMPLE** — cero aflojamiento.

Y el banco **sale rojo cuando no aprueba**: `rc != 0` en NO SUPERADO y en SIN
VEREDICTO. No tenía ni una rama con rc distinto de 0.

### El número que hay que mirar

`3,0 / 0,9882 = 3,0358`, **redondeado hacia abajo a 3,03**. Hacia arriba, `K ×
referencia = 3,0041 > 3,0`: un umbral derivado redondeado al alza afloja el
presupuesto por el propio redondeo.

---

## 3. Lo que el suelo mide hoy

| | antes | hoy |
|---|---|---|
| Trabajo por muestra | 720.000 flops | **5.760.000** |
| `suelo_p50` in situ | 0,1848 ms | **0,9882** (mediana de 22 corridas, 0,8490–1,3534) |
| Fracción del presupuesto §4 | 6 % | **30–39 %** (ventana declarada [17 %..67 %]) |
| Separación entre 3.000 y 20.000 agentes | — | **2,71–2,90×** (la regla pide ≥ 1,5) |
| Contaminación del frame que mide | sin veredicto desde la Fase 15 | **0,9999 [0,9858..1,0163] — cero** |

**La contaminación es el criterio que más costó, y su primera respuesta era
falsa.** El experimento pareaba frames alternos, y `gameplay` reconstruye la
rejilla **cada 8 frames** con un pico de **+33 %**: con periodo 2, **75 de 76
rebuilds caían en un solo brazo** por aritmética. De ahí salía una «contaminación»
de 1,0599 que no era del bloque. Con periodo **3, coprimo con 8**, la asimetría
desaparece (1,0378 → 0,9999, p = 7,8·10⁻⁵).

Subir el `n` solo habría estrechado el intervalo alrededor del número equivocado
— que es exactamente lo que la fase hizo antes de que la revisión lo midiera.

### Lo que el suelo enseñó de la máquina

Tres números que no pedía ningún criterio:

- **Dispersión intrínseca del suelo: 1,041.** Es el ruido propio con la máquina
  sola.
- **Sensibilidad a contención ajena: ×3,09.** Cinco lazos de CPU llevan el suelo
  de 0,8438 a 2,6058 ms.
- **El suelo no depende de la escala** del frame que acompaña: 0,8817 ms a 2.000
  agentes contra 0,8888 a 20.000, un 0,8 % de diferencia. Eso es lo que hace
  legítimo dividir por él.

La guarda de validez se pone en **1,10** justamente ahí: cubre el ruido propio y
manda a SIN VEREDICTO cualquier corrida con contención. Los tres números que
circularon antes —1,370, 1,824 y 2,500— eran todos **carga**, no máquina.

---

## 4. El trinquete, y por qué el primero no ataba nada

El subsistema 62 sube el trabajo del bloque ×8. Sin nada que lo vigile, eso
**cierra las dos puertas de la colonia en silencio**: la batería seguiría verde
con el motor sin puerta.

La primera versión ataba `SUELO_FLOPS`, que es `iteraciones × muestra × 2` — un
producto, o sea una **hipérbola**. Dos cambios que se cancelan (96→960 y
30.000→3.000) dejan intactos el producto, el ms/Mflop, el suelo de referencia y
los dos umbrales, y **mueven el suelo real ×3,538** con el presupuesto efectivo en
10,52 ms. Por la misma puerta, `float32`→`float64` lo mueve ×2,234 con **0
detectores en 1.590 tests**.

Hoy ata **tres factores**: `SUELO_LLAMADAS`, `SUELO_BYTES_MOVIDOS` y
`SUELO_DTYPE`. Cada mutante muere por su propio aserto, sin cronómetro.

---

## 5. El expediente del §2, que no existía

El derecho a bajar a Nivel C exige un perfilado que descarte el rediseño
algorítmico. **No estaba escrito en ninguna parte del repositorio.** Ahora lo
produce `benchmarks/s18_escalada.py` ejecutando los otros bancos y recogiendo sus
JSON — sin citar un número de un informe.

| camino | fase | publicado | hoy | puerta | ¿paga? |
|---|---|---|---|---|---|
| Lote | 15 | 0,8798 | **0,8766** | 0,25 | no |
| Marcado por entidad | 15 | 0,6640 | **0,6536** | 0,60 | no |
| Tabla inversa densa | 16 | 0,8482 | **0,7353** | 0,60 | no |
| Vectorización del eje de clientes | 17 | 0,6092 (suelo por ablación) | no implementada | 0,60 | no |

Los tres reejecutados **reproducen**. Ninguno paga su peldaño — y «ninguno» se
dice con cuidado: el marcado **cruza la puerta en 3 de 12 medidas** (0,6153
[0,5693..0,6536] contra 0,60), así que lo afirmable es que ninguno paga con
margen, no que ninguno pague nunca.

### Dónde está el coste, arbitrado

| | fracción |
|---|---|
| por llamada | **69,6 % [65,6..70,7]** |
| **por par cliente-entidad** | **30,4 % [29,3..34,4]** |

«El trabajo por par», que da nombre al frente desde la Fase 14, describe el
**30 %** del coste — no el 73 % que aquella fase atribuyó al diff, y tampoco el
9 % que esta fase llegó a publicar antes de que la revisión midiera su arnés. El
factor de exageración propio fue **3,3×**, y venía de una ablación con una base de
20.000 entidades donde el producto tiene **607,5**.

**Lo que queda sin descartar**, con su estimación: reducir el **número** de
llamadas —que no es agrupar, y ninguna fase lo ha atacado— y **retirar el delta**,
que el banco del lazo apunta como el camino más rápido de los tres en la colonia y
cuyo coste nadie ha medido.

---

## 6. Un criterio ajeno que cambió de pregunta

`p99_publicable` pasa de `True` a esto, medido hoy:

| escala | sim/suelo | veredicto |
|---|---|---|
| 2.000 | 0,720 | **False**, estable |
| 20.000 | 2,396 | **SIN VEREDICTO** (cae entre la cola p10 del suelo, 2,3156, y la p90, 3,0095) |

**No se rompió: cambió de pregunta.** Su listón es la cola del propio suelo, así
que al hacer el suelo comparable al frame la pregunta se volvió dura. A 2.000
agentes el motor cuesta **menos que el bloque de referencia** —0,588 contra 0,816
ms— y el `False` es la verdad.

Su `True` anterior se medía contra un listón **195× más corto que el frame**. Eso
no era un aprobado: era la ausencia de pregunta. Queda como deuda **rederivar su
listón**, igual que se rederivaron los umbrales de las puertas.

---

## 7. Lo que la revisión adversarial encontró

**68 hallazgos, 9 corruptores, 14 arbitrados.** Seis se arreglaron dentro de la
fase; el acta completa está en [fase17-revision.md](fase17-revision.md).

Lo que conviene retener no son los defectos sino su forma, porque las cuatro se
repiten en el proyecto:

1. **Un criterio puede medir un artefacto con precisión creciente.** P6 y su
   aliasing de 8 frames: más muestras, intervalo más estrecho, número equivocado.
2. **Atar un producto no ata sus factores.** El trinquete de los flops.
3. **Redondear al alza un umbral derivado afloja el presupuesto** por el redondeo.
4. **Medir con la máquina cargada produce hallazgos falsos.** Cuatro de los seis
   cargos arbitrados cayeron por eso, y la propia fase midió el factor: **×3,09**.

Y una nueva, del lado bueno: **dos refutadores trajeron el arreglo medido** de lo
que confirmaron —la guarda de validez y los tres factores—, con sus mutantes
muertos antes de proponerlo. Es la primera vez que pasa en el proyecto.

---

## 8. Deuda declarada

- **El brazo del cociente no arbitra: 48 de 48 corridas.** La puerta la resuelve la
  deriva del denominador, no el motor.
- **`p99_publicable` necesita rederivar su listón** para el suelo nuevo.
- **P4, P5 y P6 viven en un banco que el CI no corre**, así que una regresión suya
  no rompe nada hasta que alguien lo ejecute.
- **P8, P9 y P10 no tienen mutante**, y está declarado en el arnés para que «7 de 7
  mueren» no se lea como «los diez están cubiertos».
- **54 de los 68 hallazgos no pasaron por refutador.** Su gravedad no está
  arbitrada, y de los 14 que sí pasaron, 6 bajaron o cayeron.
- **El CI no es reproducible bajo carga**: dos criterios —el P6 de red y el C7 de
  la Fase 13— cambian de veredicto según lo que corra al lado. Ninguno lo declara.
- **La regla del `rc != 0` la cumplen 11 de 18 bancos.** Esta fase arregló tres.
- **La recarga en caliente por PNG no cumple el segundo** a 2048²: 6.726,7 ms,
  6,7× por encima. Descubierto al decidir la salida de una puerta que llevaba
  fuera del registro desde la Fase 5c.

---

## 9. Estado térmico y CI

Portátil pasivo, **no controlado**. La fase midió su propia sensibilidad: **1,041**
de dispersión intrínseca y **×3,09** con contención ajena. Ningún veredicto de
este informe se apoya en un absoluto de tiempo tomado con otros procesos encima;
las corridas contaminadas están marcadas como tales en el acta de revisión.

`.\scripts\check.ps1 -Hardware` con la máquina en reposo: **1.617 passed · 1
skipped · 4 xfailed** en 342,32 s, EXIT = 0. La Fase 16 cerró con 1.600.

Campaña de mutantes `m63`: **7 muertos, cada uno por su detector declarado; 2
controles vivos; `git status` idéntico antes y después.**
