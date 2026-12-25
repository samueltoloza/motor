# Bloque 102 · Panel y decisiones

Tres revisores sobre `b432dfb`. CPython 3.14.5, intervalos sintéticos,
sin GPU, sin control térmico. Rige el [diseño](fase26-bloque102-v1.md)
con estas condiciones.

1. En el paso 480, quitar el soporte interno o reiniciar el foco de la
   cámara deja idéntica la foto visible. Al paso siguiente se pierden
   0,007816472 m de transporte o el ojo se desvía 0,486854434 m.
   Dos repeticiones y dos refutaciones independientes idénticas. Al
   quitar sólo el apoyo del personaje en las brasas se vuelve a cobrar
   daño y la vida baja de 90 a 80. Preservar ambos apoyos y la cámara
   completa. Verificar también vuelo en el paso 40, hielo y lodo.
2. Una copia superficial comparte la pose de la balsa y el foco. En ocho
   pasos se desplazaron 0,084965127 m y 0,667961070 m respectivamente.
   Compartir la geometría y los índices, copiar el estado de las fuentes,
   apoyos, estadísticas y cámara. Vaciar la caché de celdas no cambió
   ninguna de las 105 muestras hasta la meta.
3. Tras 512 eventos se perdieron los cuatro flancos de C y Z. Al conectar
   con LB o RB pulsado se aceptaba Start sin reposo. Reservar ambos flancos
   y exigir reposo también de esos botones. Prioridad de salida, seguridad,
   reinicio explícito, pausa, vuelta válida, captura y controles de tiempo.
   Un retorno válido puede rescatar una caída. Si coinciden C y Z sin
   marca, sólo opera C. La marca guarda la escala y nunca el salto.
4. Simular una vuelta del paso 3 al 1 producía cuatro pasos y un reinicio
   al sustituir la partida, o un único paso al modificarla en el sitio.
   Mantener los tres pasos históricos. Distinguir el retorno en el
   informe, verificar metros y escala, no restaurar descartes históricos
   y renovar el título incluso en pausa. El progreso de una vuelta de
   foco no puede completarse en otra partida.
5. Una desviación de 0,125 m en el foco interno conservó la foto inicial
   y la llegada al paso 585, pero cambió las 105 muestras posteriores.
   El banco debe comprobar el primer paso posterior a cada retorno y
   las pruebas deben contrastar recorridos completos.
