# ADR-0021 · Navegación por triángulos

## Contexto y decisión

El motor ya dispone de CollisionMesh y de superficies cocinadas. Crear
`engine.ai.NavMesh` a partir de triángulos orientados hacia arriba, una
malla de colisión o celdas transitables. Las caras de colisión conservan
sus índices después del filtrado. Los obstáculos pueden hornearse como
huecos, excluirse mediante su tipo de suelo o cerrar caras al consultar.

La búsqueda espacial usa celdas en XZ y un índice aparte para caras que
abarcan más de 256 celdas. La consulta interpola Y con coordenadas
baricéntricas y elige el piso más cercano dentro de la tolerancia.
Solo hay una transición cuando dos caras comparten una arista de igual
posición tridimensional en sus dos extremos. Se rechazan portales con
anchura horizontal menor o igual al diámetro. A* usa distancia entre
centroides como coste y distancia euclídea restante como heurística.
La desigualdad triangular da una cota inferior en este grafo.

## Alternativas y límites

Una rejilla plana universal confundiría puentes y suelos. Se devuelve
una línea directa cuando atraviesa todos los portales horizontales del
corredor en orden, y en otro caso se pasa por sus puntos medios. El camino
es válido sobre la superficie conectada y puede ser más largo que la
geodésica. No se inventan enlaces entre pisos ni se une una junta en T.
Al construir desde colisión, recortar el suelo en torno a obstáculos,
reservar altura libre y holgura lateral para el agente. El filtro de radio
en un portal no equivale a erosionar todos los bordes. Para una balsa
móvil el juego debe planificar la transferencia.

El banco de F37 favorece hornear una vez. En esta muestra el coste de
consulta supera 1,5 ms en p99. Es trabajo para planificar por solicitudes,
fuera del bucle por agente. La caché de caminos y el particionado por
sectores deben evaluarse antes de trasladar la búsqueda a C.
