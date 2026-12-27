# Fase 32 · El Valle sobre Engine

[Diseño](design/fase32-v1.md) · [Panel](design/fase32-panel.md) · [ADR-0016](adr/ADR-0016-valle-engine.md) · [Revisión](fase32-revision.md)

## Evidencia del servidor

Sobre c3c2d95, el juego interactivo y la ruta automática se ejecutan en
Engine.run. La referencia y la ejecución en tandas de ocho coinciden en la
posición final, la victoria y los 585 pasos. El [procedimiento de PC](fase32-pc.md)
conserva el acta de cada prueba física por separado.

En una corrida exploratoria a 401 × 311, escala 50 % e interpolación,
Microsoft Basic Render Driver D3D12 dibujó 315 imágenes y se alcanzaron
7/7 hitos. La CPU activa p50/p99 fue 3,49/12,91 ms y la espera de envío
25,97/49,92 ms. Hubo 35 pasos descartados en tiempo real. Esta observación
incluía el coste de arranque antes de mover el origen de tiempo. No se
extrapola al PC. La espera incluye trabajo de envío y presión del driver.

## CPU

Xeon Bronze 3106, CPython 3.14.5 con GIL. Sin sensor térmico, sin atribuir
estado frío. En `python -m benchmarks.phase32_valley --headless --perfil`,
cinco rondas de 500 pares alternos sobre el mismo tramo interpolado,
sesión autónoma e integrada dieron p50/p99 de 0,476/0,856 y 0,533/0,904 ms.
Los cocientes B/A fueron 1,126, 1,123, 1,119, 1,121 y 1,114. La mediana de
diferencias fue +0,054 ms por paso con el ciclo completo. En el control
B/B fueron 0,988, 0,999, 0,991, 0,989 y 1,001. Suelo 2,519 y 2,582 ms,
dispersión 1,103 y 1,118. El perfil se ejecutó aparte. El coste integrado
incluye el planificador y la contabilidad de fases.

## Verificación y límites

La validación con GPU y mando físicos sigue pendiente por indicación expresa
del director. El script agrupa F25 en frío, F29, F30, F31 y la partida
interactiva. Las pruebas de servidor usan render por software y mando
simulado. No se acredita hardware físico.

El CI local con hardware pasó Ruff, 387 archivos formateados, 2.777 pruebas
en 1.353,30 s y el arranque ECS. Una prueba omitida, tres fallos esperados.
La verificación informativa sin GIL no arrancó por el intérprete ausente.

En la prueba aislada de 60 imágenes de Gargantua hubo una pérdida entre 516
bloques. El ejemplo corto de plataformas a máxima velocidad perdió tres entre
554. La ruta del Valle no reproduce sonido por defecto. Para comprobarla
acoplé el mezclador y NullDevice del ejemplo mediante el observador público.
Sin acompasar y empujando una sola mezcla por vuelta, las pérdidas variaron
entre 0 y 39 en cinco corridas hasta meta. Al respetar los 60 Hz y producir
según los huecos del anillo hubo **0/1826, 0/1827 y 0/1827** en tres
recorridos completos de 585 pasos y siete hitos. El resultado de cero se
limita al ensayo acompasado con dispositivo simulado. No garantiza ausencia
de interrupciones en cualquier carga ni mide una tarjeta de sonido.

Reproducción desde la raíz con el intérprete del proyecto.

```python
import time
import tempfile
import pathlib
from games.plataformas.__main__ import _pista_de_audio
from games.plataformas.jugar_valle import valle, recorrido
from engine.audio import AudioRing, NullDevice, Mixer, Voice
level=valle.cargar()
with tempfile.TemporaryDirectory() as folder: sound=_pista_de_audio(pathlib.Path(folder))
for turn in range(3):
 ring=AudioRing()
 device=NullDevice(ring)
 mixer=Mixer()
 mixer.add(Voice(sound,azimut=0.,bucle=True))
 while ring.push(mixer.mezclar()): pass
 def observe(state):
  global origin
  if state.pasos==1:
   origin=time.perf_counter()
   device.start()
  while ring.pendientes<ring.profundidad: ring.push(mixer.mezclar())
  time.sleep(max(0,origin+state.pasos/60-time.perf_counter()))
  if state.victoria: device.stop()
 try: result=recorrido(level,observar=observe)
 finally: device.stop()
 print(turn,result.hitos,result.pasos,device.underruns,device.bloques_consumidos)
```
