# Bloque 101 · Panel y decisiones

Tres revisores sobre `ee89d92`. CPython 3.14.5, intervalos sintéticos,
sin GPU y sin control térmico. Rige el [diseño](fase26-bloque101-v1.md)
con estas condiciones.

1. Con medio paso acumulado, una muestra de 1/60 s al pulsar B y otras
   cuatro iguales, el patrón correcto es 1, 0, 1, 0, 0. Cambiar antes dio
   0, 1, 0, 0, 0. Vaciar la fracción dio 1, 0, 0, 0, 1. A escala ¼,
   un segundo exige ocho pasos y siete descartes. Los dos reinicios
   probados conservaban ¼ y al perder en pausa se volvía al juego activo.
   Refutación independiente en dos repeticiones idénticas. Todo reinicio
   restablece la velocidad. Si X acaba en caída, mantener esa postura
   hasta R o reanudación. La meta conserva su salida habitual.
2. Reanudar, avanzar 1/60 s en cámara lenta y pausar dio cero pasos en
   dos de dos intentos. Usar una operación explícita del reloj en pausa.
   X consume un ciclo y un solo paso con la entrada actual. La pausa de
   seguridad sigue siendo inviolable. No heredar un salto de otra muestra
   en pausa.
3. Tras 512 eventos previos, B, X y espacio perdieron seis flancos, y P
   conservó sus dos flancos. Reservar también B, X, R y espacio. El mando
   aceptó Start tras conectar con B o X ya pulsados. Incluirlos en el
   requisito de reposo. El monitor aceptó un cambio de escala durante la
   suspensión con cinco pasos en vez de ocho. Cotejar la escala aparte
   de la foto física. Mostrar en el título si se permite X.
4. En dos repeticiones de la ruta con tres pasos neutros y salto en el
   13 se observaron 588 pasos iguales en 588 ciclos normales, 588 ciclos
   largos a ¼ y 2.352 ciclos de duración normal a ¼. El control previo
   ignoró B (cuatro pasos en vez de uno) y X (cero en vez de uno).
   Comparar por parejas un paso por ciclo con la misma trayectoria,
   órdenes reales, reloj y estado físico verificados fuera del cronómetro.
   Añadir por separado la prueba de cuatro intervalos por paso.
