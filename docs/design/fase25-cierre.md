# Fase 25 · cierre de las reservas V6 y V7

Se conserva el diseño v2. La base es 3b81ba6. La publicación remota sigue
pendiente de autorización del director.

- Investigar C3 y los dos C5 con el mismo GLB o escena, backend, cámara,
  entrada de shader y lectura de píxeles. Identificar el primer punto de
  divergencia. Conservar los límites de 1 nivel para C3 y de 2 para la
  costura de C5, incluida la mejora con la banda en el control roto.
- En el juego de prueba, contrastar el consumo de audio con la cadencia real
  del render. Conservar la profundidad de ocho bloques, el umbral de 15 %
  y el control sin alimentación. Verificar la salida sin dispositivo físico.
- Medir en serie el recorrido del valle sin GPU con control de suelo y
  perfilado. Preservar la traza física, siete hitos y transporte. Objetivo
  de mediana de p99 por debajo de 1,5 ms en la máquina de referencia.
- Separar adaptadores de software de GPU físicas. Ofrecer al director una
  verificación local reproducible para los 6 ms de CPU y 60 FPS, con
  informe de adaptador, tiempos, dispersión y fallos, sin acceso remoto.
- Panel antes de implementar, refutación de hallazgos, pruebas de regresión
  y CI local. Registrar medidas y deuda antes del commit local.

## Panel previo

Tres jueces, sin cambios de código en disco. Térmico sin controlar. Los
controles funcionales no se usaron para deducir diferencias de tiempo.

1. En ocho filas del suelo la inversa de la w del fragmento seleccionó
   siempre la cascada cero. En la fila 120 se leía 20,84375 y su inversa
   0,0479431. Al reproyectar la posición resultaron 0,241 niveles en sano,
   18,731 con defecto y 3,212 con mezcla.
2. Reproyectar y, de forma independiente, interpolar la w del vértice
   redujeron la diferencia de C3 de 20.056 componentes a cero en el
   servidor. El panel recomienda la interpolación conservando el contrato
   de la función de clúster para los dos modos de iluminación.
3. A trece consumos por dibujo, el productor perdió 300 de 780 bloques en
   dos repeticiones y en una réplica independiente. Cebar dos veces sin
   consumo produjo diez mezclas para ocho espacios. Asignar un productor
   único ajeno al dibujo, con trabajo limitado a huecos disponibles, parada
   verificable y errores visibles. Mantener al consumidor libre de mezcla.

Se aceptan las tres correcciones. El perfil inicial contó 7.605 búsquedas
de candidatos y 586 conversiones de matriz por recorrido. Contrastar una
caché de celdas acotada, inversas por cambio de pose y traslaciones sin
construir matrices contra la traza de la base, antes de decidir su uso.
