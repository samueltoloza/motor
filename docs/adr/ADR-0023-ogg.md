# ADR-0023 · Ogg Vorbis y Opus por bloques

## Contexto y decisión

El mezclador funciona a 48 kHz y panoramiza voces mono. Se incorpora
[soundfile](https://python-soundfile.readthedocs.io/en/latest/) para la
frontera con libsndfile. Los algoritmos de los códecs se ejecutan en la
biblioteca y la coordinación, conversión a mono y bucle permanecen en
Python y NumPy. El dispositivo continúa consumiendo AudioRing.

OggStream recibe una ruta o bytes. En disco se mantiene una caché de
hasta 8.192 frames de PCM float32, 32 KiB en mono o 64 KiB en estéreo.
El tamaño excluye los búferes privados de libsndfile y la memoria del
llamador. Una lectura de salida de dos dimensiones conserva los canales.
Una salida unidimensional obtiene la media. El productor debe precargar
el anillo y conservar el flujo abierto. Una voz exige un cursor propio.

## Alternativas y límites

El final de Opus presentó diferencias con lecturas pequeñas. Se usan
lecturas de 4.096 frames y la última de hasta 8.192. Una búsqueda hacia
atrás fuera de la caché reabre la fuente y avanza desde cero. El coste
puede crecer linealmente con la posición. El bucle y la búsqueda
pueden generar E/S. Ejecutarlos en el productor y fuera del callback de
audio. Para efectos cortos, load_ogg devuelve un array (frames, canales)
con límite de 64 MiB de PCM. No hay remuestreo automático ni soporte de
contenedores distintos de Ogg en este adaptador.
