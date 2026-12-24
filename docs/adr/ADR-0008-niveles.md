# ADR-0008 · Representaciones visuales y físicas de un nivel

Aceptada el 24 de diciembre de 2026 para la fase 25. [Diseño](../design/fase25-v2.md).

## Contexto

En el nivel anterior R5 garantiza que el dibujo y la rejilla leen el mismo
objeto. Es útil para escenas donde cada cara visible es física. En el valle
una tabla del puente es decorativa y cambiar la subdivisión del relieve no
debe cambiar el apoyo de un personaje.

## Decisión

El formato de intercambio sigue siendo GLB. El consumidor de niveles opta por
`engine.geometry.load_level`. El cargador de mallas completas y el juego
anterior mantienen sus contratos. En la receta, un grupo compone giros sobre Y
y traslaciones de hijos. Al exportar se hornea el giro local y se expande cada
instancia. Un nodo glTF por representación, con traslación y `extras.motor`.

| Campo | Contrato |
| --- | --- |
| `id` | Ruta jerárquica de la pieza. Cada segmento carece de barras |
| `role` | Pareja `visual` y `collision`, o un único `decoration` estático |
| `closed` | Exige superficie estanca, orientación por componente y volumen positivo cuando vale verdadero |
| `source` | Nulo para estáticos. Entero único por cuerpo móvil |
| `kind`, `param` | En colisión, tipo de 8 bits y parámetro de 16 bits, ambos sin signo |

Los triángulos de una pieza física comparten tipo y parámetro. Para dos
superficies se escriben dos piezas. El material visual y la clase geométrica
por normal se conservan por separado. La máscara de degenerados de
`CollisionMesh` filtra también los dos canales. En un nivel se rechaza un
cuerpo que perdiera caras. El mundo escalar busca la regla en `surfaces` y
publica coeficiente y umbral efectivos junto a la fuente y el índice filtrado.
El vectorizado publica los identificadores y mantiene su dinámica de esfera.

El cargador comprueba la traslación común, los límites a 1 mm y el inventario
de cuerpos solicitado por el juego. Es posible declarar un adorno sin
colisión. Un cuerpo obligatorio sustituido por un adorno falla. Las cajas son
una condición necesaria. Los huecos interiores y la transitabilidad requieren
además pruebas de recorrido.

Los estáticos visuales se agrupan por material al cargar. Los móviles tienen
malla y rejilla locales. Para el valle, el pintor traslada la matriz del pase
móvil con el origen que publica el mundo físico. La vista previa reúne también
esos móviles en la posición inicial. La carga y el cocinado se hacen fuera del
bucle de juego, sin dependencia de GPU. Una modificación de la receta exige
recocinar y cargar de nuevo.

## Alternativas y riesgos

- Mantener una malla común vincula el coste de la simulación al detalle artístico.
- Codificar física en el material visible multiplica los dibujos y acopla dos
  decisiones independientes. El exportador además reordena por material.
- El instanciado de GPU y un formato especial de posiciones para colisión
  ahorrarían memoria. Hoy la repetición es de autoría y el GLB conserva
  normales y UV incluso en los nodos físicos. La medición de coste de esas
  alternativas queda pendiente.
- El identificador de triángulo sólo tiene sentido junto con la fuente y en
  la versión cocinada que lo publicó. Una recocción puede renumerarlo.
- Las plataformas del formato admiten traslación durante el juego. Girarlas en
  tiempo real exigiría transformar también las normales de iluminación.
