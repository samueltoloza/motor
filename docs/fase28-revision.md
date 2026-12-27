# Fase 28 · Revisión adversarial y refutación

Se revisó el código después del [panel previo](design/fase28-panel.md)
y de la implementación. Tres revisores ejecutaron casos independientes
en CPU. Después se repitieron los fallos en la rama de trabajo. Las
medidas de coste se hicieron por separado en el [informe](fase28-informe.md).

## Lectura y tamaño de superficie

El revisor hizo pasar 5.500 regiones aleatorias por la cola de wgpu con
codificador simulado. En siete formatos de textura y cuatro de superficie
obtuvo cero diferencias y 280.628.772 bytes compactos contabilizados.

- **Cero ambiguo.** La captura comprobaba la igualdad con cero antes de
  validar enteros. Se reprodujo la aceptación de `0.0` y `False` como
  peticiones de todo el ancho. Un vector de dos ceros provocaba una
  excepción de comparación. Ahora se validan las cuatro entradas antes de
  aplicar el valor por omisión. Los tres casos lanzan `RhiValidationError`
  sin adquirir una imagen.
- **Tamaño publicado distinto del efectivo.** El revisor reprodujo
  65,5 columnas publicadas para 65 físicas y un tamaño con NaN. Con un
  contexto de prueba también se aceptaron 10,2, un booleano y 4.294.967.306
  columnas. Se exigen píxeles enteros dentro del rango de la interfaz
  nativa. Al repetir, el tamaño original de 321 × 5 quedó intacto.
- **Cambio con una imagen en uso.** Al pedir 128 columnas con una
  textura ya adquirida de 65, el revisor observó una solicitud de 128
  sobre la misma textura. También se logró pasar de 321 × 5 a 1 × 2
  en un frame abierto. La RHI rechaza ahora la operación. La prueba
  sobre D3D12 intenta cambiar el tamaño tras adquirir la imagen, verifica
  el rechazo y completa la lectura en los tres anchos originales.

Las regresiones están en [lectura](../tests/test_phase28_readback.py)
y [ventana](../tests/test_phase28.py).

## Ventana, recursos y cadencia

El segundo revisor hizo pasar 240 ciclos por una sesión con foco,
pausas y tamaños nulos. Se registraron 120 dibujos, 79 cambios,
160 pasos y 99 intervalos, sin descartes. Se crearon y destruyeron
100 texturas de profundidad. En otros cinco ensayos provocó fallos al
crear, sustituir o liberar recursos. Hubo un cierre de ventana y uno
de dispositivo por ensayo, y siete liberaciones para siete texturas.

**Desbordamiento al llamar a GLFW.** Con la firma nativa sustituida por
una función de registro, el revisor recibió −2.147.483.648 en vez de
2.147.483.648, cero en vez de 2³² y 801 en vez de 2³² + 801.
La repetición mediante un entero C confirmó que 2³² + 80 llegaba
como 80 y un booleano como uno. Se protege la creación y el ajuste
de la ventana antes de cruzar a GLFW. La prueba de regresión comprueba
seis entradas rechazadas sin llamar a la función nativa y un intento
sobre una ventana cerrada. La opción de consola ya limitaba la entrada
a 8192 y ahora admite también ceros a la izquierda.

Se verificó el cierre mientras la partida automática todavía está en
el paso cero. La prueba inicial esperaba éxito y se corrigió para
distinguir ese recorrido incompleto de una salida voluntaria en modo
manual. Las dos rutas automáticas completas alcanzaron la meta.

## Encuadre y fiabilidad del banco

En el salto junto a la pared, el tercer revisor probó 8.192 tamaños
e intercaló 1.170 suspensiones, con semilla 281. No encontró
recortes, cambios de partida ni diferencias entre cámaras. El error
máximo de escala por píxel fue 6,92 × 10⁻⁸.

**Dos fallos del auditor.** En 10.800 posturas de dos giros desde el
paso 444 se repitieron las siguientes alteraciones en memoria.

| Alteración | Antes | Tras corregir |
| --- | --- | --- |
| NaN en una componente del jugador solo en vertical | Cero recortes y error 0 | Matriz no finita |
| Componente 14 de la balsa a −1000 en todos los tamaños | Cero recortes y error 5,36 × 10⁻⁷ | Proyección alterada en 1280 × 720 |

El [banco](../benchmarks/phase28_viewport.py) comprueba ahora que
las matrices sean finitas y genera la referencia por la llamada
original de 16∶9, independiente del cálculo de ángulo adaptable.
Se añadió también un control que fuerza 60° verticales en todos
los formatos. Los ensayos detectan las tres mutaciones. El dibujo
del juego se contrasta aparte con la ventana real y las capturas
antes y después de restaurar el tamaño.

## Resultado

Pasaron 84 pruebas de ventana, lectura, RHI y cadencia tras las
correcciones. El servidor utiliza un adaptador D3D12 por CPU. Las
pruebas con dobles simulan el área cero y los errores de asignación.
La [guía de PC](fase28-pc.md) cubre el cambio de foco, la minimización,
el mando y la valoración visual en un equipo con GPU.
