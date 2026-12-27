# Fase 29 · Panel de diseño y refutación previa

Tres revisores probaron la [propuesta](fase29-v1.md) con la versión
`0c0382f`. Se repitieron los casos en CPU antes de implementar.
Se midió corrección, sin cronometrajes.

## Encuadre y registro

El primer control fue sustituir el aspecto físico por el de la textura.
En el salto junto a la pared cambiaron 52 de 88 ternas sin recortar la
esfera de la cabeza. Al repetirlo, 801 × 603 al 25 % dio 200 × 151
y una distorsión de escala del 0,29104 %. A 641 × 359 dio el 0,43524 %.
Comparar las tres matrices con la referencia a tamaño físico.

El redondeo de mitades al par, incluso con mínimo uno, discrepa en
9.012 de 622.592 combinaciones de eje de 1 a 8192 y porcentaje de
25 a 100. Usar aritmética entera. Al 50 %, 801 × 603 y 802 × 604
dan 401 × 302. Mantener las texturas y actualizar la proyección.
Una secuencia de siete ciclos con una suspensión contiene seis dibujos,
cuatro cambios físicos y dos de tamaño interno. Registrar ambos.

## Ampliación

El patrón de 161 × 94 con columnas y filas alternas y bordes distintos
se amplió a 321 × 187. La referencia en luz lineal dio RGB (0, 188, 152)
en el centro. En niveles de byte se repitieron errores cuadráticos
medios con raíz de 44,391 al mezclar canales codificados, 78,465 al
invertir la imagen, 9,015 al repetir bordes y 70,449 al intercambiar
rojo y azul. Se probará la textura real del mismo dibujo y una referencia
por centros de texel con bordes limitados. El panel observó diferencias
máximas de hasta cinco niveles al cuantizar los pesos a 1/256.
Distinguir el orden de canales del destino interno y la captura RGBA.

## Recursos

Tras forzar una excepción de creación del grupo de enlace, el motor
declaró una fuente de 401 píxeles y dibujó la de 320. Preparar la fuente
nueva con su propio enlace antes de cambiar el tamaño físico. Reutilizar
el programa y el muestreador. El destino anterior solo se retira tras
aceptar la sustitución. Verificar también la recuperación de un error
al preparar la superficie.

Con el dispositivo simulado, la primera solicitud de la vista de
dibujo elevó las creaciones nativas de vistas de dos a tres en color
y de una a dos en profundidad. El contador de recursos del frame no
observó estas vistas. Reutilizar la vista completa cuando la textura
tiene un único nivel y capa. Conservar la selección de subrecursos
en texturas con varios niveles o capas.

## Medición

Usar dos superficies preparadas sobre la misma ventana, una única
postura y terminación observable con una lectura de cuatro bytes del
mismo buffer fuera del juego. Separar esa prueba del recorrido normal
sin lecturas. Identificar la ampliación por su etiqueta si hay marcas
temporales y publicar la cobertura real.
