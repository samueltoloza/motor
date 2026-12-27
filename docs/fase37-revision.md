# Fase 37 · Revisión adversarial

Los tres revisores aportaron casos funcionales. Contrasté los fallos
antes de hacer cambios y añadí regresiones a [las pruebas](../tests/test_phase37.py).

## Geometría y dinámica

- Una línea de diez celdas de 0,1 m solo conectaba seis desde la primera.
  Ahora se calculan los índices enteros antes de escalar y trasladar.
  Diez destinos alcanzables. Se incluye el borde de exactamente 45 grados y
  se materializan las exclusiones una sola vez incluso si son un iterador.
- Caja libre de masa 2 y dimensiones 4, 2, 1. En 600 pasos a 60 Hz la
  energía de rotación inicial 41,083333 pasaba a 110,949665 aunque el
  momento angular se conservara. El punto medio implícito dejó un error
  inferior a 4 × 10⁻¹² en la reproducción.
- Una esfera con velocidades X y Z de 10 m/s terminaba con 10 y 9,89032.
  La saturación por eje consumía todo el impulso tangencial en uno solo.
  Al limitar el vector completo, ambos quedan en 9,922445 en Python y C.
- El pivote entre plano y esfera coexistía con el contacto que intentaba
  separarlos. A los diez pasos el error era 0,09835 m. Se aplica la misma
  exclusión de pares enlazados que entre sólidos. También se eliminan
  puntos idénticos del polígono de contacto.

## Datos, audio y scripts

- Un bucle completo de 512 frames conservaba el cursor en 512. Ahora
  retorna a cero. Voice.seek reactiva una voz terminada. Se documenta la
  reutilización de la memoria. Las pruebas cotejan ambas codificaciones
  con lecturas completas, saltos y bucles, de 512 a 140.001 frames.
- La selección de plural distinguía Decimal("1.0") de 1 aunque la salida
  perdía el cero visible. Se conserva la escala decimal. La precisión
  local evita InvalidOperation para 10 elevado a 30 y para 1e32.
- Lua devolvía solo el primer valor de una pareja y aceptaba argumentos
  de más. Se valida la firma antes de llamar y la cardinalidad de retorno.
  Las pruebas cubren un módulo con estado por instancia, formatos Lua,
  WAT y WASM binario, límites de memoria e instrucciones, cierre y errores.

La prueba de rutas se corrigió al comprobar que bloquear dos caras
permitía todavía otro rodeo. Se exige que la ruta alternativa evite
esas caras y que cerrar las dos últimas filas impida cruzar.
