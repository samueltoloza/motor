# Fase 35 · Plataforma y autoría

## Diseño previo

- Elegir arcomotor-engine para distribución, manteniendo engine y games
  como importaciones. Construir wheel portable sin bibliotecas del servidor,
  instalarlo en limpio y ejecutar desde fuera del repositorio. No se publica
  en PyPI. Verificar build, tests y RHI en Windows, Linux con Mesa y macOS
  mediante CI. Publicar resultados distinguiendo las plataformas ejecutadas.
- Cargar escenas como registros de longitud acotada, con cabecera y tamaño
  comprobados antes de reservar. El lector secuencial opera con presupuesto
  de bytes por llamada. El consumidor decide qué zonas mantener. Probar una
  escena mayor que la memoria disponible en un proceso restringido, más
  truncado, cabeceras inválidas y cierre.
- Adaptador SecureLink sobre UdpLink y LocalLink. El transporte público
  preexistente permanece compatible para simulaciones. La ruta cifrada
  autentica cada datagrama antes de entregar a Server o Client, con
  ChaCha20-Poly1305 de cryptography, claves independientes por sentido
  derivadas con HKDF, nonce y ventana antirrepetición. Clave aleatoria
  de 32 bytes nueva por pareja y sesión, provisionada fuera de banda.
  Cookie HMAC con secreto del servidor, origen y época antes de la sesión.
  El reto no reserva estado de partida y caduca. No hay negociación a texto
  claro ni se distribuyen secretos. Enmienda de la lista de dependencias
  para la primitiva estándar detrás del adaptador.
- Editor de niveles con Ui, primitivas de Solid y vista de la escena.
  Guardar, reabrir, seleccionar y modificar. Grafo visual con nodos,
  conexiones y ejecución determinista de un repertorio cerrado de acciones
  sobre la escena. Validar referencias y ciclos antes de aplicar, sin eval.
  Mismo flujo automatizable sin pantalla y demostración interactiva.

## Criterios falsables

Instalación limpia con smoke fuera del árbol. 256 MiB de datos reales con
proceso por debajo de 128 MiB o restricción equivalente medida. Prueba de ida
y vuelta cifrada sobre UDP local, rechazo de datos sin autenticación y de
cookies caducadas o de otro origen, manejo de duplicados y primer saludo
sin sesión abierta. Crear dos objetos y una secuencia de acciones, reabrir,
ejecutar y comparar geometría y previsualización. CI local completo y
comprobaciones de wheel, pruebas y RHI en la matriz de plataformas.
