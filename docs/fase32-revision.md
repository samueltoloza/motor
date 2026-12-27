# Fase 32 · Revisión adversarial

La repetición adversarial de 250 intervalos y órdenes de control dio cero
divergencias y 23 descartes por demora en ambas rutas. Repetí la tanda
terminal con 74 ciclos de ocho pasos y obtuve 585, siete hitos y cero
descartes. Dos revisores localizaron un defecto adicional de formato. Con
una superficie HDR prestada reproduje un pase de escena sin POST. El motor
ahora consulta scene_hdr y exige presentación como al abrir la ventana.

El verificador físico podía aceptar el mismo registro a tres escalas.
Confirmé las tres aceptaciones con datos de CPU. Se exige un único JSON
nuevo por ejecución, adaptador físico, escala, interpolación, contadores y
XML sin omisiones. El nuevo test rechaza CPU y escala incorrecta.

La primera ejecución dirigida descubrió un campo ausente en los slots de
Engine. Tras corregirlo, cuatro pruebas fallaron. Migré las dos sondas de
captura al backbuffer final de Engine manteniendo las comparaciones de
píxeles y evité arrancar el motor con la ventana ya cerrada. Pasaron 153
casos dirigidos y después 80 tras las correcciones adversariales.
