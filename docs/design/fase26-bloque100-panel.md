# Bloque 100 · Panel y decisiones

Rige el [diseño](fase26-bloque100-v1.md) con las precisiones siguientes.
Tres revisores sobre `6d67e7c`, CPython 3.14.5, sin GPU ni mando físico.
Conteos funcionales, estado térmico sin controlar.

1. La recomposición de flancos por estado de `ActionMap` perdió las dos
   pulsaciones breves de espacio ensayadas. La entrada del teclado sí las
   conservó. Combinar una vez los flancos de cada muestra, manteniendo el
   teclado. Prioridad del vector completo, incluso si dos teclas opuestas
   se anulan. El eje bruto de 0,59 entrega 0,49999997. A 0,18 queda un
   residuo de 8,72 × 10⁻⁹. Tratar como cero el ruido de redondeo al borde
   de la zona muerta. Conservar la intensidad y limitar la diagonal mediante
   la normalización de la física. Un eje NaN movió 2,6235 m en 30 pasos.
   Desarmar el mando ante valores no finitos en la palanca utilizada.
2. Dos repeticiones dieron cuatro flancos al reconectar A, Start, Y y
   arriba retenidos. Al paso 480, ignorar la desconexión con un salto
   pendiente y un segundo de intervalo dio el paso 488 y 52 descartes.
   Una comprobación independiente observó tres flancos de tres botones,
   altura 1,663333 m y los mismos 52 descartes. Suspender antes de
   reiniciar o procesar pausa. Desarmar al ocultarse y exigir al menos
   una muestra neutra al conectar o recuperar la ventana. No leer oculto.
   Sólo se reconocen desconexiones observadas entre lecturas.
3. Simular pérdida de foco al desconectar acreditó una vuelta inexistente
   en dos de dos ejecuciones. Si Start se procesa después de observar la
   entrada, el informe califica de fallo la reanudación legítima. Separar
   las causas. Compartir la intención filtrada con el monitor. En el modo
   opcional `--mando --informe`, exigir además una vuelta completa de foco
   reanudada con Start sin P. El teclado siempre permite seguir jugando.
4. El banco anterior aceptó 585 muestras con W accidental o con avance
   predeterminado aunque se ignorara el mando. En dos repeticiones,
   intercalar tres pasos neutros (12–14) y salto en el 13 dio 588 muestras
   idénticas entre palanca y teclado. El avance predeterminado divergió en
   577. Se adopta esa ruta, sin W en el brazo de mando, con una lectura
   por muestra y comparación de estado fuera del cronómetro. La ruta
   simple de 585 pasos se mantiene como regresión independiente.
