# Informe de Fase 6 — Vertical slice con IA por-entidad

**Fecha:** 2026-08-01 · **Estado:** implementación cerrada; **pendiente la
revisión adversarial** (paso 4 del proceso).
Máquina de referencia: i7-1065G7 + Iris Plus, Windows 10, CPython 3.14.6.
Deriva térmica **no controlada**. Ningún absoluto de este informe es normativo:
lo son los cocientes pareados intra-proceso con su control nulo publicado.

## 1. Lo que entrega la fase

**Del motor** — `engine.ai` (L3, y **sin dependencias de L0**, que es lo que
permite validar el presupuesto de CPU headless):

1. **Utility AI por lotes** con la formulación fijada, curvas de respuesta y
   disponibilidad por acción.
2. **Time-slicing** con su instrumento de latencia y de cobertura.
3. **Consulta espacial de objetivo** con cota de candidatos, reconstrucción
   amortizada y fallback contable.

**Del juego** — `games/colonia`: agentes con necesidades que deciden, eligen el
montón libre más cercano, caminan, recolectan y depositan. Paquete separado, solo
API pública, verificado por un auditor estático.

**Tres defectos del motor** que el panel de diseño destapó (§6).

## 2. Criterios de salida

| Criterio | Resultado |
|---|---|
| **1a — CPU headless**, ECS ≤ 3,0 ms | ✅ a **5.000 agentes: 1,98 ms**. ❌ a 10.000 (3,17) y 20.000 (4,15). El número de agentes se declara, no se elige |
| **1b — el conjunto con GPU** | ✅ a 5.000: sim 2,60 + extract 0,10 + render 0,55 = **3,38 ms**; las tres partidas cumplen; máx 6,14 ms (< 16,6); pico/mediana 1,82× |
| **2 — todos deciden en su ventana** | ✅ **latencia máxima 7 frames con S=8**, y **0 agentes que no decidieran nunca**, con `frame_index` final 630 publicado |
| **3 — el mundo cambia, observable** | ✅ 14.024 recolecciones, 3.482 almacenado, **83,6 % de los agentes activos con destino** (suelo 80 %), conservación intacta en los 600 frames |
| **4 — separación motor/juego** | ✅ auditor con las dos mitades (imports **y** atributos privados): 8 de 8 roturas sembradas, 0 falsos positivos. Cazó **una rotura real mía** |
| **5 — coste de la IA, pareado** | ⚠️ **por debajo del ruido del instrumento**: cociente 1,0055 con control nulo 1,0435. Ver §5 |
| **6 — instalable** | ✅ `uv build` → venv limpio → `pip install` → el slice corre **fuera del repositorio**. Script: `scripts/verificar_instalacion.py` |

**El slice sostiene ~5.000 agentes dentro del presupuesto**, no los ~20.000 que
la extrapolación de la decisión aislada sugería. La diferencia es todo lo que no
es decidir, que es la mitad que el diseño v1 no modelaba.

## 3. La corrección al panel, con número

El panel prescribió dos cosas incompatibles para el kernel: `matmul` contra pesos
`(M,K)` **y** layout `(K,N)`. Medido pareado, con control nulo 1,027 y salidas
verificadas idénticas:

| Layout | ns/agente | cociente |
|---|---|---|
| `(N,K)` — features `(n,M)` × pesos `(M,K)`, `argmax` axis=1 | 55,3–63,1 | 1,00 |
| `(K,N)` — pesos `(K,M)` × features `(M,n)`, `argmax` axis=0 | 83,0–139,6 | **1,50–2,26×** |

Se implementa `(N,K)`. La razón es que el `argmax` sobre `axis=0` de un `(K,N)`
salta en memoria una vez por agente.

## 4. Los cuatro fallos que el slice encontró de sí mismo

Ninguno lo vio la vista: los cuatro los cazó un instrumento.

**La colonia congelada.** Con todas las consideraciones cerca de cero, todas las
puntuaciones valen casi lo mismo y `argmax` elige por el peso residual. La
primera política tenía tres consideraciones que valían 0 al arrancar y el peso
más alto de la fila viva era el de «descansar»: **los 3.000 agentes descansaron
para siempre**, con la conservación de recursos **intacta** y cero recolecciones.
Es exactamente el escenario que el panel predijo, y **el invariante solo lo
habría aprobado**. Una política de utility AI necesita una consideración que
empuje al estado de arranque.

**Los que iban a depositar no se movían.** «Tener destino» exigía un objetivo
reservado, y el almacén no lo es: 278 recolecciones y **0 depósitos**.

**La consulta espacial corría para todos cada frame** en vez de por rebanada:
**10,04 ms de sim con 3.000 agentes**, o sea 3,3× el presupuesto entero del ECS.
El diseño lo prescribe y la primera implementación lo incumplió.

**Comida creada de la nada.** Con plazas múltiples por montón, varios agentes
comparten objetivo, y `cantidad[objetivos] -= 1` con índices **duplicados** resta
una sola vez mientras todas las cargas suben. Lo cazó el invariante de
conservación en los 600 frames — es justo para lo que está.

## 5. El coste de la IA no se puede resolver: es demasiado pequeño

El criterio 5 pide el coste pareado contra su ausencia. Con el instrumento que el
panel nombró —dos `Schedule` sobre un `World`, alternando **frame a frame** con
inversión intra-par, midiendo `sim_ms`—:

| | mediana | rango | 
|---|---|---|
| con IA / sin IA | **1,0055** | 0,998–2,864 |
| control nulo (dos brazos idénticos) | **1,0435** | 0,966–1,061 |

**El efecto es menor que el ruido del propio instrumento.** No es un fallo de
medición: es la respuesta. Con S=8, el sistema de decisión procesa 625 de 5.000
agentes por frame a ~50 ns cada uno — del orden de **0,03 ms sobre un frame de
3,2**. La utility AI vectorizada y troceada, que es el riesgo estructural que
esta fase existía para tensionar, **no es la restricción activa**.

Nota metodológica que costó una iteración: alternar por **bloques** de 120 frames
daba un control nulo de **0,86 con rango 0,63–1,37** — más ruido que el efecto. Un
slice con estado hace que dos bloques consecutivos no vean el mismo mundo.
Alternando frame a frame, el control nulo baja a 1,04 con rango 0,97–1,06.

## 6. Los tres defectos del motor

**`reload_gameplay` no puede añadir sistemas y decía `ok=True`.** Reconstruye el
schedule desde `system_targets()` —la foto de *antes*—, así que un `@system` nuevo
se ignora. Ahora `ReloadReport` compara los declarados contra los del schedule.

**Y la otra mitad resultó peor de lo que el panel creía.** `importlib.reload`
reutiliza el `__dict__`, así que un `@system` **borrado del fuente no desaparece
del módulo**: se re-resuelve por nombre sin error y **sigue ejecutándose con su
cuerpo viejo**. Ni lanzaba ni se revertía. Se detecta por identidad del objeto:
una definición que el fuente nuevo ejecuta produce un objeto función nuevo; un
fantasma conserva el mismo (`mover is antes_mover` → False, `frenar is
antes_frenar` → True).

**`Engine.step()` no avanzaba el reloj de frames.** Dos entradas públicas que hay
que llamar en pareja, con un modo de fallo silencioso: un troceado que lea
`ctx.frame` sin avanzarlo no trocea nada y su instrumento daría PASA. Ahora
`step(dt, tick=True)`.

**`engine/__init__.py` no declaraba `__all__`**, del que depende el criterio 4.

## 7. Dos optimizaciones con número

**`nearest` iteraba por profundidad de celda**: decenas de llamadas de numpy sobre
arrays diminutos, que es un impuesto de ~1 µs cada una y no una optimización.
Reescrito para tomar todos los candidatos de una celda de golpe (`repeat` +
`lexsort`): **5,07 → 2,29 ms** de sim con la simulación **bit-idéntica** (10.066
recolecciones y 2.793 almacenado en las dos versiones).

**El tamaño de celda se deriva de la densidad**, no es constante. Con celda fija
el slice escalaba superlinealmente —2,29 ms a 3.000 agentes, 6,31 a 10.000 y
**36,2 a 20.000**, porque a 22.000 recursos había 55 por celda y cada agente
comparaba contra ~1.375. Dimensionada a ~4 candidatos por celda, 20.000 agentes
bajan a **4,15 ms: 7,6×**.

## 8. Deuda declarada

- **La tasa de fallback de la consulta espacial es del 66–80 %** a las escalas
  medidas: la escena está saturada y cada consulta fallida gasta su anillo de
  celdas. Está **publicada** por el arnés, no escondida. Bajarla exige más
  plazas, más montones o un fallback que amplíe el radio.
- **Un solo arquetipo de agente.** Con varios, `[turno::S]` deja de repartir a
  todos y el criterio 2 deja de salir gratis. Es la grieta que el panel señaló y
  que esta fase tampoco cierra.
- **El LOD de simulación no se construyó** (el panel lo bajó a pregunta) y el
  slice **no lo necesitó**: la decisión no es la restricción activa (§5).
- **`world.snapshot()` sigue sin existir**, y por eso el criterio 5 no puede
  restaurar el mundo entre brazos.
- **Sin UI, texto ni selección**: «jugable» sigue siendo la rebaja declarada a
  *simulador observable y controlable*.
- El nombre de distribución `motor` **podría estar ocupado en PyPI**; sin red
  para comprobarlo. El criterio 6 no exige publicar.

## 9. Estado de las mediciones

Normativos: los cocientes pareados con control nulo publicado —el layout del
kernel (1,50–2,26×), el coste de la IA (1,0055 contra nulo 1,0435)— y los cruces
estructurales (0 agentes sin decidir, 0 frames con conservación rota, 8 de 8
roturas cazadas).

**No medido:** el tiempo de GPU (todo lo de esta fase es CPU de Python; que el
frame quepa en 6 ms no dice que quepa en 16,6 de pared); el escalado del slice
completo por encima de 20.000 agentes; varios arquetipos de agente; el
multi-hilo; la memoria con el asignador; y la recarga en caliente **durante** el
slice con GPU.
