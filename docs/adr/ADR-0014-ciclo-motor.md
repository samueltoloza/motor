# ADR-0014 · El motor dirige el ciclo y posee la superficie de escena

**Aceptada en la fase 30 · 2026-12-27.** [Diseño](../design/fase30-v1.md) ·
[Panel](../design/fase30-panel.md) · [Informe](../fase30-informe.md).

## Contexto

La API admitía un bucle manual y uno integrado. El integrado interpretaba
el límite de ejecución como un índice absoluto y avanzaba el reloj al
terminar. Una reproducción de seis pasos tras restaurar el índice 450
no hacía trabajo. La demostración de plataformas llevaba su propio
bucle y la política de superficies reutilizable residía en el juego.
También había dos asignaciones de profundidad en el arranque y lecturas
que podían reaparecer al recuperar la ventana.

## Decisión

`Application` posee el reloj, el presupuesto relativo y la parada.
`Engine` posee el orden de las operaciones, el plan de sistemas, la
superficie y la entrega de observaciones. El programa puede proporcionar
dos funciones opcionales al ejecutar `Engine.run`.

```python
from engine.runtime import Engine


def update(context, dt):
    if context.app.clock.frame_index == 455:
        context.app.request_stop()


def observe(context, stats):
    print(stats.frame_index, stats.status)


engine = Engine(headless=True)
engine.start()
engine.app.clock.restore(450)
engine.run(6, update=update, after_frame=observe, fixed_dt=1 / 60)
```

El ejemplo imprime los pasos 451 a 455. El intervalo fijo se aplica una
vez por iteración, sin acumulador ni compensación del tiempo perdido.
El reloj registra el tiempo real. El orden es sondeo de eventos, ajuste
de superficie, entrada, integración de recursos, actualización, sistemas,
extracción, pases, finalización y observación. Si el sondeo detecta el
cierre, se omiten la simulación y el observador. Un sondeo iniciado
puede quedar registrado en el reloj sin producir un paso de simulación.

`run` cierra la sesión al salir, incluso ante excepciones. Para un bucle
externo se conserva `start`, `step(dt, tick=True, update=...)` y `close`
en un `finally`. Con `tick=False` el anfitrión dirige el reloj. Las
llamadas recursivas a arrancar, avanzar o cerrar durante una devolución
de control se rechazan. Para terminar el paso actual se solicita
`context.app.request_stop()`. Los plugins reciben el mismo contexto en
ambas direcciones y se desactivan antes de liberar el dispositivo.

### Recursos

`engine.render.RenderSurface` recibe el último tamaño físico y mantiene
profundidad, color opcional y ampliación. Esta clase también está
disponible para anfitriones con bucle externo. La política de cámara
queda en el consumidor. Las etapas de escena reciben el tamaño interno
y las de presentación el físico. El porcentaje es entero entre 25 y 100.
Cada eje se redondea al entero más cercano con mitades hacia arriba
y un mínimo de un píxel si la ventana tiene área positiva.

A 100 % sin HDR se dibuja sobre la superficie final. A menor resolución
se dibuja fuera de pantalla y la primera operación POST amplía la escena.
Las superposiciones posteriores conservan su resolución. HDR a escala
completa requiere un POST explícito. El destino conserva su identidad
aunque cambie su textura. El modo reducido con HDR queda excluido
hasta definir dónde aplicar el mapeo de tonos.

Un eje nulo suspende el dibujo. Los recursos previos se conservan para
la restauración al mismo tamaño. Se preparan los sustitutos antes de
retirar los anteriores. Si falla el reenlace o la retirada, se invalidan
los avisos de tamaño para reintentarlos antes de dibujar. El primer
dibujo HDR tras arrancar minimizado sustituye el destino provisional
de 1 × 1.

### Observabilidad y fallos

| Estado de `last_frame` | Interpretación |
| --- | --- |
| `idle` | Aún no hay resultado o falló el intento |
| `closed` | Se detectó una petición de cierre durante el sondeo |
| `headless` | Simulación sin dispositivo |
| `suspended` | Simulación con un eje de la ventana a cero |
| `unavailable` | Simulación, pero el dispositivo no entregó un frame |
| `rendered` | Finalizó el frame gráfico, incluso si solo hubo borrado |

La solicitud de imagen se consume al entrar en el siguiente paso.
Un duplicado se rechaza. Una solicitud desde la actualización se aplica
al paso posterior. `Frame.abort()` descarta la grabación y libera una
adquisición pendiente. Los proveedores de RHI externos deben implementar
este método idempotente. La imagen y las firmas públicas se anuncian
solo después de finalizar. Las firmas se conservan entre dibujos
estables y se comprueban contra cada pase cerrado.

## Alternativas y límites

- Conservar dos políticas de tamaño dejaba la recuperación y la limpieza
  a cargo de cada aplicación. La extracción a render permite reutilizar
  la política sin introducir dependencias del juego.
- Convertir el guion entero en sistemas ECS obligaba a mover lógica
  específica del ejemplo. El gancho previo deja al motor ordenar el
  paso y permite preservar la trayectoria de referencia.
- La referencia de CPU aísla el camino mínimo sin ventana. Medir el
  efecto de la escala en una tarjeta física requiere la
  [prueba de PC](../fase30-pc.md). El anfitrión interactivo del valle
  conserva su control de pausa e interpolación.
