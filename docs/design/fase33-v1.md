# Fase 33 · PNG y colisión

## Diseño previo

Extensión CPython opcional en C con METH_FASTCALL. El flujo de PNG
descomprimido es bytes inmutable. Se validan longitudes y productos antes
de reservar la salida. El desfiltrado se ejecuta sin GIL y sin funciones de
Python dentro del bucle. Mantener disponible la implementación de referencia
y comparar los cinco filtros y los cuatro anchos de píxel. Conservar los
errores públicos. C reutiliza la cadena de compilación y ABI del proyecto.
No hay dependencia de ctypes ni se toca el driver gráfico.

Agrupar las plataformas de DynamicWorld por identidad de rejilla al añadirlas.
Transformar cuerpos a local en lotes acotados, consultar cada rejilla una
vez por lote y devolver los contactos con la instancia y el índice originales.
La ruta individual actual es el oráculo. Evaluar C para esta preparación
frente a las operaciones compiladas de NumPy. Ofrecer como opción hornear
una transformación afín fija en la geometría de una instancia manteniendo
rígido su movimiento posterior. No permitir escalas singulares.

Medir el camino escalar dinámico existente, barrido de la cámara y
herramientas de geometría respecto de la demanda real. La admisión de otro
kernel C o Rust requiere coste relevante y ganancia demostrable sobre la
ruta existente, conservación del fallback y precisión. No ampliar el alcance
a física de deformación ni a cambios de RHI.

## Salida falsable

- Recarga desde archivo 2048² Paeth RGBA en menos de un segundo. Comparativa
  pareada con control nulo y verificación de bytes, filtros inválidos y
  truncados. Probar importación sin extensión.
- 64 plataformas compartidas consultan la rejilla en un solo lote ordinario.
  Paridad de identificadores, soporte y transporte, tolerancia float32 en
  coordenadas. Una malla afín horneada conserva normales y contactos.
- Evaluación por frente, banco reproducible headless, revisión y CI con hardware.
