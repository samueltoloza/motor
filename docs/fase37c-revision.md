# Fase 37c · Revisión adversarial

Se ensayó el código con optimización y con rutas externas.
Los dos revisores probaron el intérprete y el aislamiento por separado.

- El primer revisor contó un frame real sin GIL con `-I -O`. La refutación
  ejecutó el script desde CPython estándar optimizado y obtuvo código 1.
  El binario 3.14.11t también devolvió 1 con `-X gil=1`, con `-X gil=0`
  y con PYTHON_GIL=0 sin aislamiento. Con `-I`, tanto con optimización
  como sin ella, devolvió 0 incluso exponiendo el entorno estándar a
  través de PYTHONPATH.
- Se simularon reactivaciones una por una al arrancar, al cargar GLFW,
  NumPy, wgpu y el núcleo, dentro del frame y al cerrar. Siete rechazos
  de siete. La ejecución con cero y con dos frames falló en ambos casos.
- El segundo revisor confirmó seis versiones compatibles con el lock.
  Detectó que el intérprete base sin paquetes, con PYTHONPATH apuntando
  a los de otro entorno, podía pasar la ejecución manual sin `-I`.
  Se reprodujo el código 0 y se corrigió comprobando la ubicación de los
  módulos. La misma invocación devolvió 1 al detectar GLFW externo.
  El entorno correcto siguió funcionando con y sin `-I`.
- Al preparar por segunda vez en modo sin red, uv comprobó los seis
  paquetes sin reinstalarlos. Con UV_PROJECT_ENVIRONMENT apuntando a
  `.venv`, se restauró su valor al salir y el pyvenv.cfg de la base
  conservó su huella. También se comprobó la restauración al fallar.

Las [pruebas de regresión](../tests/test_freethreaded.py) se pueden
ejecutar desde el entorno estándar. El CI local y el trabajo independiente
de Windows ejercitan el intérprete real. La comprobación sigue siendo
informativa según el [ADR-0001](adr/ADR-0001-runtime.md).
