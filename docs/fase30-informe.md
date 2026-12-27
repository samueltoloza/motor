# Fase 30 · Ciclo y presentación en el núcleo del motor

**2026-12-27 · Base local `133ec15`.** Una sola entrega local.
[Diseño](design/fase30-v1.md) · [Panel previo](design/fase30-panel.md) ·
[ADR-0014](adr/ADR-0014-ciclo-motor.md) · [Revisión](fase30-revision.md) ·
[Pruebas en PC](fase30-pc.md).

## Resultado

El núcleo conduce una sesión completa con o sin ventana. El ejemplo
de diagnóstico requiere únicamente la API pública. La aplicación de
plataformas usa el mismo ciclo en su ruta guionizada. La deuda 60
queda resuelta. Se mantienen las mecánicas, los contenidos y la política
de cámara del consumidor.

### N1 · Control de la ejecución

Con el reloj en 0, solicitar 0 o 1 iteraciones produce exactamente 0 o
1 ticks. Desde los índices 5 y 450 se ejecutan las seis simulaciones
pedidas y el reloj termina en 11 y 456. El caso 450 antes ejecutaba
cero. DEV y PERF pasan la misma comprobación. En una muestra sintética
de 500 ms de reloj, la simulación recibe 1/60 s y la telemetría
registra los 500 ms.

La prueba de orden observa sondeo, entrada, actualización, sistemas,
apertura de frame, extracción, dibujo, finalización y observación. El
cierre detectado en el sondeo produce cero actualizaciones y cero
aperturas de frame. Se comprueban la parada voluntaria, los fallos de
arranque, las excepciones de los callbacks, el contexto de los plugins
y el estado previo del GC. La revisión detectó reentradas en el
observador y el cargador. Los [casos corregidos](fase30-revision.md)
forman parte de la batería.

### N2 y N3 · Recursos y diagnóstico

La construcción y el arranque pasaron de dos asignaciones de profundidad a
una. Suspender y restaurar el mismo tamaño conserva la profundidad. El
primer tamaño distinto asigna la segunda y destruye la anterior. Un
segundo cierre no vuelve a destruir recursos. A escala de 50 %, tanto
321 × 187 como 322 × 188 requieren un destino de 161 × 94 y lo comparten.
Una captura de la primera ventana verifica 240.108 bytes RGBA rojos
en salida directa, reducida y HDR. Se probó cambiar dos veces de tamaño
antes del mismo paso y recuperar un frame tras una solicitud inválida.

Cuando la superficie no está disponible, la captura no pasa al siguiente
paso. Un fallo al sondear o dibujar deja vacías las firmas y los píxeles
del intento anterior. Se registran las firmas de los pases cerrados
y se verifica su orden en los dibujos siguientes sin reconstruir la
colección en cada paso estable.

La sonda ejecutó 1.200 pasos sin ventana. Con ventana usó el adaptador
por software Microsoft Basic Render Driver. Se hicieron dos recorridos
descriptivos independientes a 801 × 451, sin sincronización vertical.

| Escala | Escena | Presentaciones | Dibujos | Creaciones durante el frame | Bytes leídos | Pared p50 / p99, ms |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 100 % | 801 × 451 | 120 | 120 | 0 | 0 | 2,342 / 8,497 |
| 50 % | 401 × 226 | 120 | 240 | 0 | 0 | 5,387 / 14,669 |

El segundo recorrido incluye el pase de ampliación. Las cifras describen
la pared del render, incluidas esperas. Estos recorridos sin emparejar
no permiten estimar el efecto de la escala en una GPU física. En otra
ejecución de cinco pasos se pidió una sola lectura de 1 × 1 y se
obtuvieron cuatro bytes (`04ff6fff`) en total y cero en el paso final.

### N4 · Integración de referencia

La ruta de plataformas llama una vez a `Engine.run`. La prueba observa
1.200 llamadas reales a `step` sin ventana y dos de dos presentadas en
la prueba con ventana. El inspector expone el motor y las mismas
referencias de colisión y dibujo. Se conserva la prueba de identidad
de malla. Se comparó el resultado del servidor con la salida de la
base previa a la fase.

| Indicador | Base y fase 30 |
| --- | ---: |
| Pasos con suelo | 1.180 |
| Pares de pared | 270 |
| Pasos con techo | 194 |
| Contactos resueltos | 1.745 |
| Transporte | 4,946952548 m |
| Cámara acortada | 328 pasos |
| Audio con energía | 1.200 bloques |
| Distancia recorrida | 97,252977865 m |
| Posición final en metros | (22,72379111 · 1,8 · 30) |

Coincidieron 18 de 20 observables. El hilo de audio consumió 587 y
567 bloques respectivamente, con 1 y 4 vaciados. Son muestras de dos
ejecuciones sin sincronizar con el hilo. El panel ya había observado
variación en estos dos contadores en la base. No se deduce una mejora
ni una regresión de latencia de audio.

### N5 · Coste del núcleo

Servidor Windows, Xeon Bronze 3106, 1.696 MHz informados, CPython 3.14.5
con GIL. El servidor ya había ejecutado pruebas. No se dispone de una
lectura térmica ACPI y no se certifica un arranque en frío. La prueba es
pareada y relativa. El límite de 0,01 ms es un disparador de investigación,
no una certificación del presupuesto absoluto de un juego.

`python -m benchmarks.phase30_runtime --headless --perfil` empleó dos
instancias PERF con el GC a cargo del anfitrión. A reproduce el camino
mínimo de `133ec15` para el caso sin ventana, recarga ni recursos,
incluido el registro anterior de 12 campos. Es un control especializado
y más corto que el motor anterior completo. B ejecuta el `Engine.step`
actual con reloj y diagnóstico. Con carga, A ejecuta el trabajo
inmediatamente antes del paso y B dentro de la actualización. Se
comprueba la igualdad de los índices y del acumulador.

Cada variante se calentó 512 veces. Cada ronda contiene 4.096 parejas
en el mismo proceso, alternando AB/BA e invirtiendo el inicio entre
rondas. El suelo fijo se muestreó dos veces cada 128 parejas. En cada
fila se dan p50 y p99 en microsegundos, la mediana de las razones B/A,
la mediana de diferencias B − A en microsegundos y el suelo en ms con
su dispersión p90/p10. Los perfiles se tomaron fuera de las rondas.

| Carga | Ronda | A p50 / p99 | B p50 / p99 | B/A | Δ µs | Suelo / dispersión |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Vacía | 1 | 16,7 / 41,2 | 23,9 / 55,9 | 1,4311 | 7,3 | 2,5078 / 1,041 |
| Vacía | 2 | 16,7 / 47,9 | 23,9 / 56,2 | 1,4337 | 7,3 | 2,5837 / 1,048 |
| Vacía | 3 | 16,8 / 47,2 | 24,0 / 56,5 | 1,4311 | 7,3 | 2,5684 / 1,045 |
| Vacía | 4 | 16,7 / 41,8 | 23,9 / 60,6 | 1,4311 | 7,3 | 2,6109 / 1,080 |
| Vacía | 5 | 16,7 / 51,2 | 23,9 / 58,3 | 1,4311 | 7,3 | 2,6118 / 1,129 |
| 256 operaciones | 1 | 98,9 / 152,8 | 104,5 / 161,9 | 1,0567 | 5,6 | 2,5515 / 1,038 |
| 256 operaciones | 2 | 99,0 / 139,9 | 104,6 / 147,4 | 1,0569 | 5,6 | 2,5631 / 1,043 |
| 256 operaciones | 3 | 98,9 / 141,1 | 104,6 / 148,7 | 1,0586 | 5,8 | 2,5607 / 1,053 |
| 256 operaciones | 4 | 99,0 / 140,8 | 104,6 / 149,1 | 1,0577 | 5,7 | 2,5594 / 1,036 |
| 256 operaciones | 5 | 98,9 / 173,4 | 104,6 / 191,8 | 1,0577 | 5,7 | 2,5934 / 1,077 |

El paso vacío cuesta **7,3 µs más** (1,4311×) frente al control y con
carga cuesta **5,7 µs más** (1,0577×). La dispersión global del suelo
fue 1,078 y 1,052. Ambos incrementos quedan por debajo de 10 µs.
En 4.096 pasos perfilados, `_step` consumió 54 ms de tiempo propio
sin carga, el constructor del registro 15 ms y `step` 14 ms. Con
carga, el trabajo sintético ocupó 342 ms y `_step` 60 ms. La mejora
funcional tiene un coste de CPU medible, en especial en el paso vacío.

## Verificación y límites

- El CI local `.\scripts\check.ps1 -Hardware` finalizó con código 0.
  Ruff, el formato de 379 archivos y el arranque del ECS pasaron.
  **2.724 pruebas superadas en 1.342,18 s**, una omitida y tres
  fallos esperados. La comprobación informativa sin GIL queda
  pendiente porque la ruta de Python 3.14t de `.venv-t` ya no existe.
- La [revisión](fase30-revision.md) detalla las inyecciones de fallo y
  las refutaciones. Los identificadores incorporados están en inglés.
- La ventana interactiva del valle conserva la pausa, la interpolación
  y el bucle de anfitrión externo. Reutiliza la superficie del motor.
  La migración al bucle integrado corresponde a `correr()`.
- Se conserva el HDR a escala completa. La combinación HDR y escala
  reducida se rechaza al construir el motor. No se ha simulado una
  pérdida física de dispositivo ni medido una GPU dedicada. Queda la
  [prueba en PC](fase30-pc.md).
- La entrega se mantiene en el repositorio local, sin publicación.
