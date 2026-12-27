# ADR-0022 · Dinámica de sólidos y resolución nativa opcional

## Contexto y decisión

La colisión de cápsulas contra escenarios y los círculos de Colonia
siguen teniendo su propia API. RigidWorld añade movimiento y colisiones
tridimensionales independientes de la presentación. Masas positivas para
sólidos libres, masa cero para geometría fija y planos de un solo lado.
Las dimensiones de las cajas son completas. La inercia se calcula en
los ejes locales y rota con el cuerpo. El giro libre anisótropo usa un
punto medio implícito para el momento local y una rotación de Cayley.
Los sólidos con momentos principales iguales usan giro de eje y ángulo.

Barrido por X, descarte por radio, SAT de quince ejes para cajas y recorte
del polígono de contacto. La resolución secuencial considera punto de
impacto, restitución, fricción sobre un disco tangencial y restricciones
entre anclajes. El límite de inclinación se refiere a los ejes Y locales.
La figura articulada incluye cabeza, tronco, cadera y dos segmentos por
extremidad. Se omite colisión entre dos cuerpos enlazados.

## Evidencia para el nivel C

En el perfil inicial con 24 contactos, 16.044 resoluciones escalares
acumularon 0,254 de 0,452 s en diez pasos. Con ocho iteraciones la mediana
fue 19,910 ms y con una, 10,096 ms. El error máximo de anclajes pasó de
1,81 a 13,79 mm al reducir el trabajo. Control B/B con mediana 20,324
frente a 20,453 ms. Ratios de cinco rondas 2,011 · 2,014 · 1,952 · 1,962 ·
1,964 y del control 0,975 · 1,011 · 1,005 · 0,995 · 1,013. Dispersión del
suelo 1,717 y 1,148. Servidor sin control térmico. La dirección de cada
impulso depende de los anteriores. Vectorizar simultáneamente todas las
filas cambiaría el algoritmo. El barrido ya evita resolver pares lejanos.

Se usa C propio con METH_FASTCALL, una llamada por subpaso con contactos
o uniones. El módulo copia el lote a memoria propia, libera el GIL en las
iteraciones y devuelve velocidades. La construcción existente ya admite
MSVC. Incorporar Rust añadiría otro toolchain a esta operación. La referencia
Python se puede exigir con `native=False`. La opción `True` exige compilación.
El banco final usa una postura repetible idéntica, 18 contactos y los
arreglos de revisión. Véase el [informe](../fase37-informe.md).

## Límites

Detección discreta. Elegir subpasos según velocidad y grosor mínimo.
No hay resolución continua, formas cóncavas, ejes de bisagra anatómicos
ni garantías para diferencias extremas de masa o giro. El punto medio
limita su subdivisión y sus iteraciones. La solución fabrica datos
temporales por contacto y lote. Medir antes de usar escenas densas.
