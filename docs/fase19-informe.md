# Fase 19 — informe

**La fase de acabado.** Cuatro arreglos y una declaración, ninguna capacidad
nueva. Lo que buscaba: que lo único que falte para tener un juego sea **hacer el
juego**.

**Lo consigue.** Hay un `.exe` de 67 MB que arranca en una máquina sin Python, con
GPU, y una plantilla de la que copiar en un solo fichero. Eso era lo que separaba
«biblioteca» de «aplicación», y ya no está.

**Y su propia revisión adversarial encontró que la quinta pieza —la declaración
que debía cortar el bucle de deuda— se hizo mal.** La entrada 13 cerró «aceptando
el riesgo» un lote de 19 hallazgos sin arbitrar, y dentro había **dos corruptores
de estado**. El criterio de la fase decía, con esas palabras, que **nada que fuera
corruptor de estado se cerraba**. Cerrar sin medir era defendible mientras el
riesgo fuera desconocido; dejó de serlo en cuanto alguien miró, y nadie había
mirado en seis fases.

---

## 1. Lo que entrega, y su número

| frente | qué hace |
|---|---|
| **U1 — el ejecutable** | `colonia.exe`, **67,1 MB en 121 ficheros**, 43,5 s. Arranca fuera del repositorio con `PATH=""`, modo GPU, 1.200 draws |
| **U2 — la plantilla** | `games/plantilla`, **un fichero**, con bucle, sistema, escena, menú **cableado** y guardado |
| **U3 — la UI** | 1.000 widgets pasan de **252,287 ms a 0,546**. **×462** |
| **U4 — el marcado** | Un `modified` desalineado pasaba mudo con **el 25,7 % del cliente mal, permanente**. Hoy se caza y se cura solo |
| **U5 — la deuda** | 24 entradas cerradas por declaración, **2 reabiertas por su propia revisión** |

---

## 2. U1 — el ejecutable, y el fallo que destapó

Tres orígenes de binario nativo, y PyInstaller no encuentra ninguno solo: `wgpu`
(8,7 MB en un `resources/` que no es paquete), `glfw`, y **la del propio motor**.
Las rutas se resuelven en tiempo de construcción y no se escriben a mano: una ruta
a mano se queda obsoleta al actualizar la rueda, y el fallo aparece en la máquina
del jugador.

**El hallazgo del frente no estaba en el plan:** si `motor_native.dll` no viaja, el
motor **no revienta** — degrada al camino de numpy y sigue. Mi primer test
intentaba detectarlo cronometrando la física y **no cazaba nada**: medido con la
`.dll` fuera del bundle, la degradación a 2.000 agentes es **×1,36** en física y
×1,66 en el frame, y el ruido de un portátil pasivo se come eso.

Se arregló por donde debía ir: **la colonia publica `nativo` en su JSON**. Es
exacto, no depende de la máquina, y sirve fuera del test — el informe de un jugador
con el juego lento deja de ser indistinguible del de uno con la máquina ocupada.

---

## 3. U3 — la UI, y una medición mía que mentía

`add` recompilaba los seis arrays enteros en cada alta: construir n widgets costaba
n recompilaciones de n elementos.

| widgets | antes | hoy |
|---|---|---|
| 200 | 10,580 ms | — |
| 1.000 | **252,287 ms** | **0,546 ms** |

**Mi primera medición era falsa**: cronometraba solo el bucle de altas y daba
0,099 ms, pero con la compilación diferida eso mide que el trabajo **se movió**, no
que se quitó. Con la primera consulta dentro del cronómetro son 0,546.

**Y el test del reloj fallaba con el código sano.** Comparaba 200 con 1.000, y a
0,129 ms el coste fijo domina. Reescrito sobre un tramo de ×16 —250 a 4.000, donde
lo lineal da 16 y el n² da 256—: el sano da **6,80–16,24** y el mutante **159,75**.

---

## 4. U4 — el corruptor, y mi propia corrección que era otro defecto

Con `modified` desalineado por orden, **el 25,7 % de las entidades le quedaban mal
al cliente**, para siempre, sin excepción ni contador. La comprobación existía
desde la Fase 16 y estaba **apagada por omisión**, que para este defecto es lo
mismo que no tenerla.

Hoy va **muestreada y encendida siempre**, una de cada 64, y al cazarla el
codificador **deja de fiarse del marcado** y compara columnas: correcto y más
lento. El cliente pasa de 257 entidades mal a **cero**.

**Pero mi criterio era simétrico, y eso habría llegado a producción.** Comparaba
los dos conjuntos con `!=`, y las dos discrepancias no son la misma cosa:

- **cambió y no está marcado** → el cliente se queda viejo. Es el defecto.
- **está marcado y no cambió** → se manda de más. **Es legal**, y es exactamente
  lo que la colonia hace: `marcar_todo` escribe la columna entera porque tres de
  sus cinco sistemas usan `ufunc` y no saben quiénes cambiaron.

Reproducido: **la marca ancha apagaba el subsistema 56 en la primera comprobación,
con cero entidades mal en el cliente**, y el aviso acusaba al juego de un defecto
que no tenía. Quedarse apagado cuesta **+38,6 %** en la ruta de codificación.

Y la colonia no lo destapaba por un margen de **exactamente cero filas** —hoy el
100 % de su conjunto de interés cambia cada tick— con el banco que lo habría visto
corriendo **60 ticks, cuatro por debajo del primer muestreo**.

Otras tres del mismo frente, todas de la revisión: la **ruta del oráculo no
comprobaba nada** (70 de 200 entidades mal con `marking_checks = 0`); el
**reintento que el aviso prometía era imposible**, porque una vez apagado el
llamante ya no entraba en la rama que comprueba; y **la latencia publicada estaba
mal por un factor 64** — son 3,25 s, no «menos de un tick».

---

## 5. U5 — la declaración, y por qué se hizo mal

El objetivo era cortar un bucle real: las fases 16, 17 y 18 fueron íntegramente de
instrumento y la deuda crecía más rápido de lo que se cerraba, porque **medir mejor
descubre más cosas que medir**. Con la lista abierta siempre iba a haber una fase
siguiente «necesaria».

**24 entradas cerradas por declaración, con su motivo fila por fila. Y dos mal.**

Dentro de la 13 había esto, confirmado por ejecución:

- **CABLE-6.** `WireSchema.pack` no valida rango antes de `astype(int16)`. Con el
  esquema **exacto** de la colonia: **400,00 m → −255,36 m**, 5.000 → −242,88.
  Cero excepciones, cero contadores. Latente hoy solo porque el mundo de la colonia
  es ±110 m: **cualquier juego con mundo > 327,67 m corrompe posiciones en
  silencio.**
- **LAZO-6.** `Server.advance` no guarda contra NaN ni inf. Tras **un solo**
  `advance(nan)`, los 5 de 5 siguientes lanzan y el tick queda congelado. **El
  servidor no vuelve a tickear jamás.**

Las dos están hoy como entradas **47 y 48**, con su número. Las **13 y 29 vuelven a
estar abiertas**.

**Y cinco motivos más eran falsos o incompletos**, medidos por la revisión: la 3
decía que `poll()` corre «fuera del frame crítico» y corre dentro; la 14 declaraba
el defecto **en el mismo texto que lo cerraba**, que es circular; la 26 respondía a
media frase; la 32 daba por desaparecido un efecto que sigue en **~15–19 %**; y la
39 citaba 6.726,7 ms que era **aritmética, no medición** — extrapolado bien son
7.632–8.551, o sea **7,6–8,6×** por encima del segundo y no 6,7×.

El recuento también estaba mal: **24 cerradas, no 27**.

---

## 6. Lo que la revisión adversarial encontró

**Tres revisores, ~40 hallazgos, 5 bloqueantes.** Y una lección que vale más que la
lista, porque es la primera vez que el proyecto la ve en esta forma:

**Los tres bloqueantes de código eran correcciones mías que introducían un defecto
nuevo.** El criterio simétrico de U4, el techo por cociente de U4 en la Fase 18, el
test del ejecutable que aprobaba un bundle obsoleto. No son descuidos de
implementación: son **arreglos que parecen correctos porque atacan el defecto real
y fallan por el otro lado**. Un detector que caza el defecto y también el
comportamiento legítimo se lee exactamente igual que uno bueno hasta que alguien lo
ejecuta contra el código sano.

Las otras formas, ya conocidas y repetidas otra vez:

1. **Un test que no mata a su mutante.** Séptima y octava vez: el de `clear` de U3
   y tres de los de la plantilla —quitar el único sistema del juego, no correr un
   solo frame, anular el `dt`— sobrevivían porque el test miraba que la salida
   contuviera dos palabras.
2. **Un guardián ciego por donde no se miró.** El trinquete del idioma, otra vez:
   la Fase 18 arregló su punto ciego con las mayúsculas y la 19 metió **seis
   identificadores en castellano** que no cazó porque sus raíces no estaban en la
   lista.
3. **Un número publicado que no produce nada.** El 4,17× del docstring de U3.

---

## 7. Los criterios, uno a uno

| criterio | veredicto |
|---|---|
| `P1` — hay un ejecutable que arranca sin Python | **Cumplido**, y verificado fuera del repositorio con `PATH=""`. La primera versión del test **aprobaba un bundle obsoleto**; hoy el bundle lleva sello del árbol y el test falla si no cuadra |
| `P2` — la plantilla arranca y añadir un sistema cuesta un fichero | **Cumplido**, verificado por el revisor copiándola y añadiendo un sistema. Pero su menú **no estaba cableado** y el botón «Cargar» lanzaba siempre: las dos cosas arregladas dentro de la fase |
| `P3` — la UI deja de ser cuadrática | **Cumplido**: 6,80–16,24 contra un listón de 48 y un mutante de 159,75 |
| `P4` — el desalineamiento deja de pasar mudo | **Cumplido**, tras rehacer el criterio: la primera versión apagaba el 56 con el marcado correcto |
| `P5` — la deuda de instrumento queda declarada, y **nada que sea corruptor se cierra** | **INCUMPLIDO Y CORREGIDO DENTRO DE LA FASE.** Es el resultado que manda de este informe |

---

## 8. Deuda declarada

- **17 entradas vivas**, y ninguna es instrumento: capacidades que faltan, la
  tensión C10/C14, tres corruptores potenciales (12, 47, 48), el alcance de
  seguridad, dos decisiones del director y cuatro detalles del motor.
- **Quedan 17 hallazgos sin arbitrar de la Fase 13 y 41 de las 14/15/16.** Ahora se
  sabe que ese lote no es inocuo: dos de los primeros dos que se miraron eran
  corruptores.
- **El bundle no lleva `sounddevice`** —no está instalado ni declarado, y es la
  entrada 4 de la lista blanca del §2—, así que el audio del ejecutable está sin
  ejercer. Deuda anterior a esta fase.
- **La plantilla no publica `nativo` en su `.exe` propio** hasta que alguien lo
  construya; el sello lo cubre para la colonia.
- **`_datos_nativos()` solo recoge `*.dll`**: en Linux o macOS no recogería nada, y
  el script no lo dice.

---

## 9. Estado térmico y CI

Portátil pasivo, **no controlado**, con la CPU a **1.298 de 1.498 MHz (87 %)** y
tres revisores en paralelo durante la revisión: la carga fue del **13 % al 76 %**.
Ningún cociente de este informe se publica sin su control nulo, y los que la carga
no dejó arbitrar están marcados como tales por quien los midió.

`.\scripts\check.ps1 -Hardware` con la máquina en reposo: **1.668 passed · 1
skipped · 4 xfailed** en 248,22 s, **EXIT = 0, «CI local: todo verde»**. La Fase 18
cerró con 1.646. `ruff` limpio.

**Y el primer CI de cierre falló, por lo correcto.** El sello detectó que el
ejecutable era de un árbol anterior. Eso obligó a la tercera versión de esa guarda:
si el bundle no está al día, **el test lo construye** (~40 s, solo con
`--hardware`). Las dos anteriores eran malas por el mismo motivo con distinta
forma: saltarse el test dejaba el CI verde sin ejecutable, y fallar dejaba el CI
dependiendo de que alguien se acordara. Una puerta que exige memoria humana no es
una puerta.
