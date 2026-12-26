# ADR-0011 · Dibujo entre pasos físicos en el valle

**Adoptada en la apertura de la fase 27.** Complementa el
[reloj de la fase 26](ADR-0009-tiempo-valle.md). El
[panel](../design/fase27-v1-panel.md) observó 84 posturas repetidas en
144 intervalos normales y 129 en cámara lenta.

## Decisión

El modo opcional `--interpolar` conserva la postura inmediatamente
anterior al último paso de la tanda. El peso de la postura actual es
la fracción restante de `GameClock`. Se usa el mismo peso para el ojo,
el personaje y la balsa, con la orientación fija de este nivel. Las
posiciones se interpolan antes de proyectar. El pintor recibe los mismos
tipos de datos que necesita para componer las tres matrices por lotes.

El estado visual pertenece a la sesión y queda fuera de la partida y de
las copias de práctica. Al pausar, interrumpir, reiniciar, marcar, volver,
perder tiempo por el límite del reloj o llegar al final se descarta el
par. Se presenta el estado físico exacto hasta el siguiente paso ordinario.
Cambiar de velocidad conserva la fracción que ya avanzó el reloj.

## Alternativas y consecuencias

Extrapolar usando la velocidad predeciría mal contactos, frenadas y
saltos. Avanzar la cámara por dibujo afectaría a su amortiguación y
duplicaría consultas de colisión. Mezclar desde el dibujo anterior
alargaría el intervalo al cambiar la frecuencia de pantalla.

La interpolación introduce un paso de retraso respecto al tiempo de
juego, hasta 16,67 ms a velocidad normal o 66,67 ms a un cuarto. Se
mantiene la presentación directa por defecto. El segmento entre dos
ojos válidos podría atravesar geometría. Se mantiene abierta la evaluación
de oclusiones y del control en PC antes de cambiar el valor por defecto.
