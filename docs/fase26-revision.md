# Fase 26 · Revisión adversarial

## Primer incremento · Bloques 96–98

Tres revisores independientes. Se comprobó primero el comportamiento de
`0318146` en el [panel](design/fase26-v1-panel.md). Después del primer cambio
se intentó refutar las afirmaciones de T1–T5. Las pruebas numéricas usan
intervalos sintéticos o fallos introducidos en memoria, sin inferencia sobre
el rendimiento de una GPU. Estado térmico del servidor sin controlar.

## Reproductores y decisiones

| Hipótesis | Reproductor y resultado | Acción |
| --- | --- | --- |
| Reducir la precisión del acumulador | En 1.440 lecturas a 144 Hz, la escala `np.float32(1)` dio 599 pasos frente a 600. Cuatro intervalos de precisión simple dieron 5 frente a 6 | Convertir intervalo, escala y duración del paso a `float` antes de operar. Comprobar ambos casos |
| Pausa y reinicio admitían tiempo inválido | Con un paso previo, NaN movía el contador de pared de 1 a 2 y al reiniciar borraba la partida | Rechazar el intervalo antes de cambiar la sesión. Verificar por separado que la partida y el reloj se conservan |
| Una traza correcta podía terminar demasiado pronto | Una sesión al doble de velocidad sobrevivía las seis comparaciones de trayectoria. A 60 Hz llegaba en 293 dibujos. El control al 90 % llegaba en 650 y el banco lo aceptaba | Comprobar el paso alcanzado tras cada dibujo y el dibujo exacto de llegada. Exigir el fallo del banco con los factores 0,9 y 2 |
| Un cierre incompleto dejaba recursos vivos | Dos revisores reprodujeron de forma independiente que fallar al crear la RHI dejaba abierta la ventana. Un fallo al crear materiales dejaba también la RHI. Fallar al cerrar un móvil impedía los cierres restantes | Registrar cada recurso al adquirirlo. Cubrir fallo en contexto, tabla, construcción de la pieza y cierre de los tres pases. Comprobar también excepciones de entrada |
| Llegar con la ventana oculta podía parecer un éxito de presentación | Con un doble que omite todos los dibujos, la simulación llega a meta igualmente | Publicar ciclos de ventana y dibujos emitidos por separado. La comprobación real de imagen exige una escena no uniforme e idéntica en dos dibujos en pausa |

La primera ejecución de refutación dejó ocho pruebas de regresión en rojo.
En la siguiente, dos pruebas de liberación seguían fallando porque el doble
de superficie simulaba un formato de profundidad. Se usó el formato de
color real `RGBA8_UNORM` para alcanzar las rutas de error correctas. Después
pasaron los cuatro sabotajes de recursos y los dos del banco.

## Controles y límites

- El juez del reloj comparó 42.255 prefijos con aritmética racional en 15
  frecuencias y nueve escalas. Cero diferencias en pasos y contadores para
  los escalares nativos. Las 353 frecuencias de la regresión integrada se
  comprueban con intervalos constantes a escala 1.
- Dos ejecuciones de la secuencia W, salto breve, pausa de 36 s, P y R
  juntos y cierre dieron 11 sondeos, diez intentos de dibujo, cuatro pasos,
  un salto y cero descartes. Escape breve y cierre prioritario dieron cero
  pasos extra. El contador del reloj mantiene los 52 descartes de un parón
  de un segundo incluso si luego se reinicia la partida manual.
- Una pulsación en el primer paso de la partida, antes de adquirir apoyo,
  no hace saltar al personaje. La entrega del flanco en el siguiente paso
  respeta la misma regla de apoyo que el modo directo. No hay salto
  automático almacenado hasta el aterrizaje.
- Al restar marcas absolutas flotantes, un intervalo representado justo
  por debajo del paso puede retrasar un dibujo. Con origen de un millón de
  segundos se observaron 280 prefijos retrasados entre 600 a 60 Hz. La suma
  al cabo de diez segundos sí dio 600. La garantía por prefijo se refiere
  exclusivamente a las cadencias sintéticas con deltas constantes.

## Bloque 99 · Interrupciones

Tres revisores contrastaron T6–T9 con los casos del [panel de
diseño](design/fase26-bloque99-panel.md). En el servidor se usaron
intervalos y eventos inyectados, en su mayoría sin ventana. Estado térmico
sin controlar. Las cifras siguientes son conteos funcionales.

| Prueba de refutación | Qué fallaba en la primera implementación | Corrección comprobada |
| --- | --- | --- |
| Una segunda interrupción coincide con Escape breve o cierre de ventana | Ambas salidas publicaban una vuelta completa e ignoraban la nueva pérdida. Dos repeticiones por salida del revisor y ambas variantes reproducidas en el bucle | Observar el último sondeo sin añadir un paso ni un dibujo. La segunda interrupción deja el resultado incompleto |
| Vuelta completa, R y nueva interrupción antes de avanzar | Una vuelta de dos bastaba para obtener éxito | Contar todas las interrupciones. Sólo se admite la activación inicial sin referencia previa y se exige al menos una vuelta posterior completa |
| Cambiar la orientación de cámara o alterar la vida sólo durante la espera | Se omitían los vectores de orientación. La secuencia 100, 99, 100, 100 de vida escapaba a la comparación en los extremos | Comprobar cada muestra suspendida y la reanudación, con copias de los vectores de cámara |
| Dibujo antiguo, vacío o contador que salta de cero a dos | Cuatro objetos de estadísticas con cero dibujos y cero instancias acreditaban la vuelta | Exigir un incremento unitario para contar un nuevo dibujo y estadísticas positivas. Sin dibujo no se acredita el progreso |
| Cupo lleno, P breve o soltar W y volver a pulsarla | Con 512 eventos previos se perdía P y una dirección podía seguir bloqueada | Reservar ambos flancos de las teclas elegidas por el juego. Cubrir el cupo lleno con y sin prioridad |
| Fallo en el séptimo registro de la ventana | Seis funciones seguían vinculadas a la entrada a medio construir | Los seis registros quedan inertes, sin instalar valores nulos |
| Entregar un intervalo inválido durante la interrupción | Se aceptaba NaN en cuatro estados de suspensión o retorno | Rechazar NaN, infinito y tiempos negativos antes de modificar el estado |
| Alternar cero y dos pasos | Tras el primer paso, 292 muestras de cero y 292 de dos alcanzaban el mismo final con 585 muestras | Exigir un paso por muestra y brazo, fuera del cronómetro. Rechazar también un informe que pierde los 585 dibujos |

La primera ejecución independiente reunió ocho casos en rojo en 4,14 s.
Las dos orientaciones, el reinicio intermedio, las dos formas de salir,
el tiempo inválido, el registro parcial y el banco alterado quedaron
cubiertos. Tras las correcciones pasaron **100 pruebas en 31,33 s** en
`tests/test_bloque99.py`, `tests/test_input.py` y `tests/test_fase26.py`
con `--hardware`, incluidos los controles adicionales de la tabla.

El revisor de entrada exploró 1.364 secuencias de actividad. Antes de la
corrección de prioridades también contrastó 145.187 eventos sin Escape en
420 muestras con `32f7a3d`, sin diferencias en las entradas previas. Otro
revisor ejecutó once secuencias por el bucle con ventana simulada, nueve
completas y dos interrumpidas por un reinicio, todas con cero descartes
y cero dibujos en segundo plano. La prueba con superficie real usó eventos
controlados. El teclado físico y Alt+Tab siguen pendientes en el PC.

## Bloque 100 · Mando

Tres revisores contrastaron la implementación con el [panel
previo](design/fase26-bloque100-panel.md). Se usaron entradas controladas,
sin mando físico ni GPU en los reproductores de revisión. Estado térmico
sin controlar. La ventana con dibujo real se probó en la integración.

| Caso | Resultado antes de corregir | Refutación y decisión |
| --- | --- | --- |
| Sostener el avance durante pausa voluntaria, reinicio o caída | Tras nueve pasos antes y después de la transición, la diferencia con W era 0,310022 m en pausa y 0,2316 m al reiniciar o caer. Al soltar y volver a pulsar, 8/8 casos coincidían | Se reprodujeron las tres diferencias. Mantener las direcciones como en teclado. Exigir el centro tras una suspensión de seguridad |
| Volver con Start, pausar con P antes de avanzar y reanudar con P | Se atribuía a Start una vuelta con dos pasos en 2/2 repeticiones. El control sin paso final sí quedaba incompleto | Una segunda pausa antes de ver progreso anula la vuelta. Cubierto con siete muestras y con control de reanudación directa |
| Forzar la intención de Start sin dispositivo | El informe acreditó una vuelta con cero muestras conectadas | Contrastar conexión, habilitación y pulsación de Start del dispositivo. La inyección falsa da fallo |
| Sustituir A por pulsación y liberación de espacio en el mismo ciclo | Se aceptaban las 588 muestras porque no quedaba ninguna tecla retenida | Verificar también los flancos de teclado en el brazo del mando. El sabotaje se rechaza en el paso 13 |
| Aplicar cero y dos pasos a los tres recorridos a partir del paso 21 | 284 muestras vacías y 284 dobles por brazo dieron una traza común y una meta aparentemente válida | Comprobar índice de paso físico y reloj en cada muestra. La primera irregularidad se rechaza en el paso 21 |
| Mantener una vista permanente de los ejes en `Gamepad` | Fallaron cuatro copias o serializaciones de dos fuentes. Al reemplazar el array, un eje bruto de 0,59 podía leerse como cero | Retirar la vista del objeto público y comprobar la copia independiente. Las vistas reutilizadas del juego sólo existen en su adaptador local |

La refutación independiente produjo seis pruebas fallidas en 4,72 s y
otras dos en 2,15 s antes de corregir. Después pasaron **168 pruebas en
39,09 s**, con `--hardware`, incluidos los ocho casos y las suites de
entrada, jugabilidad, fase 26 y bloque 99.

Los revisores realizaron también los siguientes controles.

- 16.384 combinaciones de WASD, cruceta y palanca sin diferencias superiores
  a 10⁻⁷ con el cálculo independiente del vector. 4.500 muestras del adaptador
  de plataforma con llamadas nativas simuladas (semillas 9, 26 y 100) sin
  divergencias de pulsaciones, ejes o conexión frente a `6d67e7c`.
- 600 secuencias con 120 órdenes de liberación para cada una de cinco
  formas de interrupción. Cero pasos, descartes u órdenes imprevistos.
  Una consulta por ciclo visible y cero en los 360 ciclos ocultos.
- Con el bucle del juego, reloj y ventana simulados, 589 dibujos por
  recorrido para 588 pasos, 46,062 m, 100 de vida y cero diferencias entre
  teclado, palanca y cruceta. Se contaron 0, 589 y 589 consultas al mando.
  La muestra inicial en reposo permite aceptar la primera orden. Mantener
  la palanca inclinada desde la conexión impide que se active hasta soltarla.
  La consola identifica los hitos como sondas de la ruta automática cuando
  se juega a mano, pues se puede llegar al patio sin tocarlas todas.

## Bloque 101 · Controles de tiempo

Tres revisores intentaron refutar T14–T17 tras la implementación inicial.
Las pruebas de revisión emplearon tiempo y eventos sintéticos, sin GPU,
con estado térmico sin controlar. La prueba de integración utiliza además
una superficie real en el servidor. [Decisiones del panel](design/fase26-bloque101-panel.md).

| Caso | Resultado de la refutación | Corrección |
| --- | --- | --- |
| Pausa externa con un salto pendiente | Pausar el reloj directamente antes de X entregaba el salto anterior y daba velocidad vertical de 6,7 m/s. La pausa normal del juego sí lo cancelaba | X consume únicamente la intención de su muestra. Se compara el estado físico completo con dos pasos sin salto |
| Inyectar órdenes filtradas de B o X sin pulsación de mando | En dos repeticiones el monitor aceptó un cambio de velocidad y un paso suelto falsos | Observar los flancos del dispositivo conectado y habilitado, además del teclado |
| Sumar un ciclo de pared o reiniciar tras X | Un informe de siete ciclos podía aceptar ocho en el reloj. También aceptaba que X reiniciara sin ejecutar el paso | Contrastar el ciclo de pared antes y después de cada muestra. Detectar reinicios en lugar de la orden solicitada |
| Imponer un paso en cada ciclo pausado o imponer siempre 4/60 s en modo lento | Dos repeticiones por variante superaban las 588 muestras. El ciclo sin X o con sólo 1/60 s reveló un paso indebido | Añadir al banco ese ciclo sin avance tras activar cada modalidad y comprobar también los contadores de preparación |

La reproducción independiente dejó **siete pruebas fallidas en 4,26 s**.
Seis cubren alteraciones intencionadas del banco o del monitor. La séptima
afecta a quien detiene directamente el reloj de la sesión. Después de
resolver los siete casos, la primera ejecución conjunta dejó 209 de 210
en verde. Se esperaba una velocidad vertical exactamente nula y la
resolución de contacto dejó 5,64 × 10⁻³² m/s. La comparación con el estado
completo del control sin salto pasó sin tolerancias. La siguiente ejecución
con `--hardware` aprobó **210 pruebas en 58,00 s**.

### Controles independientes

- En 3.900 ciclos mixtos de las semillas 1, 101 y 2026 no hubo diferencias
  con un reloj entero en unidades de 1/64 de paso y la física directa.
  Se contrastaron 879, 855 y 1.056 pasos respectivamente. Otros 649.520
  prefijos con cadencias de 8 a 360 Hz y escalas 1, ¼, ¼ y ¼ coincidieron
  con la cuenta entera.
- En 1.200 secuencias de interrupción a escala ¼ se ensayaron 120 órdenes
  de liberación de cinco botones ante cinco tipos de interrupción, con
  juego activo o en pausa. Cero avances, descartes, cambios de velocidad
  o saltos pendientes durante la suspensión. Se observaron 10.080 lecturas
  en los 10.080 ciclos visibles y ninguna en los 720 ocultos.
- Antes de añadir al banco su segunda muestra de preparación, un recorrido
  por el bucle de juego con pintor simulado dio 589 dibujos idénticos de
  personaje, cámara y balsa en las tres modalidades. El monitor contó los
  588 pasos lentos o sueltos de cada ruta sin acreditar por ello un cambio
  de ventana. En otros cuatro recorridos de 16 ciclos, mezclando teclado
  y mando sintéticos, registró 15 dibujos, 17 pasos, cuatro lentos, uno
  suelto, dos cambios de velocidad y cero descartes por recorrido.

## Bloque 102 · Marca de práctica

Tras el [panel](design/fase26-bloque102-panel.md) y la implementación,
los tres revisores contrastaron la física, las órdenes y la verificación.
En el servidor se usaron intervalos y dispositivos simulados, con temperatura
sin controlar. El ensayo de imagen abrió una ventana real. Las primeras
**31 pruebas pasaron en 34,26 s**. Los casos siguientes requieren introducir
un defecto intencionado. No se observaron divergencias jugando sin alterar
la simulación.

| Prueba adversarial | Qué dejaba pasar la primera versión | Corrección |
| --- | --- | --- |
| Activar la vuelta del mando sin pulsar RB tras marcar en el paso 0 | El informe confundió dos de dos vueltas no solicitadas con reinicios | Predecir el reinicio por caída o por R o Y a partir del estado anterior y los flancos del dispositivo |
| Desplazar el contador y el reloj juntos en −2 o +9 | El total podía restar trabajo o aceptar más de ocho pasos en un ciclo | Rechazar el incremento fuera de los límites del reloj antes de sumarlo |
| Activar la reserva directamente o dañar metros, apoyo o foco al capturar | El informe podía conservar una marca alterada, incluso sin usar Z | Contrastar la reserva con la partida y la referencia previa. Exigir estados mutables independientes |
| Perder apoyo o amortiguación en el último retorno de la serie de C | Con una sola muestra, la última recuperación quedaba sin un paso posterior | Comprobar la continuación tras el último Z. Incluir el foco en precisión de simulación y el soporte del mundo en la foto |
| Duplicar las consultas o borrar contactos, contadores de cámara o estadísticas | Tanto C como Z pasaban, incluso cuando 1 contacto, 481 actualizaciones y 3 estadísticas quedaban en cero | Exigir identidad de los índices y cotejar los datos antes del paso que podría reconstruirlos |

La refutación independiente ejecutó 23 casos seleccionados. Antes de
corregirlos hubo **17 fallos y 6 aciertos en 14,41 s**. Siete fallos
correspondían al informe y diez al banco. Tras la corrección, los 23
pasaron dentro de las **260 pruebas en 90,43 s** del conjunto de entrada,
jugabilidad y fase 26 con `--hardware`.

### Controles independientes

- Dos recorridos con y sin salto en el paso 13, semillas 103 y 104.
  Se contrastaron 134 marcas, 402 vueltas y 1.072 pasos de control.
  Alterar deliberadamente 2.412 matrices de cámara en las ramas
  descartadas, además de balsa, vida, apoyos y estadísticas, no cambió
  la reserva. En dos repeticiones con dos fuentes móviles y movimiento
  pendiente, original y copia transportaron 0,7 y 0,9 m. En el paso
  siguiente ambos dieron 0 m. Una tercera fuente sólo existió en la copia.
- A escala ¼ se probaron 120 órdenes de liberación de LB, RB, Start, A y X
  ante cinco tipos de interrupción. En las 600 secuencias se conservaron la
  marca y el retorno exacto, con cero órdenes involuntarias y cero descartes.
  Hubo 6.243 consultas en 6.243 ciclos visibles y ninguna en los 360 ocultos.
- Otras tres series de órdenes mixtas con semillas 101, 102 y 103 sumaron
  2.100 ciclos. Se contaron 57, 25 y 47 capturas, 76, 54 y 90 vueltas y
  71, 58 y 57 pasos. Cero incoherencias espontáneas del monitor.
  Dos recorridos con pintor simulado hasta la balsa registraron 72 ciclos,
  71 dibujos, una marca, dos vueltas, 498 pasos históricos y 496 finales.
  Reiniciar el foco o suprimir el transporte podía cambiar el siguiente
  dibujo sin alterar la imagen recién recuperada. De ahí las comparaciones
  de estado además de las imágenes.

### Integración y separación entre juego y motor

La primera ejecución de `check.ps1 -Hardware` dejó 2.349 aciertos, una
omisión, cuatro fallos esperados y un fallo en 1.273,61 s. El auditor de
la frontera de API señaló los tres accesos a `self._partida` en la marca.
El campo pertenece al propio juego. La declaración automática de campos
mediante `dataclass(slots=True)` era invisible para el análisis estático.
Se declaró `__slots__` en la propia clase, conservando el campo privado y
la clase congelada. El auditor se mantuvo intacto. Los 10 casos de
`TestSeparacionMotorJuego` y los 50 de la marca pasaron en 42,94 s.

## Bloque 103 · Cadencia de dibujo

Tres revisores ensayaron T22–T25 con relojes, eventos y superficies
sintéticas. CPython 3.14.5, temperatura sin controlar y sin GPU salvo la
prueba de integración en ventana. [Panel previo](design/fase26-bloque103-panel.md).

### Fallos y refutación independiente

La primera ejecución de las 38 pruebas dejó 34 aciertos y cuatro fallos
en 19,63 s. Dos pruebas detectaron la misma confusión al volver a una
marca. En las otras dos se agotó el reloj simulado al esperar por una
superficie indisponible. Se corrigió la simulación de tiempo para avanzar
por sondeo y admitir varias consultas de tiempo en el mismo ciclo.
La segunda ejecución aprobó las 38 pruebas en 17,87 s.

| Caso | Resultado previo | Corrección y control |
| --- | --- | --- |
| Volver a un paso distinto de cero | En ocho ejecuciones con marca en el paso 1 o 10, Z provocó `fallo` por exigir el paso 0 a toda sustitución. Cuatro controles con marca inicial pasaron | Verificar el paso de la reserva al recuperarla y cero en el reinicio. Ambos consumen un ciclo sin pasos. Probar también la transición sin superficie |
| Omitir un dibujo visible o el último ciclo | El monitor aceptó un dibujo válido sin incremento y una ejecución de cuatro muestras para cinco ciclos | Cotejar datos y contador del pintor, con excepción de la imagen antigua durante la suspensión. Al cerrar, cotejar ciclos y paso del reloj con la sesión |
| Inventar 1 ms o multiplicar los tiempos por 1.000 | Dos repeticiones de cada variante pasaban el banco de 1.170 ciclos | Guardar los instantes reales en el banco y recalcular las diferencias, la tasa y los dos percentiles fuera de la región medida |
| Reloj regresivo al pausar o escala 0,5 | Dos reproducciones por variante aceptadas. El monitor contó la escala 0,5 como lenta | Comprobar la monotonía incluso en dibujos pausados y las dos escalas admitidas |
| Entregar la escala posterior al pulsar B | En dos repeticiones con ocho ciclos, los seis pasos normales y dos lentos quedaron repartidos en tres y cinco | Verificar la continuidad de escala desde el ciclo previo. El intervalo de B conserva la velocidad que tenía al empezar |

Los cuatro casos seleccionados de omisión y tiempos manipulados fallaron
antes de los cambios en 3,80 s. Las tres variantes de reloj y escala se
reprodujeron por separado. Los siete controles quedan como pruebas
permanentes junto a las 38 iniciales.

### Controles sanos

- Dos recorridos sintéticos de 84.000 ciclos, semillas 103 y 104, con
  cantidades enteras de 1/256 de paso, huecos, escalas y sobrecarga.
  Hubo 50.275 y 50.283 dibujos. De ellos se obtuvieron 25.034 y 24.269
  intervalos normales y 23.618 y 24.390 lentos. Los máximos fueron 75 y
  85 pasos en normal y 31 y 38 en lenta. Cero discrepancias en las cuentas
  y tasas. Diferencias de percentiles inferiores a 10⁻¹⁰ ms.
- Tres pares de 404 ciclos, semillas 103–105, con y sin observación.
  Coincidieron las 1.212 posturas físicas, 1.173 llamadas al pintor y
  otras tantas al mando, 1.800 lecturas del reloj de juego, títulos,
  esperas e informes de foco. Se produjeron 309, 310 y 304 dibujos, con
  558, 514 y 543 pasos históricos. Hubo 12 capturas y 12 retornos por
  recorrido. El contraste independiente de pares de dibujos dio 129,
  124 y 129 intervalos normales y 38, 44 y 39 lentos.
- En otros tres pares de 600 ciclos a 60, 144 y 240 Hz, semillas 1–3,
  se registraron 473, 469 y 478 dibujos con 300, 105 y 90 pasos totales.
  Las dos variantes conservaron los códigos de salida y los resultados
  de foco. La cadencia se midió en las tres. Los huecos y eventos de
  esas series son deliberados y se mantuvieron fuera del banco de coste.

### Variabilidad en la comprobación de terreno

La primera ejecución completa del bloque terminó con 2.394 pruebas
aprobadas, una omitida, cuatro fallos esperados y un fallo inesperado en
1.199,69 s. Falló `TestC14.test_el_sabotaje_es_muestrear_a_todos`.
La prueba mide si remuestrear 32.000 agentes en cada ciclo es más del
doble de costoso que actualizar la caché por turnos. Es una prueba
distinta del fallo esperado de presupuesto de C14. No se modificaron el
terreno, la prueba ni el umbral. Se repitió en tres procesos separados
en serie, con el mismo entorno y sin control térmico.

| Ejecución | p50 todos (ms) | p50 caché (ms) | Mediana de cocientes | Rango de 20 rondas |
| --- | ---: | ---: | ---: | ---: |
| Primera suite | 2,7176 | 1,2997 | 1,94 | 0,66–4,17 |
| Aislada 1 | 4,3949 | 1,2837 | 3,53 | 2,84–5,28 |
| Aislada 2 | 4,2724 | 1,2868 | 3,35 | 2,91–4,10 |
| Aislada 3 | 4,4776 | 1,2944 | 3,53 | 2,88–4,24 |
| Segunda suite | 2,7939 | 1,2878 | 2,20 | 0,86–5,03 |
| Tercera suite | 2,9059 | 1,3146 | 2,12 | 0,75–5,51 |

La caché varió entre 1,2837 y 1,3146 ms. El mayor cambio se produjo
en el muestreo completo. Las tres repeticiones aisladas superaron el
umbral. La dispersión de la primera ejecución queda registrada y la
causa de esa variación sigue sin aislar.

### Carga simultánea de un GLB sano y otro dañado

En la segunda ejecución completa, la comparación de C14 superó el umbral.
Se aprobaron 2.394 pruebas, con una omisión, cuatro fallos esperados y
un fallo inesperado en 1.202,68 s. En `TestAssetServer`, el archivo sano
`bueno.glb` seguía en `LOADING` después de 200 sondeos separados por
esperas de 5 ms. El error de cabecera del segundo archivo es deliberado
en esta prueba. La repetición aislada con pytest pasó en 0,52 s. El bloque
no ha cambiado el servidor de recursos ni los plazos de la prueba.

La tercera suite pasó íntegra sin cambiar el código. Tras ella se invocó
directamente el mismo caso 20 veces en serie, cada vez con una carpeta
temporal limpia. Las 20 ejecuciones pasaron en un rango de 33,91 a
64,61 ms por caso, con una mediana de 41,95 ms. El incidente no se
reprodujo y su causa queda abierta.

## Bloque 104 · Estabilidad y rendimiento

Se usaron los casos del [panel](design/fase26-bloque104-panel.md) y
reproductores independientes, sin ventana en el servidor, con CPython
3.14.5 y sin control térmico. Las pausas provocadas con señales sirven
para establecer un orden entre los eventos. Las duraciones de esas
pruebas dependen también del planificador.

### T26 · Celdas, fracciones y controles de exactitud

- El redondeo prematuro de coordenadas cambió 31.830 y 31.829 alturas
  en las dos primeras posturas de C14. En una pendiente de 500 m en la
  última celda, origen (17, −20) y posición local 1.023,99997, el error
  fue de −15,533 mm con téxel de 0,1 y +14,984 mm con 1 y 0,7. Tras la
  corrección fue cero. La operación de división conserva las mismas
  fronteras que el muestreo directo, incluso cuando el inverso redondea.
  Seis agentes fijos en los bordes de una rejilla de 4 × 4 produjeron
  6, 0 y 0 recargas frente a 6, 3 y 3 antes del cambio.
- Dos series independientes con semillas 104 y 105 verificaron 97.536
  alturas por serie en 96 combinaciones. Se contrastaron con el muestreo
  directo y un cálculo escalar de celdas con `math.floor` e interpolación
  en precisión simple. Rejillas de 2 × 2 a 91 × 113, téxeles de 1, 0,1,
  0,7 y 2,75, orígenes hasta (200.000, −1.000.000), dos precisiones de
  entrada y ocho posturas con reposo, reordenamiento e invalidación.
  Cero diferencias de altura o recargas en las dos series, con 40.909 y
  41.009 recargas. Se conservaron las entradas y los 15 búferes.
- En dos repeticiones el control antiguo aceptó poner a cero las 32.000
  alturas del paso 45, con error máximo de 29,482 m. También aceptó
  declarar 32.000 recargas donde hubo 978. La prueba modificada rechazó
  ambos defectos en las dos repeticiones. Ahora comprueba la primera
  postura, las 90 sucesivas y la invalidación, fuera del cronómetro.
- La primera optimización dio 0,4655, 0,4617 y **0,5172** suelos. El
  tercer valor excedió el límite de 0,506. Compartir el espacio de
  cálculo entre ejes y recortar sólo cuando el rango sale de la rejilla
  permitió superar ocho veces el criterio original. El [informe](fase26-informe.md)
  conserva los resultados de cada proceso y el coste en memoria.

### T27 · Carga, registro de errores y cierre

- Al retener la escritura del error en un manejador de registro, la
  lectura del GLB sano terminó pero su estado siguió en `LOADING`.
  Ocurrió en cuatro de cuatro casos del panel y dos de dos del contraste
  independiente, con 200 sondeos y esperas de 5 ms. El contraste tardó
  1.127,889–1.147,246 ms, frente a dos sondeos y 5,434–5,685 ms con el
  manejador libre. Los dos órdenes de envío quedaron cubiertos.
- Con el [escritor separado](adr/ADR-0010-diagnosticos-recursos.md), el
  sano alcanzó `READY` y el dañado `FAILED` en dos sondeos en ocho de
  ocho casos con el manejador retenido, 5,325–5,651 ms. Los controles
  libres tardaron 5,497–6,080 ms. Dos repeticiones adicionales con
  retención tardaron 5,672 y 5,583 ms. Al sustituir el GLB dañado por uno
  correcto durante la retención, se recuperó el mismo identificador en
  dos de dos casos, versión 1, seis triángulos y error vacío.
- Con la escritura retenida 250 ms y plazo de cierre de 25 ms, el cierre
  pasó de 251,20–263,48 a 25,586–31,665 ms en las cuatro repeticiones
  corregidas. El plazo limita la espera solicitada y admite demoras de
  planificación. El escritor salió tras liberar el manejador. En otra
  prueba, con capacidad de dos, seis errores y una carga sana, se
  recuperaron los siete resultados. Hubo un diagnóstico en escritura,
  dos pendientes y tres descartes contabilizados.
- Un manejador que lanzaba al recibir el aviso de arranque dejó vivo
  el hilo de E/S. La ejecución informó de 145 aprobadas y un fallo en
  73,52 s. Se tuvo que terminar ese proceso de pytest después del
  resumen. Se retiraron los avisos síncronos de arranque y parada y se
  comprobó la salida del hilo. Por separado, una excepción cuyo
  `__str__` lanzaba dejó una carga sin resultado pese a contar un fallo
  en dos de dos intentos. Al convertir el mensaje en el trabajador y
  conservar el tipo si falla la conversión, llegaron los dos resultados
  en ambas repeticiones. Pasaron 64 pruebas específicas en 4,03 s.

El bloqueo inducido basta para reproducir el síntoma del bloque 103.
Faltan trazas de aquella ejecución para atribuírselo. El mecanismo tampoco
explica por sí solo la variación del coste del terreno.

### T28 · Intentos de falsear el banco

Con 128 agentes y 60 pasos, la primera versión aceptó dos veces cada
alteración ensayada. Se anularon las alturas de la primera postura,
se sobrescribió la coordenada X con 800, se detuvo el movimiento o se
fijó el reloj. Hubo 237 cruces en el control, 261 al alterar X y cero
sin movimiento. Las cuatro alteraciones se rechazaron dos veces al
verificar la primera postura, pasar vistas de sólo lectura, exigir
direcciones unitarias y comprobar que los intervalos son positivos y
finitos. El banco compara todas las alturas y calcula los cruces a partir
de las posiciones, sin consultar las celdas guardadas en la caché.

## Bloque 105 · Auditoría de cierre local

Tres revisores sometieron el [diseño](design/fase26-bloque105-v1.md) al
[panel](design/fase26-bloque105-panel.md) antes de implementar. Después
se repitieron los casos y se intentó invalidar los arreglos de forma
independiente. CPython 3.14.5 en el servidor, sin ventana y sin control
térmico. Los tiempos que incluyen una retención intencionada comprueban
el orden de operaciones. No miden la latencia habitual de un disco.

### T30 · El estado final ocultaba fallos transitorios

El guion combina dos cadencias, movimiento con teclado y cruceta,
pérdida de foco, reanudación con Start, cámara lenta, marca en la balsa,
un paso suelto, vuelta y llegada. Los 585 pasos de la referencia se
ejecutan directamente sobre la misma geometría. Se espera el historial
1–481 seguido de 481–585. La comparación incluye cuerpo, contacto, vida,
distancia, transporte, balsa, estadísticas y cámara.

- Dos controles sanos independientes coincidieron en 586 posturas,
  357 ciclos y 356 dibujos. Los dos llegaron al paso 585.
- Desviar el primer paso 481 cambió X de 0,259483 a 0,267261 m. La
  vuelta a la marca eliminó la discrepancia del estado final en ambos
  intentos. La comparación por paso la detecta incluso con victoria.
- Otra revisión alteró la vida sólo en el paso 39, cambió un contador
  de cámara sólo en el primer paso 481 o suprimió esa postura. Rechazó
  las seis alteraciones en dos repeticiones por caso, respectivamente
  en los índices históricos 39, 481 y 482. El estado final coincidía.

### T31 · Pruebas de los dos informes

- La ventana a ¼ de velocidad dibujó una postura un ciclo después de
  simularla. Antes se obtuvieron seis falsos incompletos de seis al
  provocar un hueco antes de cambiar de ventana, después de volver o
  en ambos momentos. Después se acreditaron los ocho recorridos con y
  sin huecos. El contraste independiente a velocidad normal y lenta
  también recuperó los seis casos con huecos. Si intervienen una pausa,
  una marca, un reinicio o una nueva suspensión, ese avance deja de
  servir como evidencia de la vuelta.
- En nueve ciclos, cuatro controles con P o Start dieron tres pasos y
  resultado comprobado. Ignorar deliberadamente el botón produjo 13
  pasos y el mismo resultado en las cuatro ejecuciones previas. Tras el
  arreglo se detectaron los cuatro errores. Para validar Start se toma
  el flanco del dispositivo una vez habilitado.
- En dos ejecuciones de la CLI se observaron ocho ciclos, siete dibujos,
  cinco pasos, cuatro intervalos y código 0. Omitir el último control
  manual o el de un ciclo oculto, duplicar pasos entre dibujos, devolver
  un instante nulo o un valor no finito dio código 1 con JSON legible en
  las diez pruebas posteriores.
- Se intentó cambiar la categoría de un paso sin alterar el número de
  intervalos, anular el máximo, borrar la duración o introducir un NaN
  en el anillo. En dos repeticiones, los dos primeros cambios daban un
  falso resultado medido y los otros dos provocaban errores al resumir
  o guardar. Se reprodujeron antes de corregir y se rechazaron ocho de
  ocho después. Los percentiles inválidos se dejan sin valor.
- Con las semillas 105 y 106 se ejecutaron 1.000 ciclos válidos por
  serie. Hubo 669 y 665 dibujos, 229 y 231 cambios de pausa, 24 y 15
  pulsaciones simultáneas de P y Start, 101 y 95 marcas, 105 y 114
  vueltas y 51 y 49 pasos sueltos. Diez desconexiones y diez recuperaciones
  de foco por serie. Cero falsos fallos. Si no se veía una vuelta completa,
  el resultado de foco seguía siendo incompleto.

### T32 · Cierre de recursos bajo presión

| Caso | Antes | Refutación tras el cambio |
| --- | --- | --- |
| Cierre inmediato tras avisar al bucle | 27, 27 y 26 respuestas perdidas en tres series de 30 | 0 pérdidas de 90 |
| Trabajos todavía en cola o cancelados antes de entrar en la corrutina | En cada variante, cuatro sin resultado en las tres repeticiones | 24 cancelaciones, cero trabajos pendientes |
| Cuatro cargas iniciadas y cuatro en cola con idéntica clave | Riesgo de confundir peticiones por clave | Ocho cancelaciones en cada una de tres series. Sólo se publicó la novena carga al reiniciar |
| Denegar el arranque del escritor de errores | Excepción al esperar un hilo sin iniciar, sin contabilizar la pérdida | Dos resultados, un descarte de diagnóstico y cierre limpio en las tres repeticiones del revisor y las dos de contraste |
| Registro retenido 200 ms, plazo de cierre de 10 ms | 212,476–219,252 ms | 22,796–25,199 ms. En dos contrastes con 150 ms y plazo de 15 ms pasó de 172,363–177,667 a 20,030–21,733 ms |
| Sondeo de recarga con registro compartido retenido 220 ms | 220,716–234,053 ms | 0,087–0,137 ms, frente a 0,069–0,124 ms con manejador libre. En dos contrastes de 160 ms pasó de 165,584–165,975 a 0,092–0,133 ms |

Al cancelar una recarga vigilada, el hash aceptado antes del cierre
impedía reconocer el mismo contenido al reiniciar. El revisor lo reprodujo
tres veces. Con un GLB real modificado de dos a cuatro triángulos, los
dos contrastes conservaron la versión 1 cancelada antes del arreglo.
Después los dos llegaron a la versión 2 sin otra escritura del fichero.
La regresión permanente comprueba el barrido real con `poll`.

Los controles de terreno del panel compararon 62.208 alturas en cada
semilla 211–213. Se probaron rejillas de 2 × 2 a 67 × 81, cuatro escalas,
orígenes desplazados hasta 10⁹, vistas invertidas, fronteras, valores
hasta ±10²⁵ e invalidación. Hubo 22.961, 22.665 y 22.908 recargas, sin
discrepancias ni cambios en las entradas. Se conservó el código de terreno.

### T33 · Verificador del PC

Dos pasadas con informes sintéticos confirmaron la clasificación del
[verificador](../scripts/verificar_fase26.py). Aceptó en las dos la GPU
integrada y la dedicada declaradas. Identificó en ambas el adaptador
básico, la CPU y dos formas de falta de intervalos como evidencia
insuficiente. Rechazó una salida anticipada, un recuento de 584 pasos
y un informe marcado como fallo. Estas pruebas sólo verifican el
tratamiento de los informes. Falta la medición del dispositivo físico.
