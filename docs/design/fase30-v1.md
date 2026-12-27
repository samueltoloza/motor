# Fase 30 · Ciclo de ejecución y presentación en el núcleo

Base local `133ec15`. La [deuda 60](../03-ESTADO-DEL-MOTOR.md) señala
que la demostración de plataformas conduce un bucle propio. La fase
anterior dejó en el juego una política de resolución y sustitución
de texturas que otros consumidores de `Engine` necesitan. El motor
crea profundidad en construcción y de nuevo en arranque. La captura
puede sobrevivir a un paso sin superficie.

## Propuesta al panel

Hacer que `Engine` conduzca una aplicación de duración acotada o
continua. Exponer una actualización opcional con entrada ya consolidada,
antes de los sistemas y de la extracción, y una observación tras cada
paso completado. Permitir un intervalo de simulación constante por
iteración para reproducciones deterministas. Mantener el reloj de pared
para la telemetría y contar el límite de iteraciones desde el inicio
de la ejecución, aunque el reloj se haya restaurado. Conservar
`step`, arranque manual, modo sin ventana, plugins y configuración de GC.

Extraer la gestión de superficie de la fase 29 a la capa de render.
Ofrecer escala de escena en `Engine`, 100 por defecto, profundidad y
color acordes, ampliación antes de las demás operaciones POST y
resolución física en la captura. Conservar el flujo HDR y sus consumidores
de textura a escala completa. Rechazar explícitamente combinaciones
incompatibles antes de abrir recursos. Resolver solo el último tamaño
físico antes de dibujar, suspender con área nula, reutilizar al restaurar
y liberar recursos sustituidos y al cerrar, incluidos fallos de arranque.

Publicar un diagnóstico de cada paso que permita distinguir simulación,
dibujo, superficie suspendida y ejecución sin ventana. Incluir tamaños,
pases, lecturas y creaciones de la RHI. Invalidar los datos de un frame
anterior y hacer que las capturas sean de un solo intento. Conservar el
contrato de secuencia declarada y ejecutada y los tiempos por fase.
Evitar reconstruir las firmas de los pases en cada dibujo estable.

Usar `games.plataformas.__main__.correr` como consumidor de integración,
sin añadir mecánicas. Sus pasos, cámara, física y audio permanecen en
el juego. La política de encuadre del valle permanece en el juego.
El motor no importa ejemplos, juegos ni bancos.

## Criterios de salida

- N1. Probar cero, una y muchas iteraciones, reloj restaurado, parada,
  excepción, limpieza y orden entrada → actualización → sistemas →
  extracción → dibujo → observador. Ninguna iteración adicional.
  Comprobar con y sin ventana y con los modos DEV y PERF.
- N2. Demostrar por contadores la asignación única de profundidad en
  arranque, la reutilización a tamaño estable y la liberación tras
  sustitución o fallo. Probar 100 %, reducción a tamaño impar, HDR,
  ventana nula, recuperación y distintos tamaños de escena y de salida.
  Verificar pases, píxeles y ausencia de lecturas en dibujo ordinario.
- N3. Detectar capturas y estadísticas obsoletas con errores y huecos.
  Comprobar los diagnósticos y aportar una demostración de la API
  del motor independiente del juego.
- N4. Ejecutar el ejemplo de plataformas con el ciclo público del
  motor, en ventana y sin ella. Contrastar el resultado físico de
  1.200 pasos con la base, la identidad de malla y los observables de
  audio. La prueba de juego es una comprobación de integración.
- N5. Medir sin ventana y con parejas AB/BA, calentamiento, cinco
  rondas, p50, p99, incrementos, razones por ronda, dispersión,
  estado térmico y perfil separado. Investigar un incremento mediano
  mayor de 0,01 ms por paso. Comprobar aparte el dibujo real en el
  adaptador disponible y el recuento de recursos.

Una sola fase con panel previo, implementación, revisión adversarial,
refutación, decisión de arquitectura, informe, CI completo y commit
local. Identificadores nuevos en inglés, textos en español. ZIP de
fuentes verificado y sin publicación.
