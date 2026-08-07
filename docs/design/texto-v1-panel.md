# Síntesis del panel de diseño — Fase 9 (`docs/design/texto-v1.md`)

## Veredicto

**ACEPTADO CON ENMIENDAS. La fase tiene salida: §4.1 se resuelve por el camino (c) y lo he construido entero —42 glifos, 46 líneas de datos de trazos, 169 líneas de fichero, `import numpy` y nada más—, y cubre el alfabeto completo del HUD real del slice (34 de 34 caracteres, «fuera de la fuente: ninguno»).** La pregunta que podía matar la fase está contestada con código ejecutado, no con estimación: no hace falta tocar la lista blanca, no entra un binario opaco en el repo y el atlas cuesta 4,08 / 6,56 / 9,94 / 29,04 ms **una vez** a celda de 16 / 24 / 32 / 48 px.

Lo que el panel ha encontrado no es que el enfoque esté mal: es que **el criterio A —el único criterio numérico de la fase— está roto en sus dos cláusulas, y el documento no contiene la prescripción de la que depende que funcione.**

Los tres números que deciden, ejecutados por mí en banco propio:

1. **`pluma + avance/2` no puede ser el referente, y no es cuestión de umbral.** Sobre 12 cadenas del HUD real, a 16/24/32 px y con las dos reglas de asignación de tinta que caben: cociente F(i)/nulo **p50 0,56–0,99**, **0 de 12 rondas** alcanzan el 2× de la regla de la Fase 7, y **12 de 12** corrupciones quedan por debajo de la tolerancia que el nulo obliga. En 6 de 12 rondas el texto **corrupto puntúa mejor** que el correcto. No existe umbral que salve esa formulación.
2. **La prescripción ausente que decide el criterio no es el referente: es la REGLA DE ASIGNACIÓN de tinta a glifo, que el documento no menciona en ninguna parte.** Con la banda `[pluma, pluma+avance)` que §4.5 implica, el suelo del nulo es **3,06–6,16 px** y el mejor referente caza F(i) en 5–7 de 12. Con la caja del glifo leída de las métricas, el mismo referente y la misma imagen dan nulo **0,70–0,78 px (máx 1,06)** y cazan F(i) en **12 de 12, con cociente p50 7,79 / 13,25 / 16,20×**. Una frase que el diseño no tiene mueve el instrumento entre «no discrimina» y «discrimina por 16×».
3. **La cláusula de manchas la falla un render perfecto en cuanto la cadena lleva `:` o `%`**, que es exactamente lo que un HUD lleva: **6 de 6 cadenas a 16, 24, 32 y 48 px**. Sustituida por la suma de componentes esperadas de la tabla de métricas, pasa **6/6 y 12/12** a esos mismos tamaños. Y por debajo de ~14 px no discrimina nada y además **no es monótona**: 9→20, 10→22, 11→12, 12→15, 13→11, 14→12.

Lo que **no** ha caído: los dos hallazgos marcados «refunda-la-fase» que pretendían que el instrumento fuese irreparable. **El referente analítico no es un espejo, y lo he demostrado con el defecto inyectado**: contra una celda del atlas espejada en x, el centroide analítico separa **7,81×, 12/12 rondas**, mientras la tabla de offsets rasterizados —el espejo de verdad— da **1,00×, 0/12**. Y **la mezcla alfa de la RHI no hace falta**: el texto se compone en el fragment shader contra un panel opaco, que es literalmente la «etiqueta, panel, barra» que §3 ya declara.

---

## Hallazgos confirmados

Marco con **[S]** lo que reproduje yo mismo, en banco propio, sin abrir ventana y sin tocar la GPU. Mi banco no comparte una línea con el de ninguna lente: fuente de trazos propia (42 glifos, 207 segmentos), rasterizador de campo de distancias propio, union-find propio, tabla de métricas propia.

### C1 — El camino (c) existe, cabe en numpy y cubre el HUD real. **§4.1 tiene salida** `[S]`

**Gravedad: es la respuesta a §8, «si ninguno de los cuatro caminos convence, la fase se replantea».** Convence. Ejecutado:

```
=== V0.1 se lee? ASCII art de 'SIM P50 1.07 MS' a 24 px/em ===
   [verificado ANTES de medir nada: la cadena se lee]

=== V0.2 alfabeto y tabla de metricas ===
glifos definidos: 42
cc != 1: {' ': 0, '%': 3, ':': 2}

=== V0.4 cuenta de lineas del camino (c) ===
datos de trazos: 46 lineas, 42 glifos, 207 segmentos
fichero entero (datos + metricas + rasterizador + ascii): 169 lineas no vacias
dependencias importadas: numpy y os. Nada mas.

HUD del slice: 12 lineas, 205 caracteres, 176 glifos con tinta, alfabeto usado 34
caracteres fuera de la fuente (c): ninguno
```

**La tabla de costes de §4.1 está mal por un factor 3 y en la dirección que refuerza el sesgo declarado**: el documento estima «~150 líneas de trazos + ~150 de rasterizado» y son 46 + ~90. Y el coste de arranque, medido:

```
  celda  16 px: atlas 128x96   p10/p50/p90 =  3.70/ 4.08/ 5.43 ms   R8 = 12.288 B
  celda  24 px: atlas 192x144  p10/p50/p90 =  5.89/ 6.56/ 8.35 ms   R8 = 27.648 B
  celda  32 px: atlas 256x192  p10/p50/p90 =  8.96/ 9.94/11.98 ms   R8 = 49.152 B
  celda  48 px: atlas 384x288  p10/p50/p90 = 25.55/29.04/29.67 ms   R8 = 110.592 B
```

**Dedupe:** L1 midió lo mismo por el camino de contar líneas (107 para (c), 55 para (b), 101 para el parser TTF hasta contornos) y añadió el dato de proceso que su refutador no tocó y que sí decide el §6: lo caro de **(d)** no es el parseo —101 líneas de `struct`, 397 de las 477 fuentes de `C:\Windows\Fonts` parseadas— sino **teselar cuadráticas y un rasterizador de RELLENO con regla de winding**, que (c) no necesita porque los trazos no tienen interior. El argumento «300–500 líneas de parser» que §4.1 usa hoy es falso y un revisor lo tumba en una tarde. El argumento correcto es el relleno.

### C2 — La cláusula 1 del criterio A no puede cazar F(i) con `pluma + avance/2`, a ningún tamaño y con ninguna regla de asignación `[S]`

**Gravedad: refunda-la-fase (en el instrumento).** Tres lentes llegaron a esto por caminos distintos (L3 «el texto correcto puntúa peor que el saboteado», L4 «separación 0,8583×, y ≥1× es imposible por construcción», L5 por el lado del `discard`). Es un solo hallazgo. Control nulo publicado antes: mi banco es determinista, `max|dif|` píxel a píxel entre dos renders idénticos = **0,000e+00**, luego el cociente nulo/nulo es 1,0000 exacto y no hay ruido térmico que declarar.

```
##### REGLA DE ASIGNACION DE TINTA A GLIFO: banda (lo que implica §4.5)
 px_em=16
  ref pluma+avance/2      nulo p50= 3.5956 max= 6.8727 px | coc p10/p50/p90= 0.53/0.84/1.08 | >=2x: 0/12 | F(i) bajo la tolerancia: 12/12
 px_em=24
  ref pluma+avance/2      nulo p50= 5.1779 max=10.3065 px | coc p10/p50/p90= 0.53/0.99/1.20 | >=2x: 0/12 | F(i) bajo la tolerancia: 12/12
 px_em=32
  ref pluma+avance/2      nulo p50= 7.1784 max=13.7786 px | coc p10/p50/p90= 0.56/0.96/1.34 | >=2x: 0/12 | F(i) bajo la tolerancia: 12/12

##### REGLA DE ASIGNACION: caja del glifo de las metricas
 px_em=16  ref pluma+avance/2  nulo p50= 6.9497 max= 6.9558 px | coc 0.42/0.56/1.02 | >=2x: 0/12 | bajo la tolerancia: 12/12
 px_em=24  ref pluma+avance/2  nulo p50=10.4272 max=10.4288 px | coc 0.41/0.56/0.98 | >=2x: 0/12 | bajo la tolerancia: 12/12
 px_em=32  ref pluma+avance/2  nulo p50=13.9024 max=13.9112 px | coc 0.41/0.56/0.99 | >=2x: 0/12 | bajo la tolerancia: 12/12
```

**Cero de treinta y seis casos.** El cociente p50 por debajo de 1,00 significa que el texto corrupto puntúa mejor que el correcto en la mitad de las rondas. La razón es estructural y no depende de la fuente: el centroide de tinta depende de la **forma** del glifo, `avance/2` no sabe nada de la forma, y la dispersión natural entre formas se traga entero el desplazamiento que F(i) produce. **§5-F(i) queda sin guarda si el criterio A se escribe como está.**

**Corrección de magnitud a las tres lentes.** L3 publicó rango de offset 3,763 px a 16 px y su refutador 5,807; L4 publicó separación 0,6171× y su refutador 0,8583×. Mi banco da nulo máximo 6,87 px con banda y 6,96 px con caja a 16 px, y cociente p50 0,56–0,84. **Los tres bancos discrepan en el número y coinciden en el hecho.** Lo normativo es el hecho; ningún absoluto de esta familia lo es.

### C3 — La prescripción que decide el criterio A no está en el documento: la regla de asignación de tinta a glifo `[S]`

**Gravedad: refunda-la-fase (en la prescripción).** Éste es el hallazgo que ninguna lente tenía completo. L3 lo rozó por el lado del kerning («el diseño no dice en ningún sitio cómo se asigna un píxel de tinta a un glifo cuando dos cajas se solapan») y lo declaró un ruido de 0,77 px. **No es un ruido: es la variable dominante del instrumento**, y se mide sin kerning ninguno, con la fuente monoespaciada, porque el trazo se sale de la pluma por la izquierda media anchura y la banda del vecino se lo come.

Misma imagen, mismo referente, misma corrupción, cambiando **solo** la regla de asignación:

```
 px_em=16  ref centroide ANALITICO
   banda  nulo p50=3.0646 max=8.3610 px | coc p10/p50/p90= 1.13/ 2.26/ 3.09 | >=2x:  7/12 | F(i) bajo la tolerancia: 12/12
   caja   nulo p50=0.7809 max=0.9509 px | coc p10/p50/p90= 4.54/ 7.79/13.79 | >=2x: 12/12 | F(i) bajo la tolerancia:  0/12
 px_em=24
   banda  nulo p50=4.6050 max=10.2269 | coc 1.29/ 1.83/ 2.87 | >=2x:  5/12 | bajo la tolerancia:  5/12
   caja   nulo p50=0.7581 max= 0.9881 | coc 8.80/13.25/14.52 | >=2x: 12/12 | bajo la tolerancia:  0/12
 px_em=32
   banda  nulo p50=6.1551 max=17.0319 | coc 0.94/ 1.57/ 2.86 | >=2x:  5/12 | bajo la tolerancia: 12/12
   caja   nulo p50=0.6955 max= 1.0593 | coc 9.64/16.20/21.93 | >=2x: 12/12 | bajo la tolerancia:  0/12
```

**El suelo del nulo cae de 6,16 px a 0,70 px —factor 8,8×— y el criterio pasa de cazar 5 de 12 a cazar 12 de 12, con margen de 7,8× a 16,2×.** Con la caja de las métricas ensanchada media anchura de trazo, las cajas de glifos contiguos **no se solapan por construcción** (0,646 em contra 0,714 em de avance), así que la regla es exacta, no aproximada.

Esto además **resuelve la disputa entre L3 y su refutador sobre si existe referente falsable**: existe, pero L3 lo buscaba con la asignación equivocada y por eso concluyó que no. El referente y la asignación son una sola decisión.

### C4 — El referente analítico **no** es un espejo, y la tabla de offsets rasterizados **sí** lo es `[S]`

**Gravedad: alta. Confirma la REFUTACIÓN del hallazgo «refunda-la-fase» de L3.** L3 alegó que la única versión de E1 que caza F(i) es el espejo de la Fase 8, y propuso como chequeo barato «si el nulo sale <0,1 px, el instrumento firma su propio certificado». Su refutador demostró que ese chequeo es el criterio equivocado. **Lo reproduje con el defecto inyectado, que es la prueba correcta**: un espejo se define porque **cancela** los defectos del sistema que verifica, no porque su nulo sea pequeño.

Defecto D3 = la celda del atlas se escribe espejada en x (la `N` sale `И`). El espejo se **recocina** con el atlas defectuoso, que es lo que hace un verificador circular; el referente analítico no puede recocinarse porque sale de la geometría de diseño.

```
=== PRUEBA DEL ESPEJO: D3 = celda del atlas espejada en x, 24 px ===
  ref centroide ANALITICO        nulo p50=0.7581 | D3 p50=5.8242 | coc p50= 7.81x | rondas>=2x: 12/12
  ref tabla RASTERIZADA (espejo) nulo p50=0.6691 | D3 p50=0.6724 | coc p50= 1.00x | rondas>=2x:  0/12
```

**1,00× exacto y 0 de 12.** El espejo es ciego al defecto por construcción. Y el detalle que mata el chequeo que L3 proponía: sobre F(i) **las dos referencias funcionan igual de bien** (mi tabla rasterizada da incluso cocientes ligeramente mejores, 9,24× contra 7,79× a 16 px). Es decir, **F(i) no distingue un instrumento honesto de un espejo; solo lo distingue un defecto inyectado en el rasterizador.** Eso es una prescripción para el criterio A que ni la lente ni el documento tienen.

Y el nulo bajo no delata nada: el del referente analítico (0,70–0,78 px) y el del espejo (0,46–0,67 px) son del mismo orden. **El chequeo que L3 propone, aplicado, tiraría la única referencia que funciona.**

### C5 — La cláusula 2 del criterio A la falla un render correcto en cuanto la cadena lleva `:` o `%` `[S]`

**Gravedad: refunda-la-fase.** Cuatro lentes independientes (L1, L3, L4, L5) lo encontraron. Es un solo hallazgo y lo reproduje entero, con 8-conexión y umbral de tinta 0,5:

```
=== cadenas SIN glifos multi-componente (12 del HUD) ===
 tam   literal FALLA   tabla FALLA
   12      12/12          12/12
   16       0/12           0/12
   24       0/12           0/12
   48       0/12           0/12

=== las 6 cadenas que llevan ':' y '%' (el HUD real los lleva) ===
   16   literal FALLA 6/6      tabla FALLA 0/6
   24   literal FALLA 6/6      tabla FALLA 0/6
   32   literal FALLA 6/6      tabla FALLA 0/6
   48   literal FALLA 6/6      tabla FALLA 0/6
  detalle a 32 px (manchas / no vacios / sum(cc)):
   FPS: 60                    7   6   7
   GC: 0.92 MS (99.8%)       19  16  19
   CPU: 100%                 11   8  11
   DESTINO: 99.4%            16  13  16
```

**El criterio literal suspende al sistema sano siempre que la cadena tenga un glifo de más de un trazo, y todo HUD los tiene.** La sustitución por la suma de componentes esperadas de la tabla de métricas acierta **6/6 y 12/12** a los cuatro tamaños.

Dos cosas más, medidas, que ninguna lente tenía juntas:

```
 monotonia del conteo con el tamano, 'SIM P50 1.07 MS' (sum(cc)=12), conn=8:
  9->20 10->22 11->12 12->15 13->11 14->12 15->12 16->12 ... 40->12

 conectividad 4 contra 8, MISMA imagen:
   px=12  conn4= 54  conn8= 15
   px=16  conn4= 45  conn8= 12
   px=20  conn4= 12  conn8= 12
   px=32  conn4= 12  conn8= 12
```

**La conectividad vale un factor 3,6×–3,75× y el criterio no la declara.** Y por debajo de ~14 px el conteo ni acierta ni es monótono (11→12, 12→15, 13→11), o sea que no admite umbral en esa banda. **Hay un cuerpo mínimo verificable y hay que escribirlo.**

**Resolución de la disputa L1 / L3 / L4, que es lo que el panel necesita.** El refutador de L3 midió que el conteo topológico derivado del contorno **falla 12/12 a todos los tamaños** en su fuente y concluyó que hay que borrar E2 en cualquiera de sus formas; L1 y L4 midieron que la tabla **acierta**. Los dos tienen razón sobre su propia fuente: **el conteo esperado por glifo es un dato de la fuente que hay que VERIFICAR contra el render sano al tamaño declarado, no derivar y dar por bueno.** En mi fuente la unión de segmentos a distancia ≤ anchura de trazo acierta 42/42; en la de L3 no. Por eso la enmienda no puede decir «se deriva del contorno»: tiene que decir «se declara en la tabla y se verifica».

### C6 — Los criterios B y E los pasa el sistema que no dibuja nada `[S] parcial`

**Gravedad: media (corregida desde «alta» por su refutador, y acepto la corrección).** No lo re-ejecuté: es tautología —cero es constante, y un atlas nunca construido tiene cero regeneraciones— y el refutador de L4 ya midió lo que importaba, que es el alcance. Ejecutado por él: de las tres variantes rotas (`vacio`, `sin_draw`, `atlas nunca`), **0 de 3 quedan sin cazar por el panel completo**, porque el criterio A cláusula 2 y el criterio G las suspenden. **B y E no son ciegos en conjunto; son redundantes por separado**, y arreglarlo es gratis.

```
sano:      B_draws [1,1,1] B_instancias [9,86,858] B_tinta [146,1455,14511] | E_generaciones_totales 1
vacio:     B_draws [1,1,1] B_instancias [0,0,0]    B_tinta [0,0,0]          | PASA B tal como esta escrito
sin_draw:  B_draws [0,0,0] B_instancias [0,0,0]    B_tinta [0,0,0]          | PASA B tal como esta escrito
atlas nunca: E_regeneraciones 0  E_generaciones_totales 0  E_tinta_atlas 0.0 | PASA E tal como esta escrito
```

Yo aporto la mitad que falta y que sí es mía: **F(iii) sí separa limpio con el estadístico de tinta**, medido sobre 12 cadenas a 16 y 24 px — tinta sano p50 605,1 y 1.363,4; F(iii) **0,0 exacto**. Y **F(ii) lo caza el conteo de manchas por 14,50×, 12/12 rondas.** Las dos corrupciones fáciles están cazadas con margen; la difícil es F(i) y solo la caza C3.

### C7 — El eje que decide el coste del overlay no es inmediato/retenido: es por-widget contra una pasada por frame `[S]`

**Gravedad: alta.** L2 y L5 lo encontraron por separado; es un solo hallazgo. Protocolo pareado intra-proceso, 41 rondas, 30 repeticiones, inversión de orden intra-par, salida verificada **antes** de cronometrar (`maxdif x = 1,528e-13`, y = 0, códigos idénticos), GC desactivado, BLAS a 1 hilo. **Y con el control positivo que la lección de la Fase 8 obliga, publicado antes:**

```
=== CONTROL NULO ===
  una_pasada vs una_pasada  A=0.0414 B=0.0409 ms | coc p10/p50/p90 = 0.750/1.002/1.309 | min/min=1.0065

=== CONTROL POSITIVO POR CONSTRUCCION: cual es el suelo de deteccion? ===
  trabajo 1.165x (+25 %)  coc 0.943/1.089/1.460 | min/min=1.0879  -> NO SEPARA
  trabajo 1.403x (+50 %)  coc 1.147/1.241/1.698 | min/min=1.2412  -> SEPARA
  trabajo 2.000x (+100 %) coc 1.121/1.497/1.992 | min/min=1.5006  -> SEPARA
  trabajo 4.000x (+300 %) coc 1.814/2.518/4.115 | min/min=2.6303  -> SEPARA

=== una llamada por widget contra UNA pasada por frame ===
  A=una_pasada 0.0441 ms  B=por_widget 0.1879 ms | coc 1.980/4.163/6.045 | min/min=4.1730
  delta absoluto p50 = +0.1439 ms = 9.6 % de la partida «resto» (1,5 ms p99)

=== bucle PYTHON PURO contra una pasada de numpy ===
  A=una_pasada 0.0428 ms  B=bucle_python 0.0939 ms | coc 1.138/2.069/2.440 | min/min=2.0825
  el bucle python cuesta 0.0939 ms = 6.3 % de la partida «resto»
```

**El suelo de detección demostrado de mi banco está entre 1,165× (no separa) y 1,403× (separa).** Todo lo que publico por debajo de ~1,4× queda declarado como indistinguible, no como cero. El efecto por-widget (4,16×) está tres veces fuera de ese suelo.

**Corrección de magnitud a las dos lentes, en direcciones opuestas.** L2 publicó 1,6918 ms de coste por-widget y «113 % de la partida»; su refutador midió 0,52–0,81 ms y 35–54 %; L5 publicó 446 µs y 29,8 %, y su refutador 1.744 µs y 116 %. **Mi HUD real —12 líneas, 176 glifos con tinta— cuesta 0,188 ms por-widget, o sea el 12,5 % de la partida, con un delta sobre la vía buena de 9,6 %.** Las cuatro cifras difieren hasta 9×. Lo que sobrevive es el cociente, que en los tres bancos está entre 3,7× y 8,7×, y **el hecho de que el efecto vive en el coste fijo por llamada de numpy con lotes de 15 elementos, no en el modo inmediato**: el bucle Python puro sobre los mismos 176 glifos cuesta 0,094 ms y cabe holgadamente. **Ningún absoluto de esta familia es normativo.**

### C8 — El coste marginal del SDF es indistinguible de cero, pero el rasterizador que el documento nombra no es el que lo regala `[S]`

**Gravedad: alta, y cierra §8.** Medido con el mismo protocolo pareado y contra el suelo de detección de C7:

```
  sinSDF vs conSDF (celda 24): coc p10/p50/p90 = 0.756/1.210/1.341 | min/min=1.0341
```

**1,03–1,21× contra un suelo de detección demostrado de 1,40×: indistinguible de cero, y así se escribe, no «cero».** Es la corrección que el refutador de L1 exigía y la acepto: él midió 0–6 % con min/min y un suelo del 20 %; yo mido 3 % con un suelo del 40 %. Compatibles.

La razón estructural es que un rasterizador de **campo de distancias** calcula `d` y de ahí salen las dos cosas: cobertura `clip(0,5 + (hw − d)·px)` y SDF `hw − d`. **Pero §4.1 no dice «campo de distancias»: dice «rasterizador de SCANLINE propio en numpy», y con scanline el SDF NO es el array intermedio.** El refutador de L1 midió además que el scanline honesto es **1,6–2,3× más caro** en numpy (min/min 0,4263 / 0,4402 / 0,5638), con salida verificada (IoU p10/p50/p90 = 0,970/0,984/1,000). **El SDF solo es gratis si §4.1 cambia de rasterizador, y el rasterizador que lo regala es además el barato.** Mi implementación de C1 es de distancias, y es la que produce los 4–29 ms de atlas.

Consecuencia sobre el criterio E: el atlas se construye **una vez** a un tamaño base y todos los cuerpos salen de él, lo que hace `regeneraciones_de_atlas = 0` trivial y elimina el argumento de coste a favor de (b).

### C9 — La RHI no sabe mezclar alfa, y no le hace falta `[S]`

**Gravedad: media (corregida desde «refunda-la-fase»; acepto la refutación).** La premisa la verifiqué en la fuente y es cierta al dígito:

```
$ grep -rni "blend" --include=*.py --include=*.wgsl src/ games/  ->  0
src/engine/rhi/_wgpu.py:820   "targets": [{"format": f.value} for f in desc.color_formats],
PipelineDesc: shader_wgsl, vs_entry, fs_entry, vertex_layouts, bind_layouts,
              color_formats, depth, topology, cull, label   (sin 'blend')
```

Sin clave `blend`, WebGPU deja la mezcla desactivada. Pero la consecuencia que L5 derivaba —«el SDF pierde su razón de ser, el umbral del criterio A queda fijado por la plataforma en ≥0,8 px, y hay que elegir entre alias o tocar L0»— está refutada por medición de su refutador y por construcción: **el quad de glifo emite `mix(color_panel, color_tinta, cobertura)` y sobrescribe.** No hace falta mezcla del pipeline y el borde suave llega a pantalla. Medido por él: error de centroide **0,0131–0,0195 px p50** por ese camino, contra 0,12–0,22 px del umbral duro. **Añadir `BlendState` a la RHI se rechaza por innecesario.**

Lo que sobrevive, y hay que escribirlo, son dos prescripciones de una línea: **los quads de glifo no pueden solaparse** (sin mezcla, el segundo borra la tinta antialiaseada del primero: 0 px de solape → 0,0011 px de error; 1 px → 0,1816; 2 px → 0,7965; 3 px → 1,6148) y **el verificador necesita banda muerta** contra el suelo de cuantización a 8 bits, que sin restarlo sesga el centroide 0,2770 px por puro fondo.

### C10 — La partición de §4.3 se sostiene como está escrita, y la enmienda que la movía se cae por la regla del propio documento `[S]`

**Gravedad: media.** Verificado por mí en el árbol real:

```
src/engine/assets/images.py:38   COOKED_RGBA8 = 0
src/engine/assets/images.py:424  format: int  # COOKED_RGBA8 | COOKED_BC1; L3 lo traduce a TextureFormat

consumidores L3 de engine.spatial: engine/ai/__init__.py, engine/physics/__init__.py,
                                   engine/physics/collision.py   -> 2 subsistemas independientes
```

L5 propuso subir el **batch** a L2 con el argumento «pasa el chequeo de capas». **§4.3 prohíbe expresamente ese argumento** («la partición hay que justificarla con un segundo consumidor, no con elegancia»). `engine.spatial` bajó a L2 con dos consumidores; `engine.assets` con nueve; la geometría del batch de texto tiene **uno**, `engine.render.text`, y el candidato que §4.3 sí propone —el cocinado— consume el **atlas y las métricas**, no la geometría por frame: un atlas pre-cocinado no tiene cadenas que colocar. **La partición de §4.3 queda intacta.**

Lo que sí es correcto de esa lente, y es una línea de recordatorio, no un agujero: **un módulo L2 no puede nombrar `TextureFormat`** (el chequeo de capas devuelve `FUGAS: ['engine.rhi']`, rc=1), y la convención de sustitución ya existe y está verificada.

### C11 — El overlay cabe sin tocar `engine.py`, por exactamente un camino, y los contratos que lo sostienen no existen `[S]`

**Gravedad: media.** Verificado en la fuente:

```
engine.py:333-339  ColorAttachment(target=frame.backbuffer, clear_value=(0.02,0.02,0.04,1.0))
                   sin load=  -> el defecto es LoadOp.CLEAR
engine.py:209-212  def add_feature(self, feature) -> None:
                       if self._headless: raise RuntimeError(...)
                       self._features.append(feature)
                   3 lineas, sin docstring, sin orden
```

El truco de la Fase 8 —pase propio abierto en `extract()`— **no sirve aquí**: Gargantua lo hacía contra una textura offscreen, y un pase del overlay contra el backbuffer lo borraría el pase de escena inmediatamente después. Queda un solo camino: dibujar **dentro** del pase de escena desde `render()`, siendo la **última** feature, con `DepthState(compare=ALWAYS, write=False)`. Y ese camino se apoya en un orden de registro que hoy **no es normativo, no está documentado y no lo fija ningún test** — mientras que `Schedule.add` sí documenta que «el orden de registro es semántico». **El fallo, si se registran al revés, es silencioso: la escena escribe encima.**

Dos corolarios: los números del HUD son los del frame **N−1** por construcción (`FramePhaseStats` se construye al final de `step()`), y **`Engine(headless=True)` lanza `RuntimeError` ante cualquier feature de render**, así que verificar el criterio A sobre un fotograma leído exige GPU y no cabe en el CI por defecto. Es el mismo choque normativo que la Fase 8 documentó en su C6.

### C12 — El criterio H mide la variable equivocada, pero por 1,17×, no por 1,73× `[S] no`

**Gravedad: alta (corregida desde «refunda-la-fase»; acepto la corrección del refutador).** No lo re-ejecuté: exige media hora de máquina en reposo y hay jueces en paralelo, así que medirlo habría medido a los demás. Lo que el panel tiene:

- L6 midió carga/reposo = **1,7261×** con un ciclo de trabajo del 0,4 %, y su propio frío-de-proceso/carga = **0,9033×**.
- Su refutador midió lo que el criterio H de verdad crea —enfriar y **arrancar el banco**, que pone el ciclo al 100 % en cuanto arranca—: **0,8526× en los primeros 200 ms y 0,9797× a partir de t>2 s**, con nulo sostenido/sostenido en 0,9965.
- L4 midió la curva de enfriado: pico térmico **retrasado** (2,4391× a los 2,5 min de cesar la carga), retorno al valor de partida a los **~9 min**, y rebote a 1,2409× un minuto después.
- L6 midió la dispersión intra-corrida con carga bit a bit idéntica (checksum 108.597 en los 8.499 bloques): p10/p50/p90 = **1,2415 / 1,5556 / 2,4563 ms**, o sea **p90/p10 = 1,98×**.

**El 1,73× no es el número del criterio H; el número del criterio H es 1,02× a 1,17×.** La conclusión «H haría *pasar* presupuestos que hoy no pasarían» no se sostiene con un 2 %. Pero **el resto sí**: «la mediana con la máquina fría» no es un procedimiento, «esperé 10 minutos» da cualquier cosa entre 0,87 y 2,40 ms, y una mediana suelta sobre esta plataforma tiene una banda de ±98 %.

### C13 — El test `obtenido` del criterio E de la Fase 8 tiene un suelo asintótico que no se estrecha con las rondas `[S] no`

**Gravedad: refunda-la-fase (en la deuda de §7).** `games/gargantua/__main__.py:316-319` decide con solape de p10/p90 **poblacionales**, y los percentiles de una población no se estrechan con n. Eso es un hecho de código, no una medición, y lo verifiqué en la fuente. Lo que el panel añade con número, y aquí el refutador de L6 hizo el trabajo que la lente no hizo:

- Calibrado contra la dispersión **publicada del banco real** (`fase8-informe` §7d: anchos 0,0376 y 0,1005), el suelo asintótico es **1,0505× con el ruido del nulo y 1,1409× con el de la rama de contención**, no «~30 %». El 1,30× de L6 sale de un proxy de CPU con bandas 3–7× más anchas.
- Falsos positivos del test actual con efecto verdadero 1,00: **0,004**. El test discrimina; lo que le falta es **potencia**.
- Potencia con 7 rondas frente al efecto realmente observado en la Fase 8 (0,8882 → **1,126×**): **0,549 con el test actual y 0,899 con media geométrica + IC 95 % bootstrap**, sin tocar el banco ni el número de rondas.

**Por tanto la recomendación de L6 —«escribir el suelo y no gastar una tarde de GPU»— se invierte: cambiando solo el estadístico, el criterio E es medible con ~90 % de probabilidad.** Y el cambio afecta también a los criterios C y G de esta fase, que heredan la misma forma de test.

### C14 — El nulo de `contencion()` no se invierte y ocupa posiciones fijas

**Gravedad: media.** `games/gargantua/__main__.py:286-298`: el par medido alterna posiciones 1/2 por paridad de ronda, pero el nulo es **siempre** `na, nb = rama(False), rama(False)` en las posiciones 3 y 4, en ese orden, en todas las rondas. Mide la deriva 3→4 con signo fijo mientras el cociente arrastra la deriva 1→2. Corregirlo estrechó la banda **2,65×** en el caso que sí se resuelve. Es una prescripción barata y aplicable a los criterios C y G de esta fase, no solo a la deuda.

---

## Hallazgos refutados

**R1 — «La única versión de E1 que caza F(i) es el espejo de la Fase 8» (L3, refunda-la-fase). REFUTADO POR EJECUCIÓN `[S]`.** Ver C4. El referente analítico caza F(i) a 7,79–16,20× y **además ve el defecto D3 a 7,81×, que el espejo no ve (1,00×, 0/12)**. Y el chequeo barato que la lente proponía —«nulo <0,1 px delata circularidad»— es un criterio erróneo que, aplicado, tiraría la única referencia que funciona: mi referente honesto tiene nulo 0,70 px y el espejo 0,67 px, del mismo orden. **El chequeo correcto, ejecutado, es el opuesto: inyectar un defecto en el rasterizador y exigir que la referencia lo vea.**

**R2 — «NO EXISTE número que haga falsable E1; E1 debe caer del criterio A» (L3). REFUTADO `[S]`.** Existe: tolerancia ≤1,1 px con la asignación por caja, con el nulo máximo medido en 0,95 / 0,99 / 1,06 px a 16 / 24 / 32 px y F(i) en 6,1 / 10,0 / 11,3 px. La lente concluyó que no existía porque buscaba con la asignación por banda, que es la que el propio documento implica. **El error no estaba en el estadístico: estaba en una prescripción que falta.**

**R3 — «El SDF solo es legible con relleno de celda proporcional al em; con padding fijo pierde 8 glifos a 12 px» (L1). REFUTADO.** Su refutador midió el mismo test con tres modos de lectura y demostró que **el relleno es irrelevante** cuando el remuestreo es por píxel en coordenadas em: errores idénticos (8/5/2/0/0/0/0/0) con pad de 1, 2, 3, 4, 6 y 8 px fijos y con pad_em de 0,03125 a 0,25. La causa real es el **mapeo de remuestreo**, no la geometría del atlas. Además el banco de la lente no tiene poder donde declara sus cifras: su control nulo da 1/5/1 errores a 8/10/12 px. **La prescripción correcta y más barata es: el cuadrilátero y las UV del destino se derivan del rectángulo en em de la celda del atlas, nunca de una celda reconstruida en píxeles del destino.**

**R4 — «Prohibir la separación cero entre glifos» (L1). REFUTADO POR MEDICIÓN.** Con separación extra 0,00 / 0,25 / 0,50 / 1,00 em el conteo de manchas es **idéntico**: 115/115/115/115 a 12 px, 67/67/67/67 a 16 px, 23/23/23/23 a 24 px. La separación no toca la fragmentación porque **la fragmentación es intra-glifo**. El factor real es la conectividad, que yo mido en 3,6×–3,75× (C5).

**R5 — «El coste marginal del SDF es cero / no generarlo sería el trabajo extra» (L1). REFUTADO EN LA REDACCIÓN `[S]`.** Es indistinguible de cero con un suelo de detección demostrado (1,03–1,21× contra un suelo de 1,40× en mi banco; 0–6 % contra un suelo del 20 % en el de su refutador), y **no generarlo nunca sale más caro**. La frase «NO generar el SDF sería el trabajo extra» es falsa tal como está escrita.

**R6 — «El criterio A da FALLA sobre un render correcto en los cinco tamaños medidos» (L5) y «el nulo falla 12/12 a todos los tamaños» (refutador de L3). REFUTADOS EN ALCANCE `[S]`.** El criterio literal falla **solo si la cadena contiene un glifo multi-componente**, y entonces falla 6/6 a todos los tamaños; sobre cadenas sin `:` ni `%` pasa 12/12 de 16 px hacia arriba. La distinción importa porque decide la enmienda: no hay que borrar la cláusula, hay que cambiar el referente.

**R7 — «El conteo esperado derivado de la TOPOLOGÍA del contorno no es verificable a ningún tamaño» (refutador de L3). REFUTADO PARCIALMENTE `[S]`.** En mi fuente, la unión de segmentos a distancia ≤ anchura de trazo acierta **42/42 glifos y 12/12 + 6/6 cadenas** de 16 px hacia arriba. En la suya falla 12/12 y discrepa en 5/40 glifos incluso a 96 px. **Los dos son ciertos: el conteo es una propiedad de la fuente concreta.** Por eso la enmienda no puede prescribir cómo derivarlo, solo que se declare en la tabla y **se verifique contra el render sano al tamaño declarado** — con la verificación publicada como parte del criterio.

**R8 — «El batch es L2, no L3» (L5). RECHAZADO POR LA REGLA DEL PROPIO DOCUMENTO `[S]`.** Un consumidor, no dos. Ver C10. Y «pasa el chequeo de imports» no es «no está acoplado»: el orden de columnas, el dtype y el stride del array que produce el batch los dicta el `VertexBufferLayout` de L0, acoplamiento que el chequeo no ve y que subirlo a L2 vuelve invisible en vez de eliminar.

**R9 — «Hay que añadir `BlendState` a `PipelineDesc`/`_wgpu`, o aceptar texto con alias y un criterio A flojo (≥0,8 px)» (L5, refunda-la-fase). REFUTADO.** Ver C9. La disyuntiva es falsa: existe un tercer camino que §3 ya prescribe. El umbral cabe en ≤0,05 px por ese camino y en ≤1,1 px por el mío con blit; en ningún caso hay que tocar L0.

**R10 — «Fijar el techo del criterio D por encima de ~10 KB/frame, que es lo alcanzable» (L2). REFUTADO POR SU PROPIA CIFRA.** Su refutador escribió el objeto scratch que la enmienda prescribe, con `out=` en todas las ufunc y verificando **las tres columnas** (`maxdif 0,000e+00`), y midió **17.169 B/frame**: la implementación que la enmienda prescribe no cabe bajo el techo que la enmienda propone. Los 9.728 B de la lente se midieron reescribiendo **solo la columna x**. Y el abanico real es 248 B (bucle Python, indistinguible del control negativo y **por debajo** de los 881 B de un pase RHI) — 17,2 KB (scratch) — 33,2 KB (vectorizado ingenuo), no 128,6 KB. **Un techo de 10 KB descarta los tres caminos vectorizados y no dice nada del que llega al suelo.**

**R11 — «El compositor vectorizado asigna 146× lo que un pase RHI» (L2). REFUTADO EN MAGNITUD Y EN DENOMINADOR.** 33.237 B medidos contra 128.622 publicados (3,87×), o sea 37,7× y no 146×. Y el denominador está mal elegido: los 881 B **no son un número medido** —`docs/fase8-informe.md` §8.1 los declara explícitamente como deuda de panel no ejecutada— mientras el mismo informe deja abiertos **490 KB/frame de pico de la física**. Contra ése, el compositor es el 6,8 %.

**R12 — «El quad instanciado gana en las dos monedas y §4.2 debe prescribir un storage buffer de 96×8 floats» (L2). ACEPTADO EN EL NÚCLEO, RECHAZADO EN LA COLA Y DEGRADADO.** Los cocientes reproducen con dirección correcta pero magnitud inflada un 41 % (1,805/2,204/2,593 contra 2,041/3,098/3,490 a n=1.000). A la carga declarada de 500 glifos el delta absoluto es **+0,090/+0,104 ms**, y en bytes **26 KB/frame** frente a los ~320 KB/frame que el slice ya sube. **Compra 0,09 ms: es una preferencia bien fundada, no un número que refute una premisa.** Y prescribir «96×8 floats» presupone ASCII imprimible completo antes de que §4.1 haya decidido de dónde salen los glifos: el carro delante del caballo.

**R13 — «La suma de manchas del atlas caza F(i)» (L4). REFUTADO `[S] parcial`.** Su refutador midió **8 de 14 cadenas**, y no caza ninguna etiqueta de solo letras —`AGENTES`, `COLONIA`, `RECOLECCION`, `DESTINO`, `ALMACENADO`—, que es la mitad del overlay. La razón es estructural: casi toda letra es una mancha, y desplazar un slot cambia una letra de una mancha por otra de una mancha. **El conteo de manchas no es identidad de glifo.** Concuerda con mi medida: en C5 el conteo del sano y el de F(i) son casi siempre iguales; lo que caza F(i) es C3, no C5.

**R14 — «El suelo de resolución del banco de la Fase 8 es ~1,3× y el criterio E no debe re-medirse» (L6). REFUTADO.** El número sale de **n=1 por nivel** leyendo un binario como si fuera determinista; repitiendo el protocolo 15 veces sale una tasa (0/15, 6/15, 13/15) compatible con casi cualquier suelo. Y el ruido no es el del banco que se juzga. Ver C13: la recomendación se invierte.

**R15 — «Enmendar la Constitución §4.1 para que el presupuesto normativo sea el sostenido» (L6) y «sustituir `Engine()`+`close()` por un conmutador dentro de una sola sesión» (L6). RECHAZADAS POR ALCANCE.** §6 declara que la fase «no arregla la deuda anterior salvo lo que el criterio H obliga». Una enmienda constitucional y un rediseño del banco de la Fase 8 no son eso. El conflicto entre §4.1 («con la máquina fría») y `fase1-informe` §1 («la sostenida es la única honesta») **es real y merece su propio trámite**, y así se escribe en el informe: como deuda nombrada, no como trabajo de esta fase.

**R16 — «§4.2 y §4.4 hay que responderlas con una caché por cadena, o al menos medirla» (implícito en el documento). CERRADA, NO REFUTADA.** L1 contó el HUD real (336 glifos en su recuento, 176 en el mío con 12 líneas) y L2 midió la caché con el experimento **corregido** —su primera versión estaba rota porque todas las etiquetas eran la misma cadena—: con 0 % de líneas variables la caché empata con el lote (coc p50 1,025, dentro del nulo) y con 100 % de variables, que es lo que un HUD de contadores es, pierde **6,997×** y acumula 2.480 entradas en 620 frames. **No hay caso que la justifique en el rango del overlay.**

---

## Las cinco decisiones de §4, resueltas

### §4.1 — ¿De dónde salen los glifos? **RESUELTA: (c), y con el rasterizador cambiado `[S]`**

**(c), fuente vectorial de trazos en código + rasterizador de campo de distancias en numpy.** El sesgo declarado del documento se confirma, pero **por razones medidas distintas de las que escribe**, y con el coste corregido a la baja:

- **No añade dependencia**: mi implementación importa `numpy` y `os`. Nada más.
- **Cuesta un tercio de lo estimado**: 46 líneas de datos + ~90 de rasterizado y métricas, no 150 + 150.
- **Cubre el HUD real completo**: 42 glifos definidos, 34 caracteres distintos usados por el HUD del slice, «fuera de la fuente: ninguno».
- **El SDF viene incluido**, pero solo si §4.1 deja de decir «scanline» y dice «campo de distancias por segmento» (C8).
- **Suelo de tamaño**: el criterio A no discrimina por debajo de ~14–16 px (C5), y L1 midió por 1-NN con perturbación de medio píxel que la legibilidad de (c) aguanta de 12 px arriba y se rompe a 10. **Cuerpo mínimo del HUD: 16 px**, que es el máximo de los dos suelos.

**(b)** queda como fallback con número: su atlas cuesta 20–45× menos, pero eso son 8 ms una vez, no por frame, y el ahorro no compra nada contra la renuncia a escalar. **(a)** no se midió y su coste es de proceso, no de CPU. **(d)** se queda fuera, y §6 tiene que cambiar el motivo: no son «300–500 líneas de parser» —el parseo hasta contornos son 101 líneas de `struct` que leen 397 de las 477 fuentes del sistema— sino **la teselación de cuadráticas y un rasterizador de relleno con regla de winding**, que (c) no necesita porque los trazos no tienen interior. Más el riesgo que el documento no nombra: (d) obliga a depender de una fuente de `C:\Windows\Fonts` en ejecución o a meter un TTF en el repo, que es **exactamente el binario opaco que (a) se le reprocha**.

### §4.2 — ¿Un draw o muchos? **RESUELTA EN LO QUE SE PUEDE, y la pregunta estaba mal planteada**

La pregunta que el documento hace —«¿a partir de cuántos glifos deja de compensar reconstruir el buffer entero cada frame?»— **no tiene punto de cruce en el rango del overlay**: la caché por cadena empata en el mejor caso y pierde 7× en el caso que el HUD es. Se cierra en §6.

La pregunta que sí decide, y que el documento no hace, es **por-widget contra una pasada por frame**: 4,16× y +9,6 % de la partida «resto» en mi banco (C7), 8,4× y 3,7×–8,7× en los otros dos. Y el presupuesto que el documento teme —llamadas y bytes— **es trivialmente holgado**: un atlas de 96 glifos a celda 48 px son 216 KiB en R8, y 500 glifos instanciados son 6.000 B contra los 448.064 B que el slice ya sube y los 2.097.152 B de `MAX_BYTES_PER_FRAME`.

**Lo que este panel NO puede resolver: que «un solo draw» sea alcanzable.** Nadie abrió ventana. Que el quad instanciado + storage buffer de métricas produzca un `draws` constante es un razonamiento sobre la RHI existente, no una medición. **Pendiente de verificación en serie.**

### §4.3 — ¿Dónde vive? **RESUELTA: como está escrita `[S]`**

Fuente, atlas y métricas a **L2**; batch, pipeline y pase a **L3**. La enmienda que subía el batch a L2 se cae por la regla que el propio §4.3 impone: un consumidor, no dos (C10). Y el segundo consumidor que §4.3 propone para la parte que sí sube —el cocinado— **está ejecutado, no es teórico**: `generate_mips` + `write_texture_asset` de `src/engine/assets/images.py` corren hoy sobre un atlas de glifos sin GPU (10 mips en 1,24 ms; `.mtex` RGBA8 de 436.920 B en 12,34 ms).

Con dos prescripciones que salieron de ejecutarlo y que el documento no tiene: **el atlas se cocina sin comprimir y sin cadena de mips.** Con BC1 el criterio A se cae solo —las manchas de tinta conexas pasan de 68 a 537, y el borde del glifo se mueve hasta 4,60 px— y los mips mezclan celdas vecinas del atlas. **El camino por defecto del cocinado es comprimir**, así que si no se dice, se entrega un atlas que ningún criterio de la fase puede pasar.

### §4.4 — ¿Modo inmediato o retenido? **RESUELTA: inmediato, y más fuerte de lo que el documento lo cierra**

El documento lo declara con «probablemente nada; se mide». Medido, y el eje que el documento nombra **no es el que mueve el número**:

- Retenido contra inmediato con todo cambiando: **1,0709 / 1,0942 / 1,1209** a 20/60/200 widgets. No compra nada.
- Y contra un inmediato **vectorizado** —la comparación justa, que la lente no hizo y su refutador sí—: el retenido es **7 % a 29 % MÁS CARO** a la tasa de cambio real del HUD, y solo empieza a ganar por debajo del ~15 % de cambio.
- La tasa de cambio real del HUD del slice, medida: **90,6 % a 20 widgets, 96,9 % a 60, 99,1 % a 200.** La premisa «un HUD de métricas cambia entero cada frame» es aún más cierta de lo que el documento supone.

**El retenido no es un empate que se descarta por simplicidad: es peor.**

### §4.5 — ¿Cómo se mide que el texto es correcto? **RESUELTA, pero con tres prescripciones que el documento no tiene `[S]`**

El camino que el documento propone —centroide de tinta contra posiciones de pluma de las métricas— **es el correcto en su intuición y está mal en las tres decisiones que lo hacen funcionar**:

1. **El referente no puede ser `avance/2`**: 0 de 36 casos alcanzan el 2× (C2). Tiene que ser el **centroide analítico del trazo**, que es geometría cerrada sobre los datos de diseño y no muestrea un solo píxel.
2. **La regla de asignación de tinta a glifo decide el instrumento** y no está escrita: factor 8,8× en el suelo del nulo, y la diferencia entre cazar 5/12 y cazar 12/12 (C3).
3. **La prueba de no-circularidad no es «el nulo es bajo»: es inyectar un defecto en el rasterizador** y exigir que la referencia lo vea (C4). Es el chequeo barato que la Fase 8 no tuvo, y es distinto del que el panel proponía.

Con las tres, el criterio A **es falsable en los dos sentidos y con margen**: nulo máximo 0,95 / 0,99 / 1,06 px a 16 / 24 / 32 px, F(i) a 7,79× / 13,25× / 16,20×, 12/12 rondas, 0/12 corrupciones por debajo de la tolerancia.

---

## Enmiendas al documento

### E1 — §4.5 y criterio A, cláusula 1: el referente, y la prescripción que falta **[ACEPTADA]**

**DICE (§4.5):**
> El camino que propongo, y que el panel tiene que romper o aprobar: medir el **centroide de tinta de cada glifo** sobre el fotograma leído, y compararlo con las posiciones de pluma que salen **de las métricas**, no del rasterizador. Son dos cosas independientes.

**DEBE DECIR:**
> Se mide el **centroide de tinta de cada glifo** sobre el fotograma leído y se compara con `pluma_i + centroide analítico del glifo`, donde el centroide analítico es **geometría cerrada sobre los datos de trazo** (media de los puntos medios de los segmentos ponderada por su longitud) y forma parte de la tabla de métricas. **`pluma + avance/2` no vale y no es cuestión de umbral**: medido sobre 12 cadenas del HUD real a 16/24/32 px y con las dos reglas de asignación posibles, el cociente F(i)/nulo es p50 0,56–0,99, **0 de 36 casos alcanzan el 2×**, y en la mitad de las rondas el texto corrupto puntúa mejor que el correcto.
>
> **La tinta se asigna a glifo por la CAJA del glifo declarada en las métricas, ensanchada media anchura de trazo, no por la banda `[pluma, pluma+avance)`.** Es la prescripción de la que depende que el criterio funcione: misma imagen, mismo referente, misma corrupción, el suelo del nulo pasa de 6,16 px a 0,70 px (8,8×) y el criterio pasa de cazar 5 de 12 rondas a cazar 12 de 12 con margen de 7,8× a 16,2×. Las cajas de glifos contiguos **no se solapan por construcción** (0,646 em contra 0,714 em de avance), así que la regla es exacta.
>
> **La no-circularidad no se demuestra publicando un nulo bajo: se demuestra inyectando un defecto en el rasterizador y exigiendo que la referencia lo vea.** Medido con la celda del atlas espejada en x: el centroide analítico separa 7,81× en 12/12 rondas; una tabla de offsets obtenida rasterizando cada glifo con el mismo rasterizador da 1,00× en 0/12 — es ciega por construcción. Sobre F(i) las dos referencias funcionan igual de bien, así que **F(i) no distingue un instrumento honesto de un espejo.** El defecto inyectado se publica con el criterio.

### E2 — Criterio A, cláusula 2: el conteo de manchas **[ACEPTADA, con la formulación de tres lentes corregida]**

**DICE:**
> **o** el número de manchas de tinta conexas no coincide con el número de glifos no vacíos de la cadena.

**DEBE DECIR:**
> **o** el número de manchas de tinta **8-conexas** no coincide con la **suma sobre la cadena del número de componentes declarado por glifo en la tabla de métricas**, medido a un cuerpo de **16 px_em o mayor**.
>
> Tres cosas que la redacción actual no dice y que la invalidan:
> - **El conteo contra «número de glifos no vacíos» lo falla un render perfecto** en cuanto la cadena lleva un glifo de más de un trazo, y todo HUD lleva `:` o `%`. Medido: falla 6 de 6 cadenas a 16, 24, 32 y 48 px. Con el conteo de la tabla, pasa 6/6 y 12/12 a esos cuatro tamaños.
> - **La conectividad vale un factor 3,6×–3,75×** y hay que declararla: sobre la misma imagen, 4-conexión da 54 manchas y 8-conexión da 15 a 12 px; 45 contra 12 a 16 px.
> - **Por debajo de ~14 px el conteo ni acierta ni es monótono**: 9→20, 10→22, 11→12, 12→15, 13→11, 14→12. Un estadístico que oscila alrededor del valor esperado no admite umbral en esa banda.
>
> **El número de componentes por glifo es un dato de la fuente que se DECLARA en la tabla y se VERIFICA contra el render sano al tamaño declarado, publicando la verificación.** No se deriva del contorno y se da por bueno: dos bancos del panel midieron lo contrario sobre fuentes distintas —en uno la derivación por unión de segmentos a distancia ≤ anchura de trazo acierta 42/42 glifos, en el otro discrepa en 5/40 incluso a 96 px—, luego es una propiedad de la fuente concreta y no de la geometría.
>
> **Esta cláusula caza F(ii) (14,50×, 12/12 rondas) y no caza F(i)** —desplazar un slot cambia una letra de una mancha por otra de una mancha; medido sobre 14 cadenas, caza 8 y no caza ninguna etiqueta de solo letras—. **F(i) lo caza la cláusula 1 y solo ella**, y eso hay que escribirlo para que la fase no publique «tres corrupciones cazadas» con una que no lo está.

### E3 — §4.1: el rasterizador, la tabla de costes y el motivo de excluir (d) **[ACEPTADA]**

**DICE:**
> | **(c) Fuente vectorial definida en código** + rasterizador de scanline propio en numpy | ~150 líneas de trazos + ~150 de rasterizado | … |
> | **(d) Parser TTF + rasterizador propios**, Python puro | 300–500 líneas, subsistema | … |

**DEBE DECIR:**
> | **(c) Fuente vectorial definida en código** + rasterizador de **campo de distancias por segmento** en numpy | **~46 líneas de trazos (42 glifos, 207 segmentos) + ~90 de rasterizado y métricas**, medido | … |
> | **(d) Parser TTF + rasterizador propios**, Python puro | el parseo hasta contornos son **101 líneas de `struct`** que leen 397 de las 477 fuentes de `C:\Windows\Fonts`; lo caro es **teselar cuadráticas y un rasterizador de RELLENO con regla de winding**, más depender de una fuente del sistema en ejecución o meter un TTF en el repo | … |
>
> **`scanline` se sustituye por `campo de distancias por segmento`, y no es un detalle de implementación.** Con distancias, cobertura y SDF salen del mismo array: `cobertura = clip(0,5 + (semianchura − d)·px)` y `sdf = semianchura − d`. Con scanline el SDF no es el array intermedio, y además el scanline honesto —cada segmento expandido a un cuadrilátero convexo, relleno por intervalos de fila, todo vectorizado, salida verificada con IoU p50 0,984— es **1,6× a 2,3× más caro en numpy** (min/min 0,4263 / 0,4402 / 0,5638). El rasterizador que regala el SDF es además el barato.
>
> **Cuerpo mínimo del HUD: 16 px_em.** Por debajo el criterio A no discrimina (E2) y la legibilidad medida por 1-NN con perturbación de medio píxel se rompe a 10 px. **Anchura de trazo con suelo de 1,0 px**, o el rasterizador emite glifos que no llegan al umbral de tinta: a 8 px seis glifos (`E F H I L T`) nunca alcanzan cobertura 0,5, con máximo 0,459.
>
> **Coste del atlas, medido, una vez al arrancar:** 4,08 / 6,56 / 9,94 / 29,04 ms a celda de 16 / 24 / 32 / 48 px, para 42 glifos, con SDF incluido.

### E4 — §8 y §4.1: retirar el SDF de los riesgos, con el número honesto **[ACEPTADA CON LA REDACCIÓN CORREGIDA]**

**DICE (§8):**
> **La legibilidad no es un número.** «Se lee bien» no es falsable.

**DEBE DECIR (añadido a §4.1, y el SDF sale de la lista de riesgos de coste):**
> **El SDF no es un pase extra**: es el array intermedio del rasterizador de distancias. Su coste marginal medido es **1,03×–1,21× (p50 1,21, min/min 1,034) contra un suelo de detección demostrado del banco de 1,40×** —el control positivo por construcción a 1,165× no separa y a 1,403× sí—, es decir **indistinguible de cero, no cero**, y no generarlo nunca sale más caro. En consecuencia el atlas **se construye una vez a un tamaño base y todos los cuerpos salen de él**, lo que hace el criterio E trivial y elimina el argumento de coste a favor de (b).
>
> **El cuadrilátero y las UV del destino se derivan del rectángulo en em de la celda del atlas, nunca de una celda reconstruida en píxeles del destino.** Con el remuestreo por píxel en coordenadas em, el relleno de la celda es irrelevante —errores idénticos con pad fijo de 1, 2, 3, 4, 6 y 8 px y con pad proporcional de 0,03 a 0,25 em— y basta 1 px. Con la celda reconstruida en píxeles, el mismo atlas pierde 40/35/13 glifos a 8/12/16 px **y el texto sigue pareciendo texto**.

### E5 — §4.2 y §4.4: el contrato del modo inmediato **[ACEPTADA, con la justificación corregida]**

**DICE (§4.4):**
> **Sesgo declarado: inmediato.** … La pregunta medible: ¿cuánto cuesta reconstruir la UI entera cada frame contra mantenerla? Con overlay de decenas de widgets, probablemente nada; se mide.

**DEBE DECIR:**
> **Inmediato, y medido: el retenido no empata, pierde.** Contra un inmediato vectorizado y a la tasa de cambio real del HUD del slice (**90,6 % de los widgets a 20, 96,9 % a 60, 99,1 % a 200**), el retenido cuesta **7 % a 29 % más**, y solo empieza a ganar por debajo del ~15 % de cambio, régimen que un HUD de contadores no visita.
>
> **El eje que sí mueve el número no es inmediato/retenido: es por-widget contra una pasada por frame.** Por tanto el contrato se escribe aquí: **`label(x, y, texto)` solo ENCOLA `(cadena, x, y)`, y existe un único `flush()` al final del frame que compone todo el overlay de una vez.** Medido con el HUD real (12 líneas, 176 glifos con tinta), pareado con inversión de orden y salida verificada idéntica antes de cronometrar: componer etiqueta a etiqueta cuesta **4,16× (p50; min/min 4,17)** y **+0,144 ms, el 9,6 % de la partida «resto»**; los otros dos bancos del panel midieron 8,4× y 3,7×–8,7× sobre cargas mayores.
>
> **El `flush()` no tiene por qué ser vectorizado.** El efecto vive en el coste fijo por llamada de numpy con lotes de 15 elementos, no en el modo inmediato: un bucle Python puro sobre los mismos 176 glifos, verificado idéntico, cuesta **0,094 ms — el 6,3 % de la partida** — y asigna 248 B/frame, por debajo de los ~881 B de un pase RHI. Prescribir la vectorización aquí forzaría además el camino que más asigna.

### E6 — Criterio B: publicar instancias y tinta **[ACEPTADA]**

**DICE:**
> `draws` del pase de texto crece con el número de glifos. Se publica draws y llamadas RHI para 10, 100 y 1.000 glifos: **tienen que ser constantes**

**DEBE DECIR:**
> `draws` del pase de texto crece con el número de glifos; **o** las instancias emitidas no coinciden con los glifos no vacíos de la cadena de carga; **o** la tinta del pase no es mayor que cero. Se publican **draws, llamadas RHI, instancias y tinta** para 10, 100 y 1.000 glifos.
>
> **Con la redacción anterior, dos sistemas rotos pasan el criterio**: el pase que emite 0 quads pero llama a `draw` da `draws [1,1,1]` con tinta `[0,0,0]`, y el pase que no llama a `draw` da `draws [0,0,0]` — **cero también es constante**. Con instancias y tinta, el primero cae (0 contra 9/86/858) y el segundo cae por draws. **1.000 glifos es un margen deliberado de 5,7× sobre el HUD real (176 glifos con tinta), no la carga**, y así se dice en el informe.

### E7 — Criterio E: sobre generaciones, no sobre regeneraciones **[ACEPTADA]**

**DICE:**
> `regeneraciones_de_atlas` distinto de 0 tras el calentamiento; **o** no se publica

**DEBE DECIR:**
> `generaciones_totales_de_atlas` distinto de **1** tras el calentamiento; **o** la fracción de tinta del atlas es 0,0000; **o** no se publica.
>
> `regeneraciones == 0` **lo satisface un atlas que no se construye nunca**, y ese sistema entrega texto invisible: medido, `regeneraciones 0`, `generaciones_totales 0`, tinta de atlas 0,0000 y 0 px de tinta por frame. Con `generaciones_totales == 1` el sano pasa (1), el atlas inexistente cae (0) y el reconstruido cada frame cae (600).

### E8 — Criterio G: un observable, no una foto **[ACEPTADA]**

**DICE:**
> `games/colonia` no muestra en pantalla los contadores que hoy solo salen en el JSON; **o** los muestra y no se publica el coste añadido medido ON/OFF

**DEBE DECIR:**
> Sobre ≥ N frames se **decodifica el valor de la imagen** y se compara **con el contador leído del ECS**, no con la cadena que se decidió pintar. Falla si la tasa de desajuste es > 0, si el número de valores distintos leídos es 1, o si no se publica el coste añadido medido ON/OFF.
>
> Con la redacción anterior **pasan cuatro sistemas**: el sano, el congelado (pinta siempre el valor del frame 0), el desfasado y el que pinta un contador que no es el que dice la etiqueta — los cuatro muestran números en pantalla. El observable propuesto los separa: sano 562 valores distintos y 0 desajustes; congelado 1 valor y 0,9983 de desajuste; desfasado 561 valores pero 0,9350 de desajuste; contador equivocado 600 valores y 1,0000. **Hacen falta los dos números: «valores distintos» solo caza el congelado.**
>
> **El referente es el contador, no la cadena formateada**, y hay que escribirlo: el camino cómodo —comparar lo leído contra lo que se pintó— da **0,0000 de desajuste en las cuatro variantes, incluida la congelada**. Es la trampa de la Fase 8 reproducida por accidente al escribir este mismo banco.
>
> **Los números del HUD son los del frame N−1 por construcción** (`FramePhaseStats` se construye al final de `step()`), y el criterio tiene que decirlo o el overlay lleva un frame de mentira dentro.

### E9 — Criterios C, E y G: el estadístico del test pareado **[ACEPTADA]**

**DICE (criterio C):**
> **o** el nulo no aterriza en 1,00 ± 0,10; **o** los rangos solapan con el nulo

**DEBE DECIR:**
> **o** el nulo no aterriza en 1,00 ± 0,10; **o** el intervalo de confianza al 95 % por bootstrap de la **media geométrica de los cocientes por ronda** solapa con el del nulo. Se sigue publicando p10/p50/p90 poblacional **como dispersión, no como test**, junto con la **tasa de falsos positivos** del estadístico y el **suelo de detección demostrado** del banco mediante un control positivo por construcción publicado antes del resultado.
>
> El test por solape de percentiles **poblacionales** —el que `games/gargantua/__main__.py:316-319` usa y que dejó el criterio E de la Fase 8 en *no obtenido*— tiene un suelo asintótico que **no se estrecha añadiendo rondas**: calibrado contra la dispersión publicada del banco real, 1,0505× con el ruido del nulo y 1,1409× con el de la rama de contención. Frente al efecto realmente observado (1,126×) su potencia con 7 rondas es **0,549**; con media geométrica + IC bootstrap sube a **0,899**, con la tasa de falsos positivos pasando de 0,004 a 0,028. **Cambiando solo el estadístico, el criterio E es medible.**
>
> **El control nulo corre en las MISMAS posiciones de la secuencia que el par medido y sufre la MISMA inversión.** Hoy el nulo de `contencion()` ocupa siempre las posiciones 3 y 4 en ese orden: mide la deriva 3→4 con signo fijo mientras el cociente arrastra la deriva 1→2 más el efecto. Corregirlo estrechó la banda 2,65× en el caso que sí se resuelve. Un control que no sufre el mismo sesgo que contamina el cociente no controla ese sesgo.

### E10 — Criterio D: el techo se fija después de elegir camino **[ACEPTADA, con la cifra de L2 rechazada]**

**DICE:**
> el pico por frame con `reset_peak()` **dentro del bucle** cruza el techo derivado del control nulo, con el neto al lado

**DEBE DECIR:**
> el pico por frame con `reset_peak()` **dentro del bucle** cruza el techo declarado, con el neto al lado. **El techo NO se deriva del control nulo —el nulo de asignación es exactamente 0 B, así que cualquier overlay lo cruza— y no se fija antes de elegir el camino de composición**, que es lo que §4.4 decide. Se fija contra el suelo medido del camino elegido, y se declara de dónde sale.
>
> El abanico medido, con los controles del instrumento publicados antes (`np.empty` de 4.000.000 B → pico visto 4.000.888 B; función vacía → 248 B): **248 B (bucle Python puro, indistinguible del control negativo y por debajo de los ~881 B de un pase RHI) — 17.169 B (vectorizado con scratch completo y `out=` en todas las ufunc, verificado en las tres columnas) — 33.237 B (vectorizado ingenuo con la salida preasignada)**. Un techo de «~10 KB» descarta los tres caminos vectorizados sin decir nada del que llega al suelo. **Preasignar la SALIDA no resuelve nada**: el 100 % del pico son temporales intermedios.
>
> Y el denominador se declara honestamente: **los ~881 B por pase de la RHI no son un número medido** —`docs/fase8-informe.md` §8.1 los declara como deuda de panel no ejecutada— y el mismo informe deja abiertos **490 KB/frame de pico de la física**. Presentar el compositor como «146× la RHI» elige el denominador más pequeño del motor mientras el motor arrastra uno 15× mayor.
>
> **El overlay formatea cadenas por frame, contra Constitución §5**, que lo prohíbe explícitamente en código por-frame. Hay que declararlo aquí y prescribir la vía: la caché de enteros **no resuelve** (1.054 B contra 1.076 B, con p99 peor por el crecimiento del dict), así que la única salida limpia es un camino `int → dígitos` que escriba índices de glifo en un buffer preasignado sin crear `str`. Si no se decide antes de implementar, se implementa con f-strings y la revisión adversarial lo devuelve.

### E11 — §4.2 y §3: la composición sin mezcla alfa **[ACEPTADA]**

**AÑADIR a §4.2:**
> **La RHI no expone mezcla alfa** —`PipelineDesc` no tiene campo `blend`, `_wgpu.py:820` pasa `"targets": [{"format": f.value} …]` y en todo `src/` y `games/` hay 0 apariciones de `blend`—, **y esta fase no la añade.** El texto se compone **en el fragment shader contra el color del panel opaco**: el quad emite `mix(color_panel, color_tinta, cobertura)` y sobrescribe. Es la «etiqueta, panel, barra» que §3 ya declara, y da un error de centroide de 0,013–0,020 px contra 0,12–0,22 px del umbral duro con `discard`.
>
> Dos consecuencias que hay que escribir: **los quads de glifo no pueden solaparse** (sin mezcla el segundo borra la tinta antialiaseada del primero: 0 px de solape → 0,0011 px de error de centroide; 1 px → 0,1816; 2 px → 0,7965; 3 px → 1,6148 — con HUD monoespaciado y quad = celda de avance el solape es 0 por construcción), y **el verificador del criterio A resta el suelo de cuantización a 8 bits** antes de calcular centroides: sin banda muerta, y en cuanto la región medida no es simétrica, el centroide se sesga 0,2770 px por puro fondo.
>
> **El overlay dibuja DENTRO del pase «escena», no en pase propio**, con `DepthState(compare=ALWAYS, write=False)`: el pase de escena abre `ColorAttachment(target=frame.backbuffer, …)` sin `load=`, y el defecto es `LoadOp.CLEAR`, así que un pase propio abierto en `extract()` —el truco de la Fase 8— lo borraría el pase de escena inmediatamente después. **El orden de registro de features es normativo y el overlay va el último, con un test que lo fije**: hoy `Engine.add_feature` son tres líneas sin docstring y sin orden, `docs/01-ARQUITECTURA.md` no menciona el orden de features, y registrarlas al revés produce un fallo **silencioso**.

### E12 — §4.3: el atlas de L2 no nombra su formato de textura **[ACEPTADA como recordatorio, degradada de «alta»]**

**AÑADIR a §4.3:**
> El atlas de L2 devuelve un `ndarray` y **no nombra su `TextureFormat`**: el enum vive en L0 y el chequeo de capas lo caza (`FUGAS: ['engine.rhi']`). Quien elige el formato es la feature de L3, igual que `engine.assets` usa `COOKED_RGBA8`/`COOKED_BC1` con el comentario ya escrito en `images.py:424` («L3 lo traduce a TextureFormat»). **Es la convención vigente, no un hueco.**

### E13 — §6: cerrar lo que el panel ha cerrado **[ACEPTADA]**

**AÑADIR a §6 («Lo que esta fase NO hace»):**
> - **Sin caché por cadena.** Medido contra una llamada por lotes: con 0 % de líneas variables el cociente es 1,025 (dentro del nulo, no compra nada); con 100 % —que es lo que un HUD de contadores es— pierde **6,997×** y acumula 2.480 entradas en 620 frames, o sea fuga de memoria además de coste. Es la caché de la Fase 6 otra vez, y deja de ser pregunta abierta de §4.2.
> - **Sin retención.** No por simplicidad: medido, es 7–29 % **más caro** que el inmediato vectorizado a la tasa de cambio real del HUD.
> - **Sin mezcla alfa en la RHI.** No se toca `PipelineDesc`. Ver E11.
> - **El atlas se cocina sin comprimir y sin cadena de mips.** Con BC1 las manchas conexas del atlas pasan de 68 a 537 y el borde del glifo se mueve hasta 4,60 px: el criterio A se cae solo. El camino por defecto del cocinado es comprimir, así que hay que decirlo.
> - **Sin minúsculas en v1.** El HUD del slice es todo mayúsculas; con minúsculas la fuente pasa de 42 a ~68 glifos, el coste de atlas sube ~58 % y los pares duros (`a/o`, `l/I`, `c/e`) no se han medido.

### E14 — Criterio H y §3: el procedimiento **[ACEPTADA CON LA MAGNITUD CORREGIDA Y LA ENMIENDA CONSTITUCIONAL RECHAZADA]**

**DICE:**
> no se publica la mediana de `sim` y de `python_total` **con la máquina fría**, con el estado térmico declarado y el procedimiento de enfriado escrito, contra las mismas cifras en caliente.

**DEBE DECIR:**
> no se publica el **par** (p50 sostenido, p50 en reposo) de `sim` y `python_total` con sus **p10/p50/p90 de medianas de bloque** sobre una ventana declarada de ≥10 min, el **checksum que demuestre que la carga fue idéntica**, y el **micro-reloj de plataforma** junto a cada número; **o** el procedimiento de enfriado no es una **puerta medida**.
>
> «Máquina fría» **no es un estado que se declare por reloj de pared**: medido en esta máquina, tras cesar la carga el p50 del mismo bloque vale 1,0869 / 1,8905 / 2,3980 / 1,8664 / 1,0964 / 1,9839 / 2,3985 ms en minutos consecutivos, con el proceso dormido — **cinco de siete por encima de la mediana bajo carga**. El pico térmico va **retrasado** (2,4391× a los 2,5 min de cesar la carga) y el retorno tarda ~9 min, con rebote a 1,2409× un minuto después. Por tanto: **(1)** ≥10 min sin carga y nada más corriendo; **(2)** una sonda de coste constante ejecutada antes y después de la corrida, con su cociente publicado — si se separa de 1,00 ± 0,10, la corrida se descarta por deriva; **(3)** p10/p50/p90, porque con p90/p10 ≈ 1,98× una mediana sola no dice nada; **(4)** declarar que 90 s de carga bastan para mover la plataforma 2,44×, o sea que el propio calentamiento del motor invalida la condición de frío para la corrida siguiente.
>
> **La magnitud del problema es 1,02×–1,17×, no 1,73×**: medido pareado desde el arranque del banco —que es la condición que H de verdad crea, porque un banco pone el ciclo de trabajo al 100 % en cuanto arranca—, los primeros 200 ms son 0,8526× del sostenido y a partir de t>2 s el cociente es 0,9797×. El 1,73× corresponde a un ciclo de trabajo del 0,4 % que ningún banco reproduce. **H no es inejecutable: es media hora y una redacción.**

**RECHAZADO de la enmienda de L6:** «y §4.1 de la Constitución se enmienda para decirlo». **El conflicto es real** —§4.1 dice «con la máquina fría» y `fase1-informe` §1 dice «la cifra sostenida es la única honesta para un juego corriendo de continuo»— **y merece su propio trámite, no la puerta de atrás de una fase.** §6 declara que esta fase no arregla la deuda anterior salvo lo que H obliga; una enmienda constitucional no es eso. Se nombra en el informe como deuda abierta con su número.

---

### Enmiendas RECHAZADAS

| # | Enmienda | Lente | Razón del rechazo |
|---|---|---|---|
| X1 | **Prohibir la separación cero entre glifos** en el criterio A | L1 | Refutada por medición: con extra 0,00 / 0,25 / 0,50 / 1,00 em el conteo es idéntico (115/115/115/115 a 12 px). La fragmentación es **intra-glifo**; el factor real es la conectividad. |
| X2 | **Relleno del atlas en fracción de em, nunca en píxeles constantes** | L1 | Mal localizada. El efecto del relleno es **cero** con remuestreo por píxel en coordenadas em (errores idénticos con pad de 1 a 8 px fijos y 0,03 a 0,25 em). Da falsa confianza y deja pasar el fallo real, que es el mapeo. Sustituida por E4. |
| X3 | **`storage buffer estático de 96×8 floats`** para las métricas | L2 | Decisión de implementación, y el 96 presupone ASCII imprimible completo **antes** de que §4.1 decida de dónde salen los glifos. El carro delante del caballo. |
| X4 | **Fijar el techo del criterio D por encima de ~10 KB/frame** | L2 | Refutada por su propia prescripción: el scratch completo con `out=` en todas las ufunc, verificado en las tres columnas, da **17.169 B**. La cifra de 9.728 B se midió reescribiendo solo la columna x. Sustituida por E10. |
| X5 | **Prescribir que el `flush()` «concatena y hace UNA pasada de numpy»** | L2 | Lo que el número sostiene es «no invoques numpy por etiqueta», no «vectoriza». Un bucle Python puro cumple a 0,094 ms y **asigna 248 B contra 33 KB**, así que prescribir la vectorización pisa la enmienda del criterio D. |
| X6 | **Prohibir la tabla de offsets por glifo porque su nulo es bajo (<0,1 px)** | L3 | El chequeo es **erróneo** y, aplicado, tiraría la única referencia que funciona: mi referente honesto tiene nulo 0,70 px y el espejo 0,67 px. La tabla rasterizada hay que prohibirla porque es **ciega al defecto inyectado** (1,00×, 0/12), no porque su nulo sea bajo. |
| X7 | **E1 contra posiciones de pluma debe caer del criterio A** | L3 | Refutada: existe referente falsable con margen de 7,8× a 16,2×. La lente concluyó que no existía porque medía con la asignación de tinta equivocada. Ver C3. |
| X8 | **Conteo esperado derivado de la TOPOLOGÍA del contorno, con tamaño mínimo ≥12 px** | L3 (parcial) y su refutador | Ninguno de los dos es generalizable: en mi fuente la derivación acierta 42/42, en la del refutador falla 12/12 a todos los tamaños. **Es una propiedad de la fuente**, así que se declara y se verifica (E2), no se deriva. Y el tamaño mínimo medido es 16 px, no 12. |
| X9 | **La suma de manchas del atlas caza F(i)** | L4 | Refutada: 8 de 14 cadenas, y **ninguna etiqueta de solo letras**. El conteo de manchas no es identidad de glifo. F(i) lo caza E1 con el referente analítico. |
| X10 | **Añadir `BlendState` a `PipelineDesc`/`_wgpu`, o aceptar un criterio A flojo de ≥0,8 px** | L5 | Disyuntiva falsa: existe un tercer camino que §3 ya prescribe (componer en el shader contra panel opaco), con error de centroide 10–17× menor que el `discard`. Tocar L0 dentro de una fase que no lo declara en su alcance, para nada. |
| X11 | **Mover el batch a L2** | L5 | Rechazada **por la regla que §4.3 escribe**: un consumidor, no dos. Y «pasa el chequeo de imports» no es «no está acoplado»: el layout de vértice de L0 dicta orden de columnas, dtype y stride. Subirlo lo vuelve invisible en vez de eliminarlo. |
| X12 | **Enmendar Constitución §4.1** para que el presupuesto normativo sea el sostenido | L6 | Fuera de alcance (§6). El conflicto es real y se nombra como deuda con su número; una enmienda constitucional no entra por la puerta de atrás de una fase. |
| X13 | **Sustituir `Engine()`+`close()` por un conmutador dentro de una sola sesión** en el banco de la Fase 8 | L6 | Rompe la barrera de GPU que el propio protocolo declara como su razón de ser, y es rediseñar el banco de la Fase 8 dentro de la Fase 9. Choca con §6. Lo barato y suficiente es el cambio de estadístico (E9). |
| X14 | **Declarar el criterio E inmedible y no gastar GPU en re-medirlo** | L6 | **Se invierte.** Con el estadístico de E9 la potencia frente al efecto observado sube de 0,549 a 0,899 sin tocar el banco ni las rondas. Renunciar sería renunciar a un resultado alcanzable. |
| X15 | **Escribir «el empate rejilla/…» y absolutos de µs como cifras del criterio C** | L2, L4, L5 | Los absolutos de esta familia difieren hasta 9× entre los cuatro bancos del panel (0,188 / 0,52 / 0,81 / 1,69 / 1,74 ms para la misma clase de trabajo). **Ningún absoluto de este panel es normativo**; solo los cocientes pareados con su nulo y su suelo de detección. |

---

## Lo que el panel NO cubrió

**Estado térmico.** Portátil Intel Iris Plus de refrigeración pasiva, con **seis lentes y sus refutadores corriendo en paralelo** durante toda la sesión, más mi propia síntesis encima. La curva medida por dos lentes independientes: 90 s de carga mueven la plataforma **2,44×**, el pico térmico llega **retrasado** 2,5 min, el retorno tarda ~9 min y luego rebota un 24 %; la dispersión intra-corrida con carga bit a bit idéntica (checksum verificado en 8.499 bloques) es **p90/p10 = 1,98×**. **Ningún absoluto de este panel es normativo.** Mis propias cifras de coste llevan su suelo de detección demostrado al lado (entre 1,165× y 1,403×) precisamente por esto; lo que caiga dentro se declara indistinguible, no cero. Mis cifras del criterio A **no** dependen del estado térmico: son estadísticos deterministas sobre imágenes de cobertura, con control nulo `max|dif| = 0,000e+00` píxel a píxel.

**Nada de GPU, en ninguna lente ni en la síntesis.** No se abrió una ventana, no se creó un `GraphicsContext`, no se leyó un fotograma del swapchain, no se emitió un draw. Queda **pendiente de verificación en serie**, y es mucho:

- Que «un solo draw» sea alcanzable (criterio B entero) es un razonamiento sobre la RHI existente, no una medición.
- El coste real de `write_buffer` del batch y de `write_texture` del atlas.
- El muestreo del SDF por el sampler de wgpu. Todo el remuestreo bilineal del panel es numpy **imitando** al sampler; el filtrado real puede diferir en el borde de la celda, que es justo donde vive el hallazgo del remuestreo (E4).
- Que wgpu acepte un pipeline con `DepthState(ALWAYS, write=False)` compartiendo el `DepthAttachment` del pase de escena — hipótesis heredada de la Fase 8, todavía abierta.
- **El criterio A sobre un fotograma leído**, que es como el criterio está escrito. Todo lo que publico es sobre arrays de cobertura en CPU, sin sRGB/gamma en la lectura (la Fase 8 se comió una gamma aplicada dos veces), sin premultiplicado de alfa, y **sobre fondo negro en vez de sobre la escena**. El umbral de tinta con la escena detrás es un problema abierto que nadie tocó y que puede invalidar la cláusula 2 entera.
- **El criterio C pareado ON/OFF contra `games/colonia` de verdad.** Todo lo medido es el compositor aislado con `gc.disable()` y sin el motor corriendo. Con 20.000 agentes vivos, la presión de caché y el GC pueden cambiar tanto los absolutos como los cocientes. Los 0,044–0,188 ms del compositor son un **suelo**, no la cifra del criterio C.

**Recortes de las lentes, declarados por ellas:** el camino (a) —atlas cocinado fuera— no se midió por nadie, y su coste es de proceso, no de CPU. De (d) se llegó a contornos y se paró: la afirmación «lo caro de (d) es el relleno» está **razonada desde el código que falta, no medida**, y así se marca. No se probaron minúsculas ni kerning positivo ni multilínea ni precisión vertical ni línea base. El factor de corrección de solape de nudos del estadístico E3 de L3 (0,30·w²) se eligió a ojo y no se barrió. L2 no midió retención, y del `compose_batch_scratch` solo verificó y midió la columna x. L4 no midió §4.1 en absoluto. Nadie ejecutó la suite completa sobre un árbol con `engine.text` dentro: solo `tests/test_layering.py`, 6 passed.

**Recortes míos, declarados.** No re-ejecuté el criterio H (habría medido a los demás jueces), ni el criterio E de la Fase 8 (exige el banco de Gargantua), ni el criterio D de asignación, ni los cocientes instanciado/quads, ni el cocinado del atlas con BC1: en esos cinco tomo los números de las lentes y de sus refutadores y lo marco no poniendo `[S]`. No medí la legibilidad —ni con mezcla ni sin ella—: lo que mido es identidad discriminable y posición, no si se lee, y §8 del documento ya declara que **esta fase no demuestra que el texto sea bonito**. No probé el sabotaje F(i) con desplazamiento distinto de +1 slot ni con un orden de atlas distinto. Mi centroide analítico es la aproximación por longitud de trazo, no la integral de Green sobre el contorno: su predicción del centroide de tinta tiene p50 0,21 px y máx 0,74 px a 32 px sobre glifos aislados, así que **mi suelo de nulo (0,70–0,78 px) es peor que el que una implementación con Green alcanzaría (0,41 px medidos por otra lente), y las separaciones que publico son conservadoras.** Y mis 42 glifos son una maqueta con avances puestos a ojo: **la fuente que se implemente no es ésta**, y los conteos de componentes de la tabla habrá que volver a verificarlos contra ella — que es precisamente lo que la enmienda E2 prescribe.

**Árbol intacto.** `git status --porcelain` sobre `C:\Users\PCP53\Documents\Motor`: **vacío**. Ni un fichero del repositorio modificado por mí ni por ninguna lente.
