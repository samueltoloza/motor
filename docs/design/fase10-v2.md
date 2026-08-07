# Diseño — Fase 10: «el jugador entra en el slice» (v2, enmendado por el panel)

Sustituye a [`fase10-v1.md`](fase10-v1.md). Las enmiendas salen del
[panel](fase10-v1-panel.md), que encontró **tres bloqueantes** y dos omisiones,
todos antes de escribir una línea.

**Alcance elegido: versión A.** Once subsistemas — los nueve pedidos, más el
**0** que el panel demostró obligatorio, más la **iluminación**, que la v1 ni
listaba ni difería y sin la cual el subsistema PBR no significa nada.

## 1. Qué entra

| # | Subsistema | Capa | Módulo | Unidad de diferimiento |
|---|---|---|---|---|
| **0** | **Pases y destino de escena** | L2 | `engine.runtime` + `engine.render` | **U1** |
| 6 | Sombras | L3 | `engine.render` | **U1** |
| 7 | PBR | L3 | `engine.render` | **U1** |
| 8 | Post-proceso / HDR | L3 | `engine.render` | **U1** |
| **10** | **Iluminación** | L2 | `engine.light` | **U1** |
| 1 | Compute pipelines | L0/L1 | `engine.rhi` | U2 |
| 2 | Picking | L0 + L3 | `engine.picking` | U2 |
| 3 | UI interactiva | L3 | `engine.ui` | U3 |
| 4 | Audio espacial | L0 + L3 | `engine.audio` | U4 |
| 5 | Guardado/carga | L2 | `engine.serial` | U5 |
| 9 | Raymarcher del motor | L3 | `engine.render` | U6 |

### Enmienda 1 — el subsistema 0, que la v1 no tenía

El panel trazó `Engine.step()` con un prototipo: **4 pases por frame, tres
abiertos desde `extract()` y todos ANTES del de escena, y cero disponibles
después**. Sombras, PBR y post-proceso no tenían dónde ejecutarse. Y
`engine.py:255` entrega **un** formato a las seis features cuando hacen falta
dos en cuanto exista un target HDR —WebGPU hornea el formato en el pipeline, y
uno con el formato equivocado no es lento: es rechazado—. `OffscreenTarget.leer()`
además clava `dtype=np.uint8` y revienta con `ValueError` sobre RGBA16_FLOAT.

El subsistema 0 entrega: el Engine deja de tener un pase fijo y compone una
**secuencia declarada** (PRE-ESCENA offscreen / ESCENA sobre target
parametrizable / POST sobre backbuffer); `RenderFeature.build()` recibe un
`DestinoDeRender` con **tupla** de formatos de color —el MRT de identificadores
del picking lo necesita— y profundidad; y cada feature declara su **etapa** en
vez de depender del orden de `add_feature`, que hoy no está declarado en ningún
sitio y cuyo incumplimiento falla en silencio.

También entrega la subida de `MAX_TIMESTAMP_PASSES` con su anillo: el inventario
proyectado es de **7 a 8 pases contra 8 ranuras**, y al desbordar el pase se
ejecuta **sin medirse**, con `gpu_total_p50_ms` perdiéndolo del numerador.

### Enmienda 2 — la iluminación, que no entraba ni se difería

La única luz del motor entero es **una constante dentro de un string WGSL**
(`instanced.py:95`): cero componentes de luz, cero buffers, cero IBL. Un PBR sin
luces no es PBR. Entra como subsistema **10** en U1, con criterio propio.

### Enmienda 3 — el compute necesita un consumidor real

La Constitución §8 exige que un subsistema nuevo lo pida el slice. Un cociente
compute/CPU sobre un kernel de juguete en una Iris Plus no informa de nada. El
consumidor declarado es **la reducción del pase de identificadores del picking**:
resolver qué entidad hay bajo el cursor sin traerse el buffer entero a CPU.

## 2. Diferimiento: unidades, no subsistemas

La regla de la v1 —«cada subsistema se difiere SOLO»— **era falsa** para sombras,
PBR y post-proceso: los tres modifican la misma pieza. Diferir PBR después de
entregar sombras significa entregar sombras sobre un BRDF que se va a tirar y
volver a medir su criterio cuando llegue.

**Se difiere por UNIDAD, y se declara el cierre transitivo:**

- **U1 = {0, 6, 7, 8, 10}** — todo lo que toca el pipeline de escena. Se difiere
  entera o no se difiere.
- **U2 = {1, 2}** — compute y picking: el segundo es el consumidor del primero.
  Si se difiere 1, el picking cae a lectura por región en CPU y **su criterio no
  cambia**; si se difiere 2, cae 1 con él por falta de consumidor.
- **U3 = {3}**, **U4 = {4}**, **U5 = {5}**, **U6 = {9}** — independientes de
  verdad.

Una unidad diferida se difiere **con sus criterios**, no con sus criterios
relajados.

## 3. Criterios de salida

Cada uno con **umbral numérico** y **sabotaje**. Regla vigente: *la corrupción
que no separa por 2× en el estadístico que el criterio usa no cuenta como
cazada*. Los umbrales de C1, C4, C7 y C9 los midió el panel; van con su origen.

### C0 — Pases y destino de escena

**Falla si** el orden de pases ejecutado no coincide con el declarado; **o** una
feature dibuja en una etapa que no declaró; **o** el número de pases con
timestamp supera las ranuras disponibles sin que un contador lo diga.

**Sabotaje**: registrar dos features con etapas intercambiadas. El orden
ejecutado tiene que delatarlo — hoy fallaría en silencio.

### C1 — Compute pipelines

**Falla si** el resultado del kernel no coincide con la referencia numpy dentro
de la **tolerancia declarada por kernel**; **o** no se publica el cociente
compute/CPU sobre la reducción del pase de identificadores; **o** no se publica
el **control nulo**.

**Umbral**: por kernel, y validado con control nulo — *la misma referencia numpy
calculada en dos órdenes de reducción tiene que caber dentro de la tolerancia*.
Medido por el panel: dos reducciones **ambas correctas** de 2²⁰ `f32` difieren
**1,36 eps**, así que un umbral atado al eps suspende a un kernel sano.

**Sabotaje**: un `workgroup_size` que deja una franja sin escribir.

### C2 — Picking

**Falla si** sobre ≥500 clics aleatorios la entidad devuelta no es la que ocupa
ese píxel en el fotograma leído; **o** la tasa de desajuste es > 0; **o** no se
publica el coste ON/OFF del pase de identificadores.

**El referente es el fotograma de COLOR, leído aparte del buffer de
identificadores.** Si ambos salen del mismo pase, el criterio se verifica a sí
mismo — la trampa que la Fase 8 pagó dos veces.

**Sabotajes**: (i) desplazamiento de un píxel; (ii) buffer del frame anterior;
(iii) el pase se ejecuta y no escribe — `draws > 0` con el buffer a cero, que es
la lección literal del criterio B de la Fase 9.

### C3 — UI interactiva

**Falla si** un clic ejecuta un comando distinto del suyo o ninguno, en ≥200
interacciones sintéticas; **o** con widgets **solapados** no se respeta el orden
declarado; **o** el coste no se publica pareado con inversión de orden.

**El banco debe incluir solapes.** Con widgets disjuntos el sabotaje —invertir el
orden de resolución— no se nota, y el criterio no puede fallar.

### C4 — Audio espacial

**Falla si** el azimut recuperado del búfer de salida se desvía más de **1°**
del real, **sobre el arco frontal `azimut ∈ [−90°, +90°]`**; **o** no se publican
*underruns*; **o** el hilo de audio bloquea la simulación de forma medible.

**Umbral y dominio medidos por el panel**: σ = **0,0000°** en el arco frontal con
bloques de ≥64 muestras, y error **180,00°** en azimut 180° — que es
**estructural**: con dos canales y una sola diferencia de amplitud hay un grado
de libertad y el cono de confusión delante/detrás no se resuelve. Restringir el
dominio no es aflojar: es no medir lo que el estéreo no puede dar.

**Sabotaje**: invertir el panorama. Un instrumento que mide magnitud y no signo
no lo caza.

### C5 — Guardado/carga

**Falla si** el mundo cargado no es bit-idéntico al guardado por checksum; **o**
el ciclo guardar→cargar→guardar no converge en el primer paso; **o** el formato
no sobrevive a un cambio de orden de arquetipos; **o** el comportamiento tras
cargar diverge del que tenía antes de guardar en ≥100 frames.

**El checksum se calcula desde el MUNDO, no desde lo volcado.** Calcularlo sobre
el volcado hace que omitir un componente sea invisible: es el error de la Fase 6b,
escrito aquí para no repetirlo. Y el cuarto subcriterio existe porque la 6b
demostró que **el scratch de módulo de `gameplay` sobrevive al mundo**
(`_destinos`, `_elegidos`): un mundo bit-idéntico puede comportarse distinto.

### C6 — Sombras

**Falla si** el **borde** de la sombra de un oclusor conocido se desvía de la
posición predicha analíticamente más de **1 px** a 1280×720; **o** los sabotajes
de acné y de despegue no separan por 2× en esa misma métrica.

**El estadístico es la posición del borde, no el área.** El panel midió que con
área, **cuatro sistemas rotos distintos separan 1,000×**: no discrimina nada.

**Sabotajes**: sesgo de profundidad a cero (acné) y sesgo excesivo (sombra
despegada del objeto).

### C7 — PBR

**Falla si** el **horno blanco** no conserva energía dentro del **1,5 % sobre el
máximo del barrido**, con α ∈ {0,05 … 1,0} y **≥1.024 muestras por punto**.

**Umbrales medidos por el panel**: el suelo de cuantización es **0,8898 %**
leyendo sRGB8, 0,3922 % en UNORM8 y **0,0977 % en F16** — o sea que el criterio
**exige el camino HDR del subsistema 8**, y por eso los dos van en U1. El déficit
por *single-scatter* va de 0,414 % en α=0,05 a **62,32 %** en α=1.

**El sabotaje se evalúa a rugosidad alta, y se dice por qué**: quitar la
compensación multi-scattering separa **0,58×** en α=0,05 —no llega al 2×— y de
sobra en α≥0,5. Medir un solo punto de rugosidad no cumple la regla.

### C8 — Post-proceso / HDR

**Falla si** la curva aplicada no coincide con la analítica declarada dentro del
**0,5 %** en F16; **o** hay doble gamma; **o** el target de escena no es HDR.

**Sabotaje**: aplicar el tone mapping dos veces. La Fase 8 pagó por una doble
gamma real —cielo a ~90/255— y no se vio hasta comparar contra el valor esperado
del formato.

### C9 — Raymarcher del motor

**Falla si** Gargantua no corre **sin modificar el juego** sobre la feature del
motor; **o** el radio de sombra se desvía de **2,5968 r_s ± 0,49 %** a 1280×720.

El ±0,49 % lo fijó el panel: el informe de la Fase 8 publica cinco valores del
radio y dos candidatos a dispersión, y **0,49 % es el del barrido de percentil**,
diez veces mayor que el efecto anclado. Usar el 0,00 % entre resoluciones habría
hecho el criterio infalsable por estrecho.

### C10 — Iluminación

**Falla si** la irradiancia recibida por una superficie no sigue la ley del
inverso del cuadrado dentro del **1 %** sobre un barrido de distancia de al menos
una década; **o** el número de luces activas no es un observable publicado.

**Sabotaje**: caída lineal en vez de cuadrática. Separa por décadas, así que el
barrido de distancia no es opcional.

## 4. El presupuesto, partido en dos cláusulas

La v1 tenía un solo criterio que el panel demostró **autocontradictorio, no
medible y con el veredicto predeterminado**: `Engine(headless=True).add_feature()`
lanza `RuntimeError`, así que «medir con los nueve activos» mezcla dos medidas que
la Constitución §4 exige separadas; y invertir «manda la CPU» exige 22,93× de GPU
cuando **Gargantua sola mide 31,35×**, o sea que con el raymarcher dentro el
veredicto sale «manda gpu» por construcción y no dice nada de sombras ni PBR.

### C11a — Presupuesto absoluto de Python

**Falla si** `python_total_p50 > 6,0 ms` en el brazo **headless**, a la escala
declarada de la Fase 7 —**1.000 agentes, mundo 220×220, física on**—, o si no se
publica qué subsistemas quedan fuera de ese brazo por no correr sin GPU.

El slice a 20.000 agentes mide 35,90–42,87 ms y está fuera de presupuesto: eso es
**deuda heredada y así se declara**, no resultado de esta fase.

### C11b — Cociente GPU/CPU y veredicto `manda`

**Falla si** no se publica el cociente sobre **medianas** con ventana, sobre la
**configuración jugable del slice y SIN el raymarcher**; **o** el veredicto
cambia de lado y no se dice; **o** algún pase se ejecuta sin medirse.

El raymarcher se mide en su propio banco, que es donde su coste significa algo.

**Ninguna de las dos cláusulas se difiere.**

## 5. Reglas de medición, obligatorias

1. **Número PAR de rondas** en todo pareado con inversión de orden. Con impar la
   inversión no compensa: el criterio C de la Fase 9 pasó de nulo 1,0659 a 0,9823
   solo al ir de 9 a 10, y el E de la Fase 8 publicaba 0,9682 de sesgo por lo
   mismo más un nulo que nunca se invertía.
2. **Nada de sondas de frontera.** En el criterio H fallaron 3 de 3 veces y **en
   sentidos opuestos** (1,1492 / 0,8725 / 0,8604) mientras el micro-reloj
   interleavado daba 0,9939 / 1,0719 / 0,9646. Toda puerta se mide **dentro** de
   la ventana.
3. **Mutación obligatoria.** Ningún test cuenta como cobertura hasta que se ha
   roto a propósito lo que dice controlar y se ha comprobado que falla.
4. **Ningún subsistema abre implementación sin su umbral escrito.** Seis de diez
   criterios de la v1 decían «(por medir)»; con nueve puertas nuevas y un 5 % de
   falso descarte por puerta, la probabilidad de que alguna suspenda por azar era
   del **37 %**.

Y las vigentes: dispersión publicada, estado térmico declarado, CPU medida en
`--headless`, valores crudos en el artefacto, y **un hallazgo sin número
ejecutado es una hipótesis**.

## 6. Lo que esta fase NO hace

Animación, partículas, networking, terrain, editor, visual scripting, jerarquía
de transformadas, culling y LOD.

**No amplía la lista blanca** salvo el hueco de audio que la Constitución ya
reserva, y ese hueco se fija en el ADR de audio **antes** de abrir el subsistema 4.

## 7. Riesgos, con el tamaño corregido

La v1 decía «es el doble de instrumento que la Fase 9». **Era un error de hecho
en la propia declaración de riesgo.** Medido: la Fase 9 fue **un** subsistema,
3.200 líneas, multiplicador aparato/motor **2,83×**, 3 sabotajes, 2 bancos, **54
hallazgos** de revisión y **dos rondas** para cerrar.

Esta fase declara **once** subsistemas, **13 sabotajes** y necesita **11 bancos**.
La proyección de hallazgos de revisión es de **72 a 205**, y se aceptan por
escrito, con dos o tres rondas de corrección.

Otros riesgos vivos:

- **La GPU pasa a mandar.** Cinco de los once son trabajo de GPU sobre una iGPU.
  Si el veredicto se invierte, seis fases de presupuesto CPU quedan
  descontextualizadas — no invalidadas, pero sí insuficientes.
- **El hilo de audio** es la primera concurrencia de tiempo real del motor. La
  Constitución §3 prohíbe la free-threaded para comportamiento de GC; el ADR tiene
  que decir cómo se cruza el GIL sin *underruns*, y va **antes** del subsistema 4.
- **U1 es una unidad de cinco.** Si se difiere, se difiere media fase. Es el
  precio de que sombras, PBR y post-proceso compartan pipeline, y va declarado en
  vez de descubierto.
