# Fase 35 · Revisión adversarial

Contrasté los casos del panel con el código en ejecución y añadí regresiones.

- El iterador de zonas reutilizaba un bytearray y al añadir un tercer
  byte se producía BufferError. El escritor retenía una vista al pedir el
  siguiente elemento. Ahora libera la vista por registro. Leí las dos zonas
  de dos y tres bytes respectivamente.
- Con latencia de dos ticks y envío en 50, el enlace compartido entregaba
  en 55 en lugar de 56. Un extremo podía ejecutar el receptor del otro con
  el reloj atrasado. El transporte expone el tick de bombeo y se verificó
  la entrega en 56. En el panel, tres clientes con 200 entidades, con y sin
  reordenación y latencias 0 y 2, produjeron 12 primeras réplicas exactas.
- La prueba de duplicados trataba de inspeccionar una cola ya vacía
  durante el bombeo. Ahora registra el datagrama en el envío, comprueba
  entrega y rechazo de la repetición y vuelve a enviar al renovar.
- Reproduje la conversión de 12345,6789 en 12345,7 al aceptar un campo
  intacto. La representación de ida y vuelta conserva el valor y se amplió
  la longitud del campo. Se comprueba el rango antes de convertir enteros
  enormes y se exige versión entera.
- Con extensión .glb el guardado del editor terminaba sustituido por los
  cuatro bytes iniciales glTF y el resto del binario. El editor exige .json.
  Abrir una escena sin objetos dejaba el documento vacío y fallaba la
  compilación. Se valida antes de sustituir el documento. La ejecución sin
  ventana conserva el JSON existente.
- Faltaba excluir dylib en construcciones desde macOS. Añadí la exclusión
  al wheel, contexto de Docker y control de versiones. En Windows verifiqué
  el inventario de la instalación sin binarios locales del motor.
- El primer CI detectó los argumentos heredados de dimensiones en el
  editor. Widget.create y TextOverlayFeature.for_surface permiten
  construir ambos desde la API inglesa. Se expusieron también clear y
  margin. Pasaron 183 pruebas dirigidas, incluidas todas las de idioma,
  sin modificar su lista de excepciones.
