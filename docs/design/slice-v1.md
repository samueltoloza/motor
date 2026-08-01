# Diseño — Fase 6: vertical slice con IA por-entidad

**Estado:** v1 — borrador, **pendiente del panel de jueces** (paso 2 del proceso).
**Fecha:** 2026-08-01
**Medición previa:** [`benchmarks/s11_ia.py`](../../benchmarks/s11_ia.py), ejecutado
antes de escribir este documento. Estado térmico **no controlado**, corridas
seguidas en portátil pasivo; las dispersiones van publicadas junto a cada cifra.

## 0. Por qué esta fase existe

La Constitución §8 la declara obligatoria y temprana, y §4 dice por qué: el
techo de CPython para lógica por-entidad es el riesgo estructural del proyecto.
Un colony sim con miles de agentes decidiendo es **el caso que más lo tensiona**,
y por eso es el juego-prueba y no otro.

La fase entrega dos cosas, y el orden importa:

1. **Patrones del motor** — utility AI por lotes, time-slicing y LOD de
   simulación como piezas de primera clase, no como trucos del juego.
2. **Un juego que los usa** y que demuestra la separación motor/juego.

## 1. Lo que S11 ya cerró, antes del panel

Cuatro preguntas medidas. Dos cierran decisiones de arquitectura y no deberían
reabrirse sin número que las contradiga.

### 1.1 El techo de la Constitución queda validado

§4 fijaba «techo de diseño ~5.000 entidades activas» para lógica por-entidad en
Python puro y lo marcaba **pendiente de validación empírica**. Medido, con la
misma decisión de utility AI (4 acciones × 3 consideraciones):

| Escala | Vectorizado | Escalar (Python puro) | Factor |
|---|---|---|---|
| 1.000 | 96,8 ns/agente | 710,1 ns/agente | 7,3× |
| 5.000 | 97,6 | 864,1 | 8,9× |
| 20.000 | 105,9 | 1.007,0 | 9,5× |
| 100.000 | 130,7 | 1.073,5 | 8,2× |

Dispersión: 1,06–3,02 en vectorizado, 1,03–1,42 en escalar. La muestra de 5.000
vectorizado tiene una dispersión de **3,02** y no es normativa por sí sola; la
tendencia sí, porque las otras tres coinciden.

**En la partida de ECS de 3 ms caben 3.498–4.224 agentes escalares y
19.736–22.953 vectorizados** (dos corridas seguidas; la segunda, más caliente,
da los valores bajos). El techo de 5.000 de la Constitución era correcto **para
Python puro** y queda validado. Lo que la Constitución no decía es que vectorizar
la decisión lo multiplica por ~5,4.

La deriva entre las dos corridas —un 14 % en el absoluto— es exactamente lo que
§4.1 advierte, y la razón de que aquí se publique el rango y no una cifra.

### 1.2 El estado de IA **no puede ser un tag**

El ECS declara desde Fase 3 que añadir o quitar un tag *es* una mudanza de
arquetipo, «apta para estados de baja frecuencia, no para churn por frame». El
diseño obvio de un colony sim —un tag por estado: `Comiendo`, `Durmiendo`,
`Trabajando`— cae aquí, con el 20 % de los agentes cambiando de estado por frame:

| Agentes | Estado en columna | Estado en tags | Factor (2 corridas) |
|---|---|---|---|
| 1.000 | 0,011–0,016 ms | 3,75–5,00 ms | **308–344×** |
| 5.000 | 0,026–0,039 ms | 19,4–25,9 ms | **656–741×** |
| 20.000 | 0,076–0,108 ms | 78,5–102,0 ms | **943–1.038×** |

El coste por cambio de tag es **~9,4–9,8 µs**, plano y brutal; la columna cuesta
**3,8–10,9 ns por agente**. Con 20.000 agentes, los tags se comen el presupuesto
del frame **entre veintiséis y sesenta veces**.

Es el resultado más robusto del spike: dos corridas, tres escalas, crecimiento
monótono y el mismo orden de magnitud en todas.

**Decisión cerrada: el estado de IA es una columna `u8`.** Los tags siguen siendo
correctos para lo que son —filtrado por arquetipo de baja frecuencia, que es
justo lo que la Fase 5b usa para agrupar mallas—, y el motor tendrá que decirlo
en su documentación con este número, porque el error es natural y caro.

### 1.3 El time-slicing tiene un valle, no una pendiente

Decidir 1/S de los agentes por frame, sobre 100.000:

| Reparto | Agentes/frame | Coste | ns por agente decidido | Dispersión |
|---|---|---|---|---|
| 1/1 | 100.000 | 12,614 ms | 126,1 | 1,27 |
| 1/4 | 25.000 | 2,012 ms | **80,5** | 2,24 |
| 1/8 | 12.500 | 1,020 ms | **81,6** | 1,14 |
| 1/16 | 6.250 | 0,860 ms | 137,5 | 3,15 |

Trocear no solo divide: hasta 1/8 **también abarata el agente** (80 ns contra
126), porque el lote cabe mejor en caché. A partir de ahí el coste fijo por
llamada de numpy vuelve a dominar y 1/16 es *peor por agente* que 1/4.

**Consecuencia de diseño:** el reparto no es «cuanto más, mejor». El motor debe
exponer el número de rebanadas y el juego elegirlo, con este valle documentado.
Las dispersiones de 1/4 y 1/16 (2,24 y 3,15) obligan a re-medir esto en el panel
antes de convertir el valle en norma.

## 2. Alcance propuesto

### 2.1 Lo que entra

**Del motor (patrones de primera clase):**

1. **Utility AI por lotes** — matriz de puntuación `(agentes × acciones)` a
   partir de columnas de consideraciones, `argmax` y escritura de la decisión en
   una columna. Preasignada, sin construir nada por frame (§5).
2. **Time-slicing** — un programador de rebanadas que reparte los agentes en S
   turnos y garantiza que **todos** deciden en S frames. Con contador de
   latencia de decisión, que es lo que el juego percibe.
3. **LOD de simulación** — nivel por entidad en columna: los agentes lejanos o
   irrelevantes deciden con menos frecuencia, o con menos consideraciones. El
   LOD es *dato*, no una rama en el sistema.
4. Lo que el slice demuestre que falta, con la regla de la Constitución §8: un
   subsistema nuevo se justifica **porque el slice lo necesita**, no al revés.

**Del juego (el slice):** una colonia con agentes que tienen necesidades, eligen
acciones, se mueven a un destino y modifican el mundo (recolectar, depositar).
Cámara controlable —que ya existe desde 5b— y visualización del estado por
material, que existe desde 5c.

### 2.2 Lo que **no** entra, y por qué

- **Pathfinding con obstáculos.** El movimiento del slice es directo al destino.
  Un A* o un flow field es un subsistema con su propio diseño y su propio
  presupuesto; meterlo aquí camufla la medición de la IA, que es lo que la fase
  existe para medir.
- **UI, texto y selección con ratón.** No hay atlas de fuentes ni picking, y los
  tres son fases propias. La consecuencia se declara abajo (§4.1): sin ellos,
  «jugable» hay que definirlo de otra manera o la fase miente.
- **Audio, física, red.**
- **Streaming y empaquetado de assets** (Fase 5d, diferida).

## 3. La contradicción del roadmap que hay que resolver

El roadmap fija como criterio de salida «slice jugable con presupuesto completo
en **p99 publicado**». La Constitución §4, **enmendada en Fase 3 y de rango
superior**, dice lo contrario: los presupuestos absolutos se evalúan **sobre la
mediana con estado térmico declarado**, porque «un p99 absoluto de una sola
corrida mide el suelo de ruido de la plataforma, no el motor».

El roadmap se escribió en Fase 0 y la enmienda es de Fase 3. **Manda la
Constitución.** Este diseño publica mediana con dispersión y estado térmico, y
el p99 como contexto, nunca como criterio. Queda propuesta la corrección del
texto del roadmap.

Segunda corrección, de §4.4: el presupuesto de CPU **se valida headless**. Con la
iGPU dibujando, la misma simulación medía 1,07 ms y ~4,5 ms. Un slice medido con
la GPU trabajando mide la plataforma.

## 4. Criterios de salida

Escritos para ser falsables. Cada uno dice **con qué instrumento** se mide,
porque el panel de 5b tumbó dos criterios por medirse con instrumentos ciegos.

1. **Presupuesto de CPU con el slice completo corriendo**, headless, sobre la
   mediana de ≥600 frames con estado térmico declarado y dispersión publicada:
   Python total ≤ 6,0 ms, con el desglose de las tres partidas de §4. **El número
   de agentes se declara junto al resultado** y no al revés: la fase no elige
   primero un número bonito.
2. **Todos los agentes deciden dentro de su ventana de rebanadas.** Instrumento:
   contador de latencia máxima de decisión por agente, en frames. Con S
   rebanadas, ningún agente puede pasar más de S frames sin decidir. Sin esto,
   «time-slicing» es indistinguible de «algunos agentes nunca deciden».
3. **La IA cambia el mundo de forma observable y verificable.** Instrumento: un
   invariante de conservación —los recursos recolectados más los que quedan en
   el mundo es constante— comprobado en un test sobre ≥1.000 frames. Un slice
   que solo *parece* que decide pasa cualquier criterio visual.
4. **Separación motor/juego auditada.** Instrumento: test estático que falla si
   el paquete del juego importa cualquier símbolo privado del motor (`_`) o
   cualquier módulo interno no exportado en un `__all__`. El criterio del
   roadmap dice «el juego solo usa API pública»; sin test es una aspiración.
5. **El coste de la IA se publica pareado contra su ausencia**, en el mismo
   proceso y alternando (§4.2), para que el número sea del subsistema y no del
   día. Es lo que permitirá decir cuánto cuesta la IA *de verdad*.
6. **Instalable:** `pip install` del motor desde un artefacto construido, en un
   entorno limpio, y el slice arranca desde esa instalación sin el repositorio
   presente. Instrumento: script de verificación en un venv temporal.

### 4.1 «Jugable»: la palabra que hay que definir o retirar

El roadmap pide un «slice **jugable**». Sin UI, sin texto y sin selección con
ratón —los tres explícitamente fuera de alcance— lo que se puede entregar es un
**simulador observable y controlable**: la cámara se mueve, la simulación
responde a órdenes por teclado, y el estado de cada agente se lee por su
material.

Esto es una **rebaja declarada del criterio del roadmap**, no un cumplimiento.
Las alternativas son subir el alcance con UI mínima (que arrastra atlas de
fuentes y picking, y probablemente parte la fase en dos como pasó con 5b) o
aceptar la definición de arriba. **El panel decide**; lo que este diseño no hace
es llamar «jugable» a algo que no lo es.

## 5. Preguntas para el panel

Las que este diseño **no** puede cerrar solo, en orden de lo que más cambiaría
la fase:

1. **¿El alcance es una fase o son dos?** El precedente de 5b pesa: aquel
   borrador metía cuatro cosas y el panel demostró que eran dos. Aquí conviven
   patrones de motor, un juego, y un release instalable.
2. **¿Cuántos agentes debe sostener el slice, y con qué mezcla de trabajo?** S11
   midió la decisión aislada. Falta el coste del conjunto: decisión + movimiento
   + extracción + render, que es donde las partidas dejan de ser independientes.
3. **El valle del time-slicing** (§1.3) tiene dispersiones de 2,24 y 3,15. ¿Se
   sostiene en proceso limpio? Si se sostiene, ¿el motor debe elegir S solo?
4. **¿El LOD de simulación paga lo que cuesta?** Un LOD es una columna más, una
   rama menos y una fuente de bugs sutiles. Con la IA a 80 ns/agente puede que
   no haga falta hasta escalas que esta fase no va a alcanzar.
5. **¿Qué le falta a la API pública** para que un juego se escriba sin tocar nada
   privado? Es el criterio 4, y hoy no hay ningún consumidor externo que lo haya
   ejercido.
6. **El `pip install`**: ¿entra en esta fase o es su propia fase? Arrastra
   versionado, artefacto, y la pregunta de qué se publica exactamente.

## 6. Estado de las mediciones

Las cifras salen de **dos corridas de S11**, seguidas, con estado térmico no
controlado y las dispersiones publicadas. Entre ellas hay un 14 % de deriva en
los absolutos, así que **ningún absoluto de este documento es normativo**: lo son
los cocientes, que es lo que §4.2 manda medir de forma pareada. Concretamente:
el factor vectorizado/escalar (7,3–9,5×) y **el factor de 308–1.038× de los tags
sobre la columna**, el más robusto de todos porque crece de forma monótona en
tres escalas y dos corridas.

Los absolutos (~97–131 ns/agente vectorizado, ~710–1.073 escalar) se publican
como orden de magnitud y **habrá que re-medirlos en proceso limpio** antes de
convertirlos en presupuesto.

**No medido, y dicho para que el recorte no se lea como cobertura:** el coste del
slice completo (solo se midió la decisión aislada); el LOD; el movimiento con
destino; la interacción con el render de 5c; el comportamiento con varios
arquetipos de agente; y el `pip install`.
