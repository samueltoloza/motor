# ADR-0017 · PNG nativo y colisión por instancias

Decisión de la fase 33.

Se adopta C sobre la API de CPython con METH_FASTCALL. La dependencia serial
de Paeth es un bucle de enteros y la compilación existente ya resuelve la
ABI sin intermediarios. No hay una incógnita de velocidad frente a Rust que
justifique otro compilador para esta entrega. En x64 se calculan los cuatro
canales RGBA con SSE2 sin leer más allá del píxel. El bucle escalar C cubre
las demás configuraciones. Python sigue siendo el oráculo cuando falta
la extensión. Un módulo presente con errores de importación propaga el fallo.
Los binarios del servidor no se versionan. Usar
`python -m scripts.build_native` con MSVC y cabeceras locales.

El formato PNG, la generación de mips y el almacenamiento no cambian. La
extensión recibe bytes privados del descompresor, comprueba las dimensiones
antes de multiplicar y publica bytes reconstruidos una vez recuperado el GIL.

DynamicWorld identifica las instancias por la rejilla que comparten. Agrupa
hasta 16.384 posiciones locales por tanda, con mínimo de una instancia cuando
los cuerpos exceden ese valor. Mantiene doble precisión en las matrices hasta
la conversión a la representación local float32. Los contactos llevan los
identificadores originales. La escala o cizalla opcional se aplica en
DynamicMesh.bake_affine antes de generar la rejilla, manteniendo rígidos los
movimientos posteriores, sin deformación continua.

La alternativa de reescribir el cruce de plataformas en C se evaluó sobre
el perfil de la solución que ya usa primitivas compiladas de NumPy.
El coste propio de la preparación fue 4 ms en 16 llamadas de 43 ms acumulados.
El mayor ahorro vino de evitar consultas repetidas. El perfil no respalda
duplicar en C la selección de triángulos para este juego. El mismo criterio
de demanda se aplica al camino escalar, el barrido y las herramientas de
geometría. Los resultados y límites están en el [informe](../fase33-informe.md).
