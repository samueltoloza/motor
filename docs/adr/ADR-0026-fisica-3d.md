# ADR-0026 · Procesar juntos los subpasos de RigidWorld

## Contexto

La extensión de [ADR-0022](ADR-0022-rigidos.md) aceleró los impulsos.
En la figura de referencia restaurada seguían costando 3,25 ms los dos
subpasos completos. En 90 pasos instrumentados, detectar acumuló 0,348 s
e integrar 0,163 s sobre 0,695 s totales. El motor debe conservar la
respuesta de las articulaciones y el orden de los contactos.

## Decisión

Extender el módulo opcional `rigid_ext` existente. En cada llamada a
`RigidWorld.step` se copia una vez el estado al lote privado de C.
Se reutilizan las reservas del barrido, las filas y los contactos durante
los subpasos. El barrido ordena por extremo izquierdo y desempata por
índice de entrada. La lista de adyacencia de las uniones omite los pares
enlazados en ambos sentidos. Se recortan las caras de las cajas en el
orden de Python y se deduplican los puntos sin reordenar.

Cada subpaso aplica fuerzas y pares, detecta, prepara las restricciones,
resuelve los impulsos y avanza la postura. Cada fila empieza con acumulador
cero. Se libera el GIL solo durante el bucle de impulsos sobre memoria
privada. Las operaciones que necesitan la misma norma que Python usan
`math.hypot` con el GIL. Se sigue compilando sin `/fp:fast`.
Solo se publican los estados finales y los contactos del último subpaso.
Las fuerzas se consumen al terminar el paso.

Solo se conservan entre pasos los índices y anclajes inmutables de las
uniones. Retirar un cuerpo o crear una unión los invalida. Las poses,
velocidades y fuerzas se leen de nuevo en cada llamada. La API pública
`detect()` conserva la implementación de referencia, también disponible
para comparar el orden y la geometría con el lote nativo.

## Alternativas y evidencia

El [panel](../design/fase37b-panel.md) midió el techo de podar pares y
el coste de generar vértices con numpy. Quedaban 1,68 ms incluso al
suprimir artificialmente toda la detección. Un prototipo con llamadas
por par y por subpaso dejó 1,0292 ms de mediana y 2,3805 ms de p99. El
perfil mostró 11.000 entradas al generador de planos y 7.000 construcciones
de contactos en 200 pasos. Se decidió agrupar también el barrido y los
contactos. El [informe](../fase37b-informe.md) recoge los tiempos finales.
Se mantuvieron la resolución de fricción y las ocho iteraciones.

## Compatibilidad y límites

El wheel portable y `native=False` conservan la referencia Python.
Con una extensión antigua se conserva `solve`. También se usa esa vía
para subclases de mundo o cuerpo, de forma que se ejecuten sus métodos
sobrescritos. La propiedad `native` conserva el significado original,
disponibilidad del solucionador de impulsos. El banco exige además el
paso completo y falla si falta recompilar.

Cada mundo se usa desde un hilo. La detección es discreta. Sigue habiendo
una copia de entrada y otra de salida por paso y reservas de memoria por
lote. La memoria depende de los cuerpos, las uniones y los contactos.
En una escena densa el número de contactos puede crecer cuadráticamente.
El presupuesto debe volver a medirse al cambiar la carga.
