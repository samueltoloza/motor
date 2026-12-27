# Fase 37c · Panel previo y refutación

Revisión del [diseño](fase37c-v1.md) con dos revisores y reproducción
independiente en Windows antes de implementar.

- Runtime. El revisor obtuvo código cero y el mensaje de éxito en
  CPython 3.14.5 estándar al pasar `-O`. Se confirmó con el script
  original. La secuencia de parada antes de `run` ejecutó cero frames
  y acabó en STOPPED. El cambio debe medir un frame efectivo y usar
  controles explícitos que sigan presentes con optimización.
- Aislamiento. Se confirmó en 3.14.11t que `-I` ignoró PYTHON_GIL=1.
  Al pasar explícitamente `-X gil=0` o `-X gil=1`, el resultado fue
  False y True respectivamente y la opción apareció en sys._xoptions.
  Verificar la compilación, el estado del GIL y la ausencia de imposición.
- Distribución. El revisor y la refutación contaron seis paquetes de
  Windows en el entorno anterior. Cinco coincidían con uv.lock y wgpu
  difería (0.32.0 frente a 0.31.1). El lock contiene los dos wheels
  cp314t de NumPy y cffi y los cuatro restantes aptos para Windows.
  Se aprueba un grupo mínimo independiente, sincronizado con el lock.
  La comprobación debe aislar las rutas del entorno principal.
