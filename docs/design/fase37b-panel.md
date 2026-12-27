# Fase 37b · Panel del diseño

Se evaluó [la propuesta](fase37b-v1.md) antes de modificar el motor.

- Geometría. El revisor contó 26 pares en dos subpasos, 23 con contacto.
  En la refutación se contaron 13 por subpaso, 17 y 18 contactos de
  los que 16 y 17 son con el plano. Dos cubos separados por 0,9 nm
  produjeron cuatro contactos y a 1,1 nm ninguno. Conservar tolerancias,
  secuencia de vértices, eje ganador y tratamiento de las aristas.
- Precisión. El revisor encontró 543 diferencias entre 3.520 normas
  de cuaternión al usar una raíz de suma de cuadrados. En la refutación,
  seis de las doce rotaciones de la instantánea diferían. Para un giro
  próximo a 15 rad/s se confirmó que 15,000000000000002 y
  15,000000000000004 producen una y dos divisiones al mismo dt.
  Mantener math.hypot y el orden de las divisiones.
- Banco. El revisor midió 0,1343 ms de restauración en 24 intentos.
  Se repitió en cinco rondas de cien, con medianas de 0,1279 · 0,1289 ·
  0,1285 · 0,1287 · 0,1284 ms. El setter cambia componentes en hasta
  1,11 × 10⁻¹⁶. Se mantendrá para ambos brazos. En 24 pasos libres se
  confirmaron entre 18 y 19 contactos. Ampliar a 5 × 200 pares y mostrar
  el p99 global y por ronda sin recortar las colas.

## Alternativas medidas

Servidor sin control térmico. Incluso al sustituir toda la detección por
un resultado constante como diagnóstico, el resto costó 1,712 · 1,691 ·
1,686 · 1,675 · 1,674 ms por paso restaurado. Podar pares resulta
insuficiente. Solo generar y filtrar vértices de diez cajas contra Y=0
con numpy costó 0,109 · 0,109 · 0,108 · 0,103 · 0,103 ms por subpaso
sin crear contactos ni resolver los demás pares. Multiplicar matrices
cambia la asociación de sumas. Los giros usan una cantidad variable
de subdivisiones e iteraciones y cada una depende de la anterior.

Se aprueba extender el núcleo C ya medido, con validación cruzada de
la detección, integración e impulsos y control del coste total.
