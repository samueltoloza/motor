# ADR-0016 · El Valle sobre Engine

Decisión de la fase 32.

Una aplicación que ya tiene una ventana e instaló callbacks puede prestar a
Engine la ventana, la entrada, el dispositivo y la superficie como una tupla
en ese orden. Las dos últimas entradas pueden ser nulas a la vez si otro
anfitrión asume el dibujo. El propietario debe mantenerlos vivos hasta cerrar
el motor. El motor adopta el formato HDR y la escala de la superficie y posee
las features que registra. ValleyScene solo hace de enlace con las piezas
que el pintor ya construyó.

El motor bombea, consolida la entrada y expone input_state en before_frame.
El anfitrión puede ajustar wall_dt del reloj de juego, cancelar el ciclo
mediante cancel_frame o suprimir solo la imagen con render_enabled. Los
controles se reinician cada ciclo. En update, end_batch termina después
de la barrera actual sin penalizar la parte de la tanda que ya no existe.
La sobrecarga real sigue contando. Las capturas de diagnóstico de un solo
dibujo conservan su API independiente.

Esta decisión evita crear una segunda ventana y mantener dos acumuladores.
Añade al contrato público la obligación de liberar la entrada antes del
dispositivo de ventana prestado.
