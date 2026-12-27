# Fase 37b · Presupuesto de la física 3D

Seguimiento único de la [fase 37](../fase37-informe.md) en el motor.
La petición fija 1,5 ms para el paso completo de la escena de referencia.

## Línea de base antes de tocar el motor

En cc047a8, Xeon Bronze 3106, Windows y CPython con GIL sin pantalla,
sin control térmico, cinco rondas de 150 pasos restaurados arrojaron
medianas de 3,247 · 3,246 · 3,265 · 3,244 · 3,276 ms. El p99 por ronda
varió de 4,565 a 7,699 ms. En 90 pasos instrumentados se consumieron
0,695 s, de ellos 0,348 en detectar, 0,163 en integrar y 0,019 en la
extensión de impulsos. La detección ya descarta pares lejanos por barrido.

## Propuesta

- Acelerar con la extensión opcional los cálculos repetidos de los planos,
  la prueba de separación de cajas orientadas y la integración del giro.
  Mantener en Python la topología, las restricciones y la API observable.
  Validar con mediciones la frontera precisa, el coste de cruzarla y el
  margen. Conservar el orden de operaciones en doble precisión y el
  tratamiento de normas y empates. Tampoco se aproxima la fricción.
- Comparar antes de ampliar C el límite de podar más candidatos y el coste
  de vectorizar lotes pequeños. Mantener la implementación Python como
  oráculo. Si falta el binario, el modo automático debe seguir funcionando.
- Prohibido cachear la postura, reducir las iteraciones, eliminar contactos,
  dormir cuerpos o descontar la restauración. Contemplar mundos con
  distinta topología, cambios de cuerpos, fuerzas, pares y giros rápidos.

## Criterios de aceptación

1. Reproducir el banco original con la misma figura, impulso, 160 pasos,
   11 sólidos, 10 articulaciones, plano, dos subpasos, ocho iteraciones
   y dt de 1/60 s. Comparar con el camino nativo anterior sobre entradas
   idénticas en el mismo proceso. Cinco rondas pareadas con inversión,
   control B/B, suelo, dispersión y estado térmico declarado.
   Exigir mediana y p99 del paso restaurado por debajo de 1,5 ms en
   la serie ampliada. Publicar también pasos consecutivos sin restauración.
2. Comparar contactos y estado completo con Python a lo largo de trayectorias
   y de casos de borde, incluida la postura del banco. Cubrir el acceso
   directo a la extensión con entradas inválidas. Sin puertas de tiempo
   absoluto en pytest. Incluir comando de medición reproducible.
3. Revisión adversarial, refutación ejecutable, compilación, CI del proyecto
   e informe. Los identificadores nuevos se escriben en inglés.
