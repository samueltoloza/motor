# ADR-0019 · Distribución, escenas, red y editor

Decisión de la fase 35.

## Distribución

La distribución se llama `arcomotor-engine`. El nombre distingue el paquete
del driver `motor` de MongoDB. El índice devolvió 404 para el nombre al hacer
la consulta. Eso no lo reserva. Las importaciones existentes se conservan.
El wheel portable excluye extensiones locales y empaqueta los dos módulos
de apoyo que importan los juegos. Los aceleradores siguen siendo opcionales
en el árbol de desarrollo. La distribución no se ha enviado a ningún índice.

## Fronteras

- `Window.present_info` prepara los identificadores nativos en L0 para
  Win32, Cocoa y X11 o Wayland. La selección de plataforma se queda allí.
- `write_scene` publica un archivo temporal mediante sustitución. La firma
  es ARCOZON1, seguida de pares longitud uint32 little endian y bytes.
  Una longitud cero termina el archivo. La zona debe medir entre un byte y
  32 MiB. `SceneStream.advance` cobra también cabeceras al presupuesto y
  conserva la zona parcial. El callback recibe bytes independientes. La
  copia final y la capacidad extra del bytearray cuentan en la RAM.
- Un documento de nivel es JSON de versión 1 con objetos y nodos.
  Se valida el grafo completo, incluso las ramas no alcanzables desde
  cero. El intérprete trabaja sobre una copia y publica los cambios al
  terminar. No ejecuta código del documento. Solid y compile_level producen
  la geometría del motor, reutilizada por LevelFeature en la ventana.

## Transporte

`SecureLink` es opcional y envuelve un enlace por extremo. El servidor
recibe un mapa de orígenes conocidos a claves de sesión individuales.
El cliente conoce dirección y clave del servidor. Crear la clave de 32 bytes
con `SecureLink.new_key()` y compartirla por un canal autenticado y
confidencial separado. Generar otra clave al reiniciar cualquiera de los
extremos. No guardar secretos en el repositorio. Ninguna ruta cifra por
defecto las aplicaciones existentes.

La enmienda a [la Constitución](../00-CONSTITUCION.md) admite la dependencia
`cryptography` tras el adaptador. Se utiliza
[HKDF](https://cryptography.io/en/latest/hazmat/primitives/key-derivation-functions/)
para separar ambas direcciones y la clave de autenticación del reto.
[ChaCha20-Poly1305](https://cryptography.io/en/latest/hazmat/primitives/aead/)
usa un contador como nonce de 12 bytes por dirección. El adaptador exige
renovar la sesión al llegar a 2^32 envíos. La cabecera autenticada incluye
tipo, contador, nonce y cookie. La ventana de recepción abarca 128 números.
El máximo de 1.200 bytes de protocolo se convierte en 1.260 bytes de
carga UDP. El despliegue debe contemplar el tamaño de ruta.

El servidor usa [HMAC de la biblioteca estándar](https://docs.python.org/3/library/hmac.html)
sobre época y origen con un secreto local. Acepta la época actual y la
anterior de 30 s. El cliente renueva a los 20 s. La petición y la respuesta
miden 60 bytes cada una. La cookie no requiere guardar un reto por origen.
Los pares aprovisionados sí ocupan memoria. Solo después de validar
la ruta y el datagrama se invoca al receptor de la aplicación. Durante el
reto se conservan hasta 32 mensajes salientes del cliente. Un desborde
descarta el más antiguo e incrementa `rejected`. UDP sigue siendo un
transporte con pérdidas. Para volver a pedir un reto perdido se necesita
otro envío.

Esto cubre el canal configurado entre pares conocidos. Quedan fuera el
intercambio inicial de claves, identidad de cuentas, descubrimiento,
rotación automática y migración de direcciones. Sin auditoría externa.
