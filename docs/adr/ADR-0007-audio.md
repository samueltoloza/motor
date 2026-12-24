# ADR-0007 — Audio: backend, cruce del GIL y contrato del hilo de tiempo real

**Estado:** Propuesto · **Fecha:** 2026-08-07

Este ADR es **requisito de apertura** del subsistema 4 de la Fase 10: el diseño
([fase10-v2.md §7](../design/fase10-v2.md)) prohíbe empezar el audio sin él,
porque es la primera concurrencia de tiempo real del motor y la Constitución §3
prohíbe apoyarse en el build free-threaded. También cierra el hueco 4 de la
lista blanca del Nivel A, que quedó nominado —«`sounddevice`/SDL3»— y sin fijar.

## Contexto

Un flujo de audio no tiene *frame skip*. Un fotograma tarde se ve como un tirón;
un bloque de audio tarde se oye como un chasquido, y el oído lo detecta a
umbrales que el ojo ni roza. El plazo, con el tamaño de bloque que este ADR
adopta, es de **5,3333 ms** (256 muestras a 48 kHz).

La pregunta que el diseño exige responder no es qué biblioteca usar. Es **cómo
se cruza el GIL sin *underruns***. Y esa pregunta ya tiene respuesta medida en
este proyecto desde la Fase 5: `json.loads` y `zlib.decompress` **retienen el
GIL de forma atómica** —68–71 ms para un JSON de escena glTF—, y ningún hilo de
Python corre mientras tanto. Ese hallazgo refundó la carga de assets. Aquí
vuelve, contra un plazo cuarenta veces más corto.

### Lo medido en esta máquina, contra el plazo de audio

Hilo periódico despertándose cada 5,3333 ms, 400–600 bloques, sin dispositivo de
audio: se mide el planificador del sistema y el GIL, no PortAudio.

| Brazo | p50 de retraso | p99 | máx | Bloques fuera de plazo |
|---|---|---|---|---|
| Nulo (proceso ocioso) | 0,5072 ms | 0,9406 ms | 1,0174 ms | **0,000 %** |
| Nulo, repetido | 0,5284 ms | 1,0786 ms | 1,6054 ms | 0,000 % |
| Dos hilos con carga mixta de GIL | 0,3831 ms | 1,0511 ms | 1,1602 ms | 0,000 % |
| **`zlib.decompress` (48 MiB) en otro hilo** | 4,0046 ms | **36,0806 ms** | 49,2490 ms | **46,500 %** |
| **`json.loads` (12,1 MB) en otro hilo** | **1.704,5 ms** | 7.188,5 ms | 7.248,2 ms | **100,000 %** |

Tres lecturas, y las tres mandan sobre el diseño:

1. **El suelo de la plataforma es holgado**: p99 de ~1,0 ms contra un plazo de
   5,3333 ms deja **4,3 ms** de margen. Despertarse a tiempo no es el problema.
2. **La carga de GIL corriente tampoco lo es.** Dos hilos machacando numpy y
   aritmética interpretada no sacaron un solo bloque de plazo.
3. **Un retenedor atómico del GIL lo destruye todo.** No degrada: aniquila. El
   46,5 % y el 100 % no son curvas, son interruptores.

El panel de la Fase 10 midió además que el suelo **no es estacionario**: un
proceso ocioso perdió hasta el **6,0230 %** de los bloques con p99 de 31,39 ms en
una corrida, y **0,0000 %** en la repetición inmediata. Mis dos brazos nulos
salieron los dos a 0,000 %, lo que **no refuta** aquella medición: confirma que
la magnitud varía entre corridas. Por eso el brazo nulo es obligatorio en cada
medición y no una calibración que se hace una vez.

## Decisión

### 1. Backend: `sounddevice` (PortAudio), entrada 4 de la lista blanca

Se fija `sounddevice` y se descarta SDL3 y `miniaudio` para esta versión.

El argumento decisivo es de **frontera**, no de API: la rueda publicada es
`sounddevice-0.5.5-py3-none-win_amd64.whl` — **pura de Python, con la DLL de
PortAudio dentro**. No depende del ABI de CPython, así que una versión nueva del
intérprete no puede dejar el motor sin audio. `miniaudio` resuelve a
`miniaudio-1.71-cp314-cp314-win_amd64.whl`: extensión C atada a `cp314`, que es
justo la clase de acoplamiento que la Constitución §2 pide evitar en la
frontera. Comprobado ejecutando el resolutor, no leyendo documentación.

Cumple los cuatro criterios de admisión del Nivel A: es frontera de OS, publica
rueda oficial para Windows, PortAudio suelta el GIL en su hilo nativo, y queda
detrás de una interfaz propia (`AudioDevice`), que es la que el resto del motor
ve.

### 2. El callback es de copia, no de mezcla

El callback de PortAudio corre en un **hilo nativo** y, al llamar a Python,
adquiere el GIL. Por tanto:

- La mezcla ocurre en un productor único, con numpy, y deja el resultado
  en un **anillo de bloques preasignado**. El callback sólo consume.
- **El callback solo copia** un bloque del anillo a la salida: una asignación de
  `memoryview`, sin asignar memoria, sin tocar el GC y sin ramas de longitud
  variable. Es el mismo principio que el hot path de la RHI.
- **Si el anillo está vacío, el callback escribe silencio y cuenta el fallo.**
  Nunca bloquea, nunca espera y nunca reutiliza el bloque anterior: repetir el
  último bloque disimula el *underrun* y lo vuelve inmedible, que es peor que
  oírlo.

### 3. El invariante que hace posible el audio, escrito como invariante

> **Mientras haya un flujo de audio abierto, ningún hilo del proceso ejecuta una
> operación que retenga el GIL de forma atómica más de un plazo de bloque.**

No es una recomendación: es la condición sin la cual los números de arriba dicen
que el audio no funciona. Y **el motor ya la cumple en runtime por decisión de
la Fase 5**: el cocinado de assets convierte glTF y PNG a formatos crudos
memmapeables *en importación*, precisamente porque `json.loads` y
`zlib.decompress` retienen el GIL. El runtime abre crudo con memmap (0,73 ms
contra 27,5 ms de cocinar).

Consecuencias operativas:

- El cocinado **no corre con audio abierto**. En modo desarrollo, donde la
  recarga en caliente sí puede cocinar, el flujo se **pausa explícitamente** y se
  reanuda; el corte se declara en el contador de *underruns* en vez de fingir que
  no pasó.
- Cualquier dependencia futura que retenga el GIL atómicamente entra por la
  lista blanca **con esta medición repetida**, no por analogía.

### 4. Profundidad del anillo: 8 bloques (42,7 ms)

> **Enmienda de la fase 25.** En el servidor, trece consumos por fotograma
> agotan la reserva de ocho. La escena completa tiene un productor independiente
> que comprueba el espacio cada medio plazo, mezcla sólo los bloques libres y
> se detiene al cerrar. El hilo de dibujo publica el azimut. La lista de voces
> se configura antes del arranque y el consumidor conserva su cadencia.
> El retenedor atómico del GIL sigue siendo una limitación.

> **Enmienda del 2026-08-07, traída por el slice.** Este apartado decía **4
> bloques** y el razonamiento era del CONSUMIDOR. Estaba incompleto: lo que ata
> el anillo es el **PRODUCTOR**, que en un motor rellena una vez por frame. La
> profundidad tiene que cubrir el **periodo del frame** (16,7 ms a 60 Hz), no el
> plazo del bloque (5,3 ms). Medido sobre el slice completo de Gargantua con
> cinco pases abiertos, 60 frames: profundidad 4 → **5,79 %** de *underruns*;
> profundidad 8 → **0,00 %**; 16 y 32 → 0,00 %. Ocho es el primero que cierra.
>
> Y un segundo hallazgo del mismo sitio: **el flujo se abre después del arranque
> del motor**. Abierto antes, el contador cuenta la compilación de pipelines y
> la generación de la tabla BRDF —36,2 ms— como *underruns* del frame loop. El
> slice publicaba un 7,77 % que era exactamente eso.

Ocho bloques de 256 muestras a 48 kHz. La cota la pone el productor, no el
consumidor: **2,5× el periodo del frame** a 60 Hz. Por el lado del consumidor
sobra de largo —el p99 del despertar es ~1,0 ms y el máximo observado 1,6054 ms—,
y por eso el razonamiento original, que solo miraba ese lado, se quedó corto.

Lo que **no** cubre ninguna profundidad razonable es un retenedor atómico del
GIL: 36 ms de p99 se comerían 7 bloques y 1,7 s se comería el anillo 40 veces.
Por eso el punto 3 es un invariante y no un parámetro de sintonía.

### 5. Contrato de espacialización, y su dominio declarado

El bus de salida es **estéreo**, y eso fija el alcance de lo que se puede
prometer. Con dos canales y una sola diferencia de amplitud hay **un grado de
libertad**, y el azimut tiene dos: el cono de confusión delante/detrás **no se
resuelve**. El panel lo midió: σ = 0,0000° en el arco frontal con bloques de ≥64
muestras, y error de **180,00°** en azimut 180°.

Por tanto:

- **Dominio declarado: `azimut ∈ [−90°, +90°]`.** Restringirlo no es aflojar el
  criterio: es no medir lo que el estéreo no puede dar. Prometer el círculo
  completo con dos canales sería prometer una magnitud que el bus no transporta.
- **La ley de panorama es de potencia constante** (seno-coseno), no lineal. La
  lineal tiene un agujero de potencia de **2,77 dB** en el centro, y el subcriterio
  de potencia total constante (≤0,5 dB) es lo único que separa la ley sana de la
  rota — porque una ley rota leída con **su propio** decodificador da 0,000° de
  error sobre 40 azimuts. Ese espejo es el error de la Fase 8 repetido en otro
  subsistema, y el decodificador se deriva de la teoría cerrada con un test que
  exige que **las dos convenciones NO coincidan**.
- **El azimut se mide con una sola voz activa.** Dos voces de igual ganancia a
  ±45° decodifican −0,57°, error de 44,43°: la mezcla no es invertible. La mezcla
  tiene su propio subcriterio, con el **número de voces publicado**.

### 6. Observables obligatorios

`underruns`, `bloques_escritos`, `voces_activas`, `profundidad_del_anillo` y
`suelo_p99_por_bloque_ms` del **brazo nulo de la misma corrida**. Sin el último,
el suelo de la plataforma se le imputa entero al motor — que es exactamente lo
que la Fase 6b aprendió con el p99 de esta máquina, aplicado a otra magnitud.

## Alternativas descartadas

- **Mezclar dentro del callback.** Convierte cada asignación de numpy y cada
  ciclo del GC en un riesgo de chasquido, y mete la mezcla en un hilo donde no se
  puede depurar. El coste de la copia extra es un `memcpy` de 2 KiB.
- **Hilo de audio en el build free-threaded.** Constitución §3: `3.14t` es upside,
  no fundamento, y además el problema no es el GIL entre hilos de Python — es el
  retenedor atómico, que en free-threaded tampoco desaparece por sí solo.
- **`miniaudio` o SDL3.** Extensión atada al ABI de CPython la primera; superficie
  enorme para lo que aquí se necesita la segunda. Sustituibles detrás de
  `AudioDevice` el día que haga falta, que es justo el punto de tener la interfaz.
- **Prometer azimut sobre el círculo completo.** No hay umbral que lo haga
  cumplible con dos canales; exigiría HRTF y un bus binaural, que es otro
  subsistema con su propio ADR.
- **Repetir el último bloque cuando el anillo se vacía.** Suena mejor y hace el
  fallo invisible. Un fallo invisible no se arregla.

## Riesgos y mitigaciones

- **El invariante del GIL se rompe por una dependencia nueva** → toda entrada a la
  lista blanca repite la medición de esta tabla; el brazo con retenedor atómico es
  parte del banco.
- **El suelo no es estacionario** (6,0230 % contra 0,0000 % en corridas
  consecutivas del panel) → brazo nulo **en cada** medición, y el veredicto se
  emite contra el suelo de esa corrida, no contra uno histórico.
- **El dispositivo de audio no existe en CI** → los tests de espacialización
  operan sobre el búfer de salida, no sobre el dispositivo; solo el flujo real
  necesita hardware y va marcado como tal.
- **La pausa por cocinado en modo desarrollo se vuelve costumbre** → se cuenta y
  se publica; una sesión con pausas frecuentes es un dato, no una anécdota.

## Qué autoriza este ADR

Abrir el subsistema 4 (audio espacial) de la Fase 10, con el criterio C4 en la
forma que fijó el panel: azimut ≤1° **sobre el arco frontal**, potencia total
constante ≤0,5 dB, una voz para el azimut y contador de voces para la mezcla, y
*underruns* con brazo nulo obligatorio.
