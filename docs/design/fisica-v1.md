# Diseño — Fase 7: física de colisión vectorizada (`engine.physics`)

**Estado:** diseño, pendiente de panel. **Sale de:** lo que el slice demanda.

## 1. Por qué esta y por qué ahora

El roadmap dice que el orden de la Fase 7 lo decide **lo que el slice pida**. El
slice pide esto y no otra cosa: en `games/colonia` los agentes **se atraviesan
entre sí y atraviesan los montones**. `mover` avanza en línea recta hacia el
destino y nada le lleva la contraria. Es el defecto visible más grande que queda,
y no hay ningún subsistema de la lista de la Fase 7+ que se note más.

Hay una segunda razón, de arquitectura: la Fase 6 ya construyó media broad phase
sin llamarla así. `engine.ai.spatial.SpatialGrid` es una rejilla uniforme con
`rebuild`, `cell_of` y `nearest`, y su `nearest` está escrito con
`repeat`/`cumsum`/`lexsort` — el patrón exacto que hace falta para generar pares
de colisión sin un bucle por celda. Ese patrón ya demostró aquí que funciona:
bajó `nearest` de 5,07 a 2,29 ms **con salida bit-idéntica**.

### Y la deuda del reloj de pared se cierra aquí dentro, no en una fase aparte

Seis fases diciendo «cabe en el frame» sin haber medido nunca *present-to-present*.
La revisión de la 6b dejó una hipótesis **sin refutar** que dice p99 de 18,9 a
42,4 ms contra 16,6 de presupuesto, dominado por `acquire_wait`. En contra hay
otro dato ya observado: la nevada sostuvo **59.449 frames en ~17 minutos**, o sea
~58 fps, así que la **mediana** cabe con holgura y lo que está en duda es la cola.

Esto no merece una fase propia —es media hora de medición— pero **sí es la
primera tarea de esta**, porque el presupuesto de la física depende de ella. Si
la cola de pared está dominada por `acquire_wait`, el margen real para un
subsistema nuevo no es el que dice la tabla.

## 2. El problema de verdad: no hay partida presupuestaria para la física

La tabla de la Constitución §4 no tiene una línea para física. El presupuesto de
ECS es **≤ 3,0 ms** y el slice ya consume, sobre la mediana y medido en 6b:

| agentes | `sim` p50 |
|---|---|
| 2.000 | 1,83 ms |
| 3.000 | 2,29 ms |
| 4.000 | 2,41 ms |
| 5.000 | 2,12 ms |
| 20.000 | 5,67 ms |

Es decir: **quedan entre 0,6 y 1,2 ms para toda la física**, a las escalas donde
el slice cumple. Ese es el riesgo estructural de esta fase y lo que existe para
tensionar. No se resuelve pidiendo más presupuesto: o cabe, o se declara a qué
escala deja de caber.

## 3. Lo que entra en v1

Deliberadamente pequeño. Un motor de física completo es una fase que fracasa.

- **Broad phase** sobre rejilla uniforme, reutilizando la estructura existente.
- **Narrow phase de círculos en XZ** (el slice es un mundo plano): distancia
  contra suma de radios. Sin cajas, sin polígonos, sin 3D.
- **Resolución por separación posicional**, no por impulsos: los agentes de un
  colony sim no rebotan, se estorban. Una o dos pasadas de relajación.
- **Colisión contra estáticos** (los montones), que es el otro caso que el slice
  necesita.
- La instrumentación, con su control nulo y su sabotaje, desde el primer día.

## 4. Las cuatro decisiones que el panel tiene que juzgar

Se enuncian como preguntas con respuesta medible, no como diseño cerrado.

### 4.1 ¿Dónde vive la rejilla?

Hoy `SpatialGrid` está en `engine.ai`, que es **L3**. `engine.physics` también
sería L3, y dos módulos de la misma capa no deben depender entre sí. Opciones:
bajarla a L2 como estructura espacial general, duplicarla, o hacer que física
lleve la suya. **Bajarla es lo que parece correcto y es también lo que rompe
imports existentes**: hay que decidirlo con el coste de la mudanza sobre la mesa,
no por elegancia.

### 4.2 La generación de pares, que es el riesgo real

Con la rejilla construida, hay que producir la lista de pares candidatos **sin un
bucle por celda en Python**. Es el mismo problema que el GIL de `json.loads` fue
en la Fase 5: si esto no se vectoriza, la fase no tiene salida y hay que saberlo
en el panel, no a mitad de la implementación.

El camino propuesto es el que ya funcionó en `nearest`: ordenar por celda con
`lexsort`, obtener los inicios con `cumsum`, y expandir los pares dentro de cada
celda con `repeat` sobre los conteos. **El número de pares no está acotado a
priori**: crece con la densidad, y en un colony sim los agentes se apelotonan
alrededor de los montones justo cuando más importa. Hay que declarar una **cota
de pares por frame** y qué pasa cuando se alcanza — igual que la cota de
candidatos de `nearest` y con la misma disciplina, porque su fallback fue un
estado absorbente que mató la colonia en la Fase 6.

### 4.3 ¿Rejilla uniforme o sweep-and-prune?

Con radio uniforme y densidad razonablemente homogénea, la rejilla debería ganar.
Pero «debería» no es un número. Se mide pareado, y si sweep-and-prune gana, se usa
sweep-and-prune.

### 4.4 ¿Cuántas pasadas de relajación?

Una pasada deja solapamientos residuales; tres cuestan tres veces. El número sale
de medir el residuo, no de elegirlo.

## 5. Criterios de salida

Falsables en los dos sentidos: un criterio que no puede fallar no sirve, y uno
que no puede pasar tampoco. **Los umbrales marcados «(por medir)» se fijan tras
la línea base del criterio A y quedan escritos antes de implementar.**

| # | Criterio | Falla si |
|---|---|---|
| **A** | **Línea base del reloj de pared**, publicada antes de tocar nada | no se publica *present-to-present* p50/p99 con su dispersión sobre ≥3 corridas, `acquire_wait_ms` y `present_wait_ms`; **o** no se resuelve la hipótesis de la revisión (18,9–42,4 ms) confirmándola o refutándola con número |
| **B** | La física cabe en lo que queda del presupuesto | la mediana de `physics_ms` supera **(por medir)** ms a la escala declarada, **o** `sim` total pasa de 3,0 ms sobre la mediana con máquina fría |
| **C** | La broad phase se elige midiendo | no se publica el pareado rejilla contra sweep-and-prune con su control nulo, o se elige la ganadora con rangos solapados |
| **D** | Corrección: los agentes dejan de solaparse | queda algún par con penetración > tolerancia declarada al final de cualquier frame de la corrida, medido **sobre la corrida entera y no al final** |
| **E** | La cota de pares tiene fallback contable y **no absorbente** | se alcanza la cota y no se publica; **o** un agente que la alcanza queda sin resolver dos frames seguidos |
| **F** | Cero asignación por frame | `tracemalloc` mide crecimiento del **pico**, no neto, y sube por encima del techo declarado |
| **G** | El instrumento nace con su sabotaje | los benchmarks de esta fase no traen control nulo **y** al menos dos corrupciones sembradas que el criterio tenga que cazar, ejecutadas y publicadas |
| **H** | El slice lo usa y se ve | `games/colonia` no consume la física, o la consume y el número de agentes sostenible no se re-publica con el coste añadido |

El criterio **G** es nuevo y no viene del roadmap: viene de que las dos últimas
revisiones adversariales encontraron **26 defectos y ninguno en el motor**. Todos
estaban en los aparatos de medir. Un instrumento que no nace con su propio
sabotaje ya ha demostrado dos veces que no vale.

## 6. Lo que esta fase NO hace

- **Nada de 3D.** Círculos en XZ. El slice es plano.
- **Sin rotación, sin cuerpos rígidos, sin restricciones, sin *continuous
  collision*.** Un agente rápido puede atravesar una pared fina y se declara.
- **Sin masas ni fuerzas.** Separación posicional, no dinámica.
- **No arregla la deuda heredada**: cocientes del kernel de IA, criterio 5,
  spawn/despawn de `Recurso` en caliente y máquina fría siguen abiertos, salvo lo
  que el criterio A y B obliguen a medir en frío.
- **No reabre el release.** Sigue parado por decisión, y bloqueado por el nombre.

## 7. Riesgos

- **La generación de pares no se vectoriza** y la fase se queda sin salida. Es el
  riesgo que el panel existe para detectar *antes* de escribir código.
- **No cabe en el presupuesto** a las escalas del slice. Es un resultado
  aceptable si se publica con la escala a la que sí cabe; no lo es maquillarlo.
- **La cola de pared resulta dominada por `acquire_wait`** y el margen real es
  menor que el de la tabla. Entonces el criterio B se re-deriva contra lo medido,
  no contra la tabla.
- **La densidad hace estallar los pares** justo alrededor de los montones, que es
  donde el slice se juega su conservación. La cota y su fallback son la mitigación
  y son criterio de salida, no un detalle.
