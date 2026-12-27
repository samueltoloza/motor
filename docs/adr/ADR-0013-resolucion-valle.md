# ADR-0013 · Separar resolución de escena y tamaño de presentación

**Aceptada el 26 de diciembre de 2026.** [Diseño](../design/fase29-v1.md)
y [panel](../design/fase29-panel.md).

## Contexto

La [fase 28](ADR-0012-ventana-valle.md) ajustó el encuadre al tamaño
físico. Una ventana mayor exige sombrear más píxeles. En el servidor
con renderizado por CPU, los dibujos llegan a retrasar la simulación.
También interesa comparar el coste de conservar la ventana grande
en el equipo con gráfica física.

## Decisión

La opción `--escala-render` configura la escena al iniciar la partida.
Su intervalo de 25 a 100 permite reducir cada eje hasta un cuarto.
El valor por omisión es 100 y conserva el pase directo. Para una
dimensión física positiva `d` y porcentaje `p` la dimensión interna es
`max(1, (d * p + 50) // 100)`. Un eje físico a cero suspende el dibujo.

El destino de presentación tiene siempre la dimensión comunicada por
la ventana. Su aspecto determina la proyección del nivel, la balsa y
el personaje. El tamaño interno determina exclusivamente el destino de
color y la profundidad del pase de escena. La captura lee la superficie
terminada. La cadencia informa de ambos tamaños por separado.

Para porcentajes menores de 100 se usan `OffscreenTarget` del mismo
formato que la superficie y el pase `Upscale` con filtrado lineal y
bordes limitados. En superficies sRGB la conversión de las componentes
de color se efectúa al muestrear y al escribir. El alfa es lineal.
El camino estable evita volver a crear el programa, el muestreador,
las texturas o los enlaces. Los recursos se preparan antes del frame.

Al cambiar la dimensión interna se construye una profundidad, un color
y un enlace candidatos. `Upscale.with_source` comparte el programa y
el muestreador, con un grupo de enlace independiente. Si falla la
preparación o el ajuste físico se liberan los candidatos. Tras aceptar
el cambio se publica el nuevo conjunto y se retira el anterior.
La RHI reutiliza la vista de una textura 2D de una sola capa y nivel
cuando coincide con el subrecurso solicitado. Si no se puede crear
la primera vista, la RHI libera la textura que acaba de asignar.

## Alternativas y límites

Una ventana menor también reduce los píxeles, pero cambia su tamaño
en el escritorio. Variar la escala automáticamente exigiría decidir
cuándo se acepta una pérdida de detalle y medir la estabilidad con
GPU física. Esta fase deja la elección en manos del jugador y mantiene
la misma escala al pausar, recuperar una marca o reiniciar.

El pase extra tiene un coste incluso al reducir muy poco la resolución.
Al reemplazar recursos pueden coexistir temporalmente los dos tamaños.
Las imágenes con menor detalle pueden mostrar bordes más suaves o
perder elementos finos. La capacidad del servidor para presentar por
software no determina la escala adecuada del PC.
