# Bloque 103 · Decisiones del panel

Tres revisores sobre `4aae64a`. CPython 3.14.5, reloj y superficie
simulados, sin GPU y con temperatura sin controlar. Se repitieron los
controles deterministas y se contrastaron por separado los tiempos y
los contadores de juego. Rige el [diseño](fase26-bloque103-v1.md).

1. **Contar dibujos completados.** En la ruta automática a ocho pasos
   por ciclo, 74 ciclos llevaron a los 585 pasos. Con superficie, sin
   superficie al final o sin superficie en todo el trayecto se obtuvieron
   74, 73 y 0 dibujos. Los últimos pasos dibujados fueron 585, 584 y
   ninguno. Contar el incremento de `frames_dibujados` y contrastar sus
   datos. No inventar un dibujo al salir. Distinguir victoria, límite,
   caída, cierre y Escape. Mantener los códigos de salida del juego.
2. **Medir al terminar.** Con inicios separados 10 ms y seis dibujos que
   tardan 1, 1, 9, 1, 9 y 1 ms, medir inicios o finales da 100 Hz, pero
   el p99 pasa de 10 a 18 ms. Leer un contador monótono al volver del
   pintor y antes de cualquier espera o informe. Publicar la tasa como
   intervalos divididos por tiempo acumulado. La pantalla puede presentar
   a otra cadencia.
3. **Mantener los huecos ordinarios.** Separaciones de 1, 122, 3, 3 y 1
   unidades de 1/120 s entre dibujos dieron 0, 9, 2, 1 y 1 pasos. Hay 52
   descartes, 4,61538 Hz, p50 de 25 ms y p99 lineal de 977 ms. Contar los
   nueve ciclos daría 8,30769 Hz. El máximo de ocho pasos es por ciclo.
4. **Cortar en cada discontinuidad aunque falte la superficie.** En dos
   recorridos de 25 ciclos con mando, B, C, X, Z, foco, desconexión y
   reinicios se registraron 24 dibujos y 16 pasos. Restar contadores sin
   segmentar dio saltos de −2, −12 y −1. Ignorar sólo los dibujos en pausa
   dejó huecos falsos de 5, 4, 4, 1 y 1 s. Se esperan ocho intervalos a
   velocidad normal y tres lentos, con 13 pasos entre dibujos. El dibujo
   de B cierra el tramo a la escala anterior y sirve de referencia a la
   nueva. Si falta ese dibujo, romper la referencia. La pausa y la
   sustitución de partida siempre cortan el tramo.
5. **Acotar la memoria.** Totales y tasa para toda la sesión. Percentiles
   lineales sobre los últimos 8.192 intervalos de cada velocidad. Indicar
   cuántos se usaron y cuántos quedaron fuera. Calcularlos al salir.
   Una escala sin intervalos se declara sin datos. Probar el desbordamiento
   y mantener el informe de foco independiente del de cadencia.
