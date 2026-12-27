# ADR-0015 · Simulación fija y presentación independiente en el motor

**Aceptada el 2026-12-27 · Fase 31** · [Diseño](../design/fase31-v1.md)
· [Panel](../design/fase31-panel.md) · [Informe](../fase31-informe.md).

## Contexto

El [ciclo de la fase 30](ADR-0014-ciclo-motor.md) admite un intervalo
constante por iteración. A 30 presentaciones por segundo daba 30 pasos y
a 144 daba 144. El motor tenía un reloj acumulador y particiones de
sistemas, pero quedaba en manos del anfitrión hacerlos funcionar juntos.
Una pausa que ejecute escrituras con intervalo cero modifica las versiones
de las tablas ECS. Además, el contador de una partida debe representar la
simulación que produjo sus datos.

## Decisión

El modo se elige pasando `game_clock=GameClock()` a `Engine`. La ruta
sin ese argumento conserva la ejecución histórica con una pasada en el
orden del plan completo.

```python
from engine.core import GameClock
from engine.ecs import SystemPhase, system
from engine.runtime import Engine


@system()
def integrate(ctx):
    # ctx.frame es el índice del paso en curso.
    pass


@system(phase=SystemPhase.PRESENTATION)
def display(ctx):
    # Aquí ctx.frame es el índice de pared.
    # ctx.simulation_frame y ctx.interpolation_fraction sirven para la vista.
    pass


engine = Engine(headless=True, game_clock=GameClock(fixed_dt=1 / 60))
engine.add_system(integrate)
engine.add_system(display)
engine.run(144, fixed_dt=1 / 144)
assert engine.game_clock.sim_frame == 60
```

`GameClock.fixed_dt` es el intervalo de simulación. El argumento
`fixed_dt` de `run` permite inyectar intervalos de entrada repetibles.
Sin él se usa el intervalo real de pared en el modo integrado. Así
el reloj contabiliza todos los descartes y limita el trabajo a ocho
pasos por iteración. El modo clásico sigue usando el intervalo limitado
de `FrameClock`. La telemetría de aplicación conserva el intervalo real
en ambos casos.

### Orden y controles

1. Se sondean eventos y se consolidan la entrada y los recursos una vez.
2. `before_frame(context, dt)` se ejecuta una vez. Es el lugar para leer
   pulsaciones, pedir una pausa o cambiar la escala. Si se reanuda aquí,
   el intervalo transcurrido en pausa no se incorpora a la simulación.
3. Se calcula el presupuesto de pasos con el acumulador. Para cada paso,
   `update(context, dt)` recibe el intervalo fijo y ve el índice en curso
   en `context.simulation_frame`. Después se ejecuta SIMULATION y se
   aplican las barreras de comandos. Solo entonces se confirma el índice
   en `context.game_clock.sim_frame`.
4. PRESENTATION recibe el intervalo de pared, `wall_frame`, el último
   `simulation_frame` confirmado y el peso `interpolation_fraction`.
   Se ejecuta también en pausa, sin ventana o con la superficie suspendida.
   La extracción y el dibujo requieren una superficie disponible y
   ocurren como máximo una vez.
5. `after_frame(context, stats)` observa la iteración. El límite de
   `run` cuenta iteraciones de aplicación. Para el anfitrión externo,
   `step(dt, tick=True)` avanza además el reloj de aplicación. Si se
   omite el tick, `game_clock.wall_frame` sigue contando cada iteración
   del acumulador.

El reloj tiene un único conductor durante la sesión. El anfitrión usa
`pause()`, `request_step()` en pausa, `resume()` y `scale`. Un avance
suelto consume una iteración y mantiene la pausa. `advance()` y
`step_once()` siguen disponibles para relojes externos. Si se pide
detener, pausar o poner a cero la escala dentro de la actualización,
termina el paso actual y el resto del presupuesto cuenta como descartado.

La fracción de presentación vale 1 en pausa, a escala cero y al reanudar
hasta confirmar otro paso. El acumulador sigue conservando su fracción
propia mientras está pausado. La vista decide qué valores interpolar.
Interpolar entre dos muestras anteriores introduce un paso de latencia.

### Plan y fallos

Se preparan las selecciones de fases al construir el plan. La selección
conjunta conserva el orden original. Cada sistema marcado `main_thread`
ocupa su propia etapa, que los ejecutores incluidos ejecutan en el hilo
llamante. El anfitrión con ventana debe conducir el motor desde el hilo
principal. En PERF se reutiliza la estadística de la pasada cuando sus
valores no cambian. Los recuentos de sistemas y etapas de `ScheduleStats`
describen el plan construido, incluso al filtrar.

`FramePhaseStats` añade los dos índices, los pasos ejecutados y descartados
en esa iteración, el peso de presentación y `presentation_ms`. Esta última
partida es el tiempo de CPU de los sistemas de presentación. La grabación
de comandos gráficos se sigue midiendo aparte.

La cuarentena de una recarga requiere dos iteraciones con simulaciones
confirmadas y presentación correcta. Ante fallo en cuarentena se vuelve
al plan anterior y a sus símbolos de módulo y clases sustituidas. Se
publica `recovered` y se omite el dibujo de ese intento. No se reejecutan
automáticamente los sistemas fallidos. Las operaciones ya realizadas
sobre el mundo y las mutaciones internas de objetos compartidos pueden
persistir. La copia de símbolos es superficial. Un error ordinario se
propaga y descarta el presupuesto pendiente sin adelantar la simulación.

### Persistencia

`save_game` conserva el índice confirmado en el campo existente del
formato de mundo. `load_game` requiere un mundo vacío, valida que el
índice no sea negativo antes de instalar las tablas y mantiene los
contadores de pared de la sesión con reloj integrado. Descarta la
fracción anterior y las solicitudes pendientes. Guardar y cargar se hace
entre iteraciones, por ejemplo desde el observador. No se serializan
las preferencias de pausa, escala o intervalo.

## Alternativas y límites

Un bucle externo por consumidor obliga a duplicar la lógica de pausa,
errores y guardado. Sustituir el comportamiento anterior globalmente
habría cambiado los ejemplos con un paso por iteración. La opción de
reutilizar `GameClock` permite migrar gradualmente. La igualdad de estado
durante la pausa requiere que la presentación y los controles respeten el
mundo de simulación. La [sonda de PC](../fase31-pc.md) permite verificar
visualmente la interpolación en una GPU física.
