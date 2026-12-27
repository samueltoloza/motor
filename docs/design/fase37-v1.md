# Fase 37 · Subsistemas de propósito general

El director ha pedido capacidades independientes de los juegos actuales.
Se amplía el criterio de la F36 y se preserva la entrega ya publicada.
Una única entrega con ejemplos autónomos, ADR y mediciones por subsistema.

## Diseño previo y criterios falsables

1. engine.ai.NavMesh. Construir sobre triángulos de CollisionMesh, filtrar
   pendientes y superficies y enlazar portales transitables. Localización
   por XZ y cota Y para varios niveles. A* entre triángulos, puntos dentro
   del corredor y exclusión dinámica de caras. Probar un rodeo con hueco,
   pendientes, pasillo estrecho y dos pisos desconectados.
2. engine.physics. Mundo de sólidos con paso fijo y subpasos. Posición,
   cuaternión, momento angular e inercia de esfera y caja en coordenadas
   locales y globales. Contactos con planos y otros cuerpos, incluyendo
   cajas orientadas, fricción, restitución e impulsos fuera del centro.
   Uniones de pivote y distancia y una figura articulada de ejemplo.
   Comprobar conservación de momento, giro y caída, error de anclaje,
   reposo, choque oblicuo y estabilidad de la figura. Referencia propia
   en Python. Evaluar el coste medido antes de añadir código C o Rust.
3. engine.audio. Leer Ogg Vorbis y Opus reales con libsndfile mediante
   soundfile. Descodificar por bloques en el productor, fuera del callback
   del dispositivo. Integrar voces con Mixer, bucle, fin parcial, búsqueda,
   canales, errores y cierre. Verificar 48 kHz, límites de memoria y
   correspondencia con la decodificación completa de señales de prueba.
4. engine.i18n. Catálogos UTF-8 por idioma, fallback regional y de idioma
   base, plurales CLDR y parámetros nominales, sin evaluación de código.
   Comprobar cambios en vivo, acentos, plurales no binarios y claves ausentes.
5. engine.scripting. Módulos Lua y WebAssembly reales mediante Lupa y
   Wasmtime, con funciones numéricas y estado por instancia. Limitar
   instrucciones y memoria, evitar capacidades de SO por defecto y
   rechazar imports WASM. Probar los dos runtimes con estado, errores,
   aislamiento, agotamiento de presupuesto y cierre. Scripts locales
   de confianza, sin prometer aislamiento de código hostil.

## Integración

API pública en inglés, textos y documentación en español. Dependencias de
frontera aisladas y carga diferida. Demostración reproducible sin pantalla.
Contrastar cada subsistema con una referencia pareada, cinco rondas y
control nulo. Revisar compatibilidad de capas, idioma, wheel, CI y ejemplos.
La demostración debe permitir usar el motor sin modificar ningún juego.
