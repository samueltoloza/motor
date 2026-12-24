# Fase 25 — Valle del Arco

Propuesta para el panel. Alcance de motor y primer consumidor jugable original en
`games/plataformas`. La fase termina en **commit local** por instrucción del director.

## Arquitectura

90. Escena con dos representaciones. Cada pareja estática tiene un identificador,
   un nodo visual y un nodo de colisión en el mismo GLB, con rol explícito en
   `extras.motor`. Adornos sólo visuales declarados. Validar parejas, roles,
   transformadas y fuentes antes de crear la rejilla. El nivel antiguo conserva
   R5. El nuevo usa el importador de nodos, sin fusionar el fichero entero.
   Plataforma móvil local, una única transformada por tick para dibujo y física.
91. Tipo de superficie por triángulo de colisión, independiente del material
   visual y de la clase por normal. Conservar tras descartar degenerados.
   El apoyo publica fuente, triángulo y tipo. En el camino escalar el tipo
   determina rozamiento y pendiente. El juego interpreta daño e impulso.
   Los valores por defecto conservan el comportamiento anterior.
92. Composición jerárquica por grupos reutilizables con transformaciones locales,
   horneada al exportar. Motor L2, sin ventana ni dependencia de render.
93. Rejilla de terreno por alturas y trazado paramétrico de camino. El valle
   genera el cauce, lomas y bosque con semilla. Puente, torres, escaleras,
   arcos, paso cubierto y patio se componen con sólidos.
94. Compilación reproducible, validación de entradas y del GLB recargado,
   PNG de inspección CPU. La topología cerrada se exige por sólido declarado,
   nunca a un terreno abierto. Documentar contrato en ADR.
95. Ruta automática sin GPU y modo de ventana interactivo sobre la misma
   simulación de cápsula, cámara y plataforma. Recorrido por el puente y el
   interior hasta la meta. Conservar la demo anterior y sus pruebas.

## Criterios y controles negativos

- V1. Recocinado idéntico en dos procesos, semilla reproducible, roles válidos.
  Eliminar una pareja, desplazarla, repetir su ID o romper un sólido debe fallar.
- V2. Triángulos de colisión ≤20 % del total visual del valle. Cambiar sólo
  detalle visual debe preservar colisión, candidatos sobre la ruta y resultado.
  Medir p95 de candidatos y comparar con malla unificada.
- V3. Misma rampa, distinto deslizamiento y pendiente admisible. Permutar tipos
  cambia la respuesta. Probar degenerados y fuentes móviles sin perder la clase.
- V4. La cápsula llega a la meta pasando hitos en orden, sin teletransporte ni
  vencimiento de etapas. Medir desplazamiento y transporte del motor. Retirar el
  puente impide llegar. Verificar ausencia de plataforma fantasma.
- V5. PNG válido desde el GLB de producto. Comprobar en ventana el movimiento y
  render de los dos tipos de nodo y control manual.
- V6. Medir en serie, sin GPU, p99 del bucle real, dispersión, suelo intercalado,
  estado térmico y perfil. Contrastar gameplay con 1,5 ms y Python con 6 ms de
  §4, documentando alcance y sin introducir puertas de tiempo absoluto en CI.
- V7. Ruff, pytest, smoke, CI hardware y arbitraje de los cuatro incidentes de
  F24. Registrar limitaciones de plataforma. Revisión con reproductores y
  refutación independiente antes de cerrar.

Fuera de alcance generalizar CSG, crear un editor, cambiar el importador
genérico de materiales o migrar el juego antiguo al lazo de Engine.
