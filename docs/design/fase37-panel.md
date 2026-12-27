# Fase 37 · Panel previo

El panel ejecutó casos sobre las bibliotecas y geometría reales del motor.
Contrasté en el servidor los hallazgos que afectan al contrato.

- Dos triángulos de 37,875 grados tienen una arista de 0,4561 m y una
  proyección horizontal de 0,36 m. Un diámetro de 0,4 m no cabe.
  CollisionMesh deja dos de tres caras al retirar la degenerada y conserva
  las etiquetas 2 y 3. El Valle tiene 1.248 de 2.486 normales sobre 0,707.
  Se trabajará sobre índices de colisión, con anchos en XZ.
- Una caja de dimensiones 4, 2, 1 y masa 2 tiene momentos 0,8333, 2,8333
  y 3,3333. Tras girar 90 grados en Y, un impulso angular unitario en X
  debe dar 0,3. Dos cajas delgadas a 45 grados con AABB solapadas pueden
  conservar un hueco de 0,08284 m. Se requiere SAT en los ejes propios.
- Con libsndfile 1.2.2, Opus de 1.031 muestras tuvo 263 diferencias al
  leer en bloques de 256. En 48.000 fueron 128. Confirmé cero diferencias
  en ocho longitudes de 512 a 480.012 usando lecturas de 4.096 y un último
  tramo de hasta 8.192. El panel confirmó 18 casos estéreo y detectó
  imprecisión al buscar. Usar índice de caché y reapertura secuencial.
- Lupa 2.9 admite Lua 5.4 con límite de memoria. Wasmtime 51 parte de
  1.000 unidades y dejó 998 al ejecutar una identidad f64. Probar límites
  también durante la carga. Babel 2.19 distingue las seis categorías de
  árabe y en ruso 1, Decimal("1.0") y 22 dan one, other y few.
  Conservar el tipo y seleccionar por el idioma del mensaje efectivo.

Las comprobaciones previas son funcionales, sin perfiles de tiempo.
