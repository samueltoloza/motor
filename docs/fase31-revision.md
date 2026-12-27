# Fase 31 · Revisión adversarial y refutación

Sobre la implementación de la [propuesta](design/fase31-v1.md), tres
revisores ejecutaron casos independientes de reloj, planificador y
continuidad. Las correcciones se decidieron tras repetir los fallos
en el servidor. Estos casos miden recuentos y valores, sin cronometraje.
El [informe](fase31-informe.md) recoge los tiempos y sus condiciones.

## Control del tiempo

| Caso reproducido | Antes de corregir | Resultado al repetir |
| --- | --- | --- |
| Pausa o escala cero durante la primera actualización de cuatro | Se ejecutaron los 4 pasos | 1 confirmado y 3 descartados |
| Cierre de la aplicación en el primer paso manual | 4 pasos y presentación con aplicación detenida | 1 paso, 3 descartes y parada solicitada |
| Reanudar en `before_frame` después de un segundo en pausa | 8 simulaciones y 52 descartes | 0 y 0 |
| Restaurar el índice 50 antes de los controles | El contexto mostraba 0 y el reloj 50 | Ambos muestran 50 y se ejecutan 51 a 54 |
| Pausar tras tres pasos y reanudar con medio intervalo | La muestra visual retrocedía de 0,562573786 a 0,552192586 | Se mantiene en 0,562573786 hasta una nueva confirmación |
| Solicitar un paso con el avance histórico del reloj dentro del control | Índice 1, dos ciclos de pared y 0 sistemas | Se rechaza el segundo conductor y queda el índice 0 |
| Adelantar cuatro pasos directamente antes de la actualización | Se ejecutaron 5 a 8 | Se rechaza antes de simular |
| Confirmar desde el callback en el primer paso | Secuencia 1, 3, 4, 5 e índice final 4 | La confirmación pertenece al conductor reservado y el reloj no ofrece dicha operación |

Adquirir un segundo conductor falla, incluso desde otro motor. El reloj
vuelve a admitir conducción externa al cerrar la sesión. El contexto
expone el reloj como propiedad de lectura. Antes de proteger la
identidad, cambiar el reloj por otro con índice 200 durante los controles
permitía ejecutar cuatro pasos y guardar 200.

El panel observó conversiones implícitas de valores lógicos y secuencias
de bytes a segundos. Se validan intervalos reales, contadores enteros y
el rango de archivo. Se comprobó también que los índices enteros de
NumPy se conservan. La revisión detectó que el primer filtro por tipo
exacto los rechazaba. Los escalares que representan números reales se
convierten a la precisión de Python antes de acumular.

## Planificador y presentación

El revisor generó diez planes de doce sistemas por ejecutor con semilla
317 y seis selecciones por plan, incluidas entradas repetidas y
generadores. Las 120 selecciones coincidieron con los miembros esperados.
Las 121 llamadas marcadas para hilo principal del secuencial y las 74
del paralelo se ejecutaron en el hilo llamante. Las comprobaciones
permanentes cubren las dos clases de ejecutor, barreras, elección de
fase, orden, uso del hilo y reutilización de etapas.

Las capturas de la sonda comprobaron que medio intervalo altera solo la
pista interpolada. En pausa dos imágenes coinciden byte a byte. El paso
suelto produce otra imagen. Una corrección adicional mantiene la muestra
más reciente al salir de pausa hasta confirmar un paso nuevo.

## Guardado, recarga y errores

El revisor guardó tras un segundo con 30, 60, 120 y 144 iteraciones.
En las cuatro cargas se obtuvieron 60 pasos, índice de aplicación 5,
resto 0 y ningún paso al seguir en pausa. Las interrupciones durante
el primero, segundo y octavo paso de un segundo dieron respectivamente
0, 1 y 7 confirmaciones y 60, 59 y 53 descartes. Al completar el
presupuesto hubo 8 confirmaciones y 52 descartes.

Se reprodujo la división por una constante global recargada de 1 a 0.
El intento fallido anunciaba recuperación pero el plan anterior veía
todavía 0 y volvía a fallar. Se conservan los símbolos anteriores
durante la cuarentena y se restauran selectivamente los metadatos de
componentes sustituidos. Tras repetir, el módulo volvió a contener 1
y el paso siguiente confirmó el índice 2. Se probaron recargas reales
con fallo en simulación, en presentación, en una constante y sin error.

La recuperación protege el código, los índices y el plan. No es una
transacción general de memoria. Las escrituras realizadas por sistemas
anteriores, los efectos externos y los cambios internos de objetos
mutables pueden permanecer. La restauración de símbolos es superficial.
No se inyectó pérdida física del dispositivo.

## Control del banco

El revisor inyectó un reloj determinista con parejas A = [1, 10, 100]
y B = [2, 100, 200] µs. En las tres modalidades obtuvo una mediana de
razones de 2 y una diferencia mediana de 90 µs. Las huellas, contadores
y la suma de los valores de presentación se comparan fuera de la región
cronometrada.
