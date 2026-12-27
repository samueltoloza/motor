# Fase 37c · Recuperar la comprobación sin GIL

Corrección del CI de la fase 37b conforme al [ADR-0001](../adr/ADR-0001-runtime.md).
La ruta portable del proyecto continúa usando CPython 3.14 estándar.

## Diagnóstico

El iniciador de `.venv-t` devuelve código 1. Su pyvenv.cfg apunta a un
perfil de otra máquina con CPython 3.14.3t. Además, contiene wgpu 0.32.0
cuando el proyecto exige la serie 0.31. El servidor dispone de 3.14.5
estándar. uv ofrece 3.14.11t y se confirmó que inicia sin GIL.

## Diseño y criterios de salida

- Conservar una copia local del entorno anterior. Aprovisionar uno aislado
  con uv, el intérprete 3.14t admitido por el proyecto y las versiones
  de NumPy, GLFW y wgpu fijadas por uv.lock. No modificar el entorno base
  ni el registro de Windows. La preparación es explícita y el CI local
  se sigue pudiendo ejecutar sin instalar una segunda distribución.
- Exigir CPython 3.14.5 o posterior de la serie 3.14, compilación sin GIL
  y GIL inactivo al iniciar, al cargar cada dependencia, dentro de un
  frame y al terminar. No forzar su desactivación. Evitar éxitos falsos
  con optimizaciones de Python, rutas externas o un bucle sin frames.
- Probar el rechazo con Python estándar, versión no admitida y GIL activo.
  Distinguir la omisión de un éxito. Mantener el carácter informativo
  del resultado en CI y verificar de manera independiente la salida
  real local y remota. Ejecutar el CI completo con la base normativa.
- Alcance de compatibilidad del ADR. No certificar rendimiento, seguridad
  entre hilos ni todas las extensiones nativas del motor.
