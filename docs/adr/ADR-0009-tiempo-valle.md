# ADR-0009 · Tiempo de simulación y entrada del Valle del Arco

**Decisión local de la fase 26.** Aplicable a la partida en ventana de
`games.plataformas.jugar_valle`. [Diseño y criterios](../design/fase26-v2.md).

## Contexto

La física del valle y el movimiento de la balsa ya se calculaban a 60 pasos
por segundo de juego. Faltaba decidir cuántos pasos cabían entre dos dibujos.
En cuatro segundos a 30 dibujos por segundo la versión anterior recorría
9,399 m. A 60 recorría 19,399 m. Además, la entrada se consolidaba antes de
procesar los eventos de la ventana y el primer dibujo dependía del primer paso.

## Decisión

El reloj de `engine.core` recibe el intervalo real entre lecturas de un reloj
monótono. La física sólo recibe pasos fijos. El pintor mantiene el sondeo por
defecto para los demás consumidores. En el valle es el bucle de la partida
quien bombea los eventos una sola vez antes de consolidar la entrada.

Una sesión mantiene el reloj y una intención de salto. Si faltan pasos, el
salto se conserva hasta el primero disponible. La dirección usa el estado
actual de las teclas en toda la tanda. Una caída manual o un reinicio
reconstruye la partida y descarta la intención. La pausa mantiene los
dibujos y cambia el título de la ventana. Al salir de la pausa se descartan
el tiempo de transición y la fracción acumulada. Escape y el cierre de la
ventana tienen prioridad sobre las acciones de juego.

La condición de salida se evalúa después de cada paso. En una última tanda
parcial el contador de simulación vuelve al último paso ejecutado. Una carga
o una pausa nunca se contabilizan como demora por exceso del límite. El
contador de descartes por sobrecarga se mantiene durante la sesión, incluidos
los reinicios.

## Enmienda del bloque 99 · Cambios de ventana

El cierre de ventana y Escape conservan prioridad. En una partida manual,
perder el foco o minimizar suspende la simulación antes de procesar un
reinicio o una caída. La entrada publica los dos estados iniciales y
conserva el aviso de interrupción hasta la lectura siguiente, incluso si
se recupera el foco durante el mismo sondeo. El valle reserva los flancos
de Escape, P y las direcciones ante saturación. Los demás usuarios de
`Input` conservan el cupo normal si no piden teclas prioritarias.

Mientras la ventana esté inactiva se siguen leyendo eventos cada 50 ms,
sin dibujar. Cuando vuelve a estar activa y restaurada se dibuja en
pausa. La transición descarta el salto pendiente y las órdenes de ese
sondeo. Sólo una pulsación posterior de P levanta la suspensión. No se
ejecuta física hasta el intervalo siguiente. Las direcciones retenidas al
reanudar se ignoran hasta que se suelten. El personaje mantiene su inercia.
R sigue disponible durante la pausa voluntaria y vuelve a estarlo al salir
de la suspensión. El recorrido automático puede ejecutarse sin foco.

## Enmienda del bloque 100 · Mando opcional

Se añade `--mando` al modo manual. La plataforma conserva la lectura en
el puesto 0 de GLFW y el tratamiento radial de la palanca. El juego
sondea una vez por ciclo visible, después de atender la salida. Omitir
la opción conserva el coste de entrada de teclado sin consultas al mando.

El teclado, la cruceta y la palanca tienen prioridad en ese orden, cada
uno como vector completo. Dos direcciones opuestas en la misma fuente se
anulan. Se conserva la intensidad analógica por debajo de la magnitud
unidad. La física sigue normalizando las diagonales. Se combinan las
pulsaciones de cada acción una vez por ciclo. Reconstruirlas sólo desde
el estado final de `ActionMap` perdería los toques breves de teclado.

Una desconexión observada tiene la misma prioridad que perder el foco
y detiene el juego aunque se pida reiniciar a la vez. Basta una pulsación
nueva de P para seguir sin mando. Start también permite reanudar después de
recuperar la ventana o reconectar. El mando sólo se habilita tras observar
palanca centrada, cruceta y botones de juego sueltos. Una muestra no finita
de la palanca izquierda vuelve a exigir reposo. La dirección retenida al
salir de una suspensión de seguridad se ignora hasta soltarla. Durante
una pausa voluntaria o un reinicio las direcciones se mantienen en ambas
fuentes.

El informe de foco distingue desconexiones de cambios de ventana. Si se
solicita mando, exige al menos una vuelta reanudada con Start sin P, con
progreso visible antes de otra pausa. El sondeo puede perder tanto un
toque breve como una desconexión y reconexión entre dos muestras. Es el
mismo límite de C18. El primer puesto de joystick requiere un dispositivo
con mapeo estándar. El [ensayo en PC](../fase26-bloque100-pc.md) permite
comprobar el controlador físico.

## Enmienda del bloque 101 · Controles de tiempo

En modo manual B alterna entre velocidades 1 y ¼ en el teclado y el mando.
El intervalo que termina con la pulsación se liquida a la velocidad previa.
El siguiente usa la nueva. Se conserva la fracción acumulada de un paso
y el salto pendiente. La escala sobre el tiempo de pared permite usar
la misma integración de física, cámara y balsa a 60 pasos por segundo de
juego. Al reiniciar se vuelve a velocidad normal.

Durante la pausa voluntaria X solicita un solo paso fijo, con la dirección
y el salto de esa muestra. `GameClock.step_once()` exige pausa y consume
un ciclo de pared. Conserva pausa y escala. La operación no acumula
el tiempo de espera ni recupera pasos pendientes. Reanudar el reloj
temporalmente y darle un intervalo fijo fallaría a escala ¼. El reloj
seguiría necesitando otros tres intervalos para completar el paso.

Las transiciones de seguridad conservan prioridad sobre los controles de
tiempo. X permanece bloqueada hasta que el jugador reanude y vuelva a
pausar voluntariamente. Una orden de pausa o reinicio en la misma muestra
tiene prioridad sobre B y X. B se ignora en pausa y X durante el juego
activo. La meta mantiene su salida habitual. Una caída al inspeccionar
deja la postura visible hasta reiniciar o continuar. Al continuar se
aplica el reinicio por caída en el siguiente ciclo activo.

En el informe de cambio de ventana, un paso suelto no acredita progreso
activo. Se cuenta por separado de los pasos lentos. El título anuncia
X únicamente cuando está disponible. Estos cambios no afectan al
recorrido automático.

## Enmienda del bloque 102 · Marca de práctica

La sesión manual conserva una marca en memoria. C o LB la crea o sustituye.
Z o RB vuelve a una copia nueva. Ambas operaciones dejan la simulación en
pausa, consumen un ciclo de pared sin pasos y cancelan cualquier salto
pendiente. Al reanudar se descarta la fracción de tiempo acumulada. Volver
recupera el número de paso y la escala de la marca. El reloj conserva
los ciclos de pared y descartes y el informe conserva los pasos ejecutados.

La suspensión de seguridad bloquea las dos órdenes. R o Y reinicia y
borra la marca. La pausa solicitada por el jugador prevalece sobre las
acciones de práctica. Si se pulsan juntas, volver tiene prioridad cuando
ya hay marca. Sin marca, Z o RB se ignora. Una caída impide marcar pero
permite volver. Si el juego reinicia automáticamente, conserva la marca
hasta que se sustituya, se reinicie manualmente o termine la sesión.

`ScalarDynamicWorld.fork()` duplica las fuentes móviles, los apoyos y los
contactos pendientes sin reconstruir las rejillas. Se comparten los índices
y sus cachés de consulta para uso secuencial. Cada copia tiene su propia
cámara, estadísticas y estado de juego. La amortiguación de cámara y el
transporte de la balsa influyen en el paso siguiente aunque la imagen actual
parezca idéntica. El informe coteja el foco preciso de `FollowCamera.focus`
y ambos apoyos con los valores previos a la captura. La copia se realiza
sólo al marcar o volver. El recorrido automático sigue sin usar marcas.

## Enmienda del bloque 103 · Cadencia observada en el juego

`--cadencia` se activa de forma independiente en los dos modos con ventana.
El observador recibe una muestra por ciclo y lee el tiempo monótono en
nanosegundos cuando aumenta el contador de dibujos del pintor. Lo hace al
volver del dibujo, antes de la espera y de comprobar el foco. El juego
sigue utilizando su propia lectura para avanzar. El intervalo medido incluye
el trabajo entre dos finales de dibujo en CPU. La presentación en pantalla
y el tiempo específico de GPU requieren mediciones distintas.

El primer dibujo activo establece la referencia. Un ciclo sin superficie
puede ejecutar física. El próximo dibujo incluye esa demora y esos pasos,
incluso si se acumulan más de ocho entre dibujos. Las pausas, incluidas
las de seguridad, rompen la referencia aunque el pintor conserve datos
antiguos. Un paso suelto sólo incrementa el total histórico. Al reiniciar
o recuperar la marca comienza otra trayectoria. B cierra el intervalo a
la escala previa y el siguiente comienza desde esa misma imagen. Si en
la transición falta el dibujo, se espera a una nueva referencia.

Las dos velocidades tienen totales separados. La tasa divide el número
de intervalos válidos por la suma de sus duraciones. Para cada velocidad
se conservan 8.192 duraciones recientes en un búfer circular. Los dos
búferes ocupan 128 KiB de datos. Los percentiles se calculan sólo al salir.
La sesión sin intervalos medibles informa `sin_datos`. El informe de foco
conserva su criterio de reanudación. Ambos JSON pueden coexistir.

## Alternativas, límites y verificación

- Multiplicar el paso físico por el tiempo de dibujo cambiaría la trayectoria
  y la resolución de contactos. Dormir hasta una fecha objetivo tampoco
  permite compensar un dibujo demasiado lento.
- El límite heredado de ocho pasos protege frente a demoras largas. A
  velocidad normal, por debajo de 7,5 dibujos por segundo sostenidos
  se pierde tiempo de juego.
  La consola publica el número de pasos perdidos por demora.
- Las pulsaciones de salto se agrupan en una sola intención entre dos pasos.
  No se reconstruyen las horas exactas de los eventos dentro de una tanda.
  Un monitor rápido puede mostrar la misma postura dos veces. El modo
  automático conserva una muestra de la física por cada paso ejecutado.
- Esta integración usa el reloj existente y el pintor actual. La migración
  del juego al bucle completo de `Engine` sigue abierta. La prueba de GPU
  física de la fase 25 sigue teniendo su propio banco de coste por dibujo.
