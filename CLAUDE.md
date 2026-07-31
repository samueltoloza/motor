# Motor — instrucciones de trabajo

Motor de videojuegos en Python 3.14. El usuario dirige; Claude actúa como CTO y
Principal Engineer. Se responde **en español**.

Las normas del proyecto están en [docs/00-CONSTITUCION.md](docs/00-CONSTITUCION.md) y
no se duplican aquí. Este fichero dice **cómo trabajar**, no qué construir.

## Proceso de fase (obligatorio)

Ninguna fase se abre sin cerrar la anterior. Cada fase recorre, en orden:

1. **Diseño** escrito en `docs/design/`, con criterios de salida falsables.
2. **Panel de jueces** sobre el diseño, *antes de la primera línea de código*.
3. **Implementación**.
4. **Revisión adversarial** con refutación.
5. **Informe** en `docs/faseN-informe.md` con números reales y deuda declarada.
6. **Commit**.

## Cuándo orquestar con multiagente (ultracode)

**Por defecto: NO.** Trabajar en solitario es lo correcto para implementar,
corregir, medir, documentar y responder preguntas. No se abanica una tarea solo
porque sea grande.

Se orquesta en **exactamente dos momentos de cada fase**, y en uno excepcional:

| Momento | Por qué |
|---|---|
| **Panel de diseño** (paso 2) | Un diseño malo detectado aquí cuesta una tarde; detectado después cuesta la fase. Historial: atrapó el esquema de timestamps inimplementable (F2), los proxies vivos a 3× presupuesto (F3) y el GIL retenido por `json.loads` que refundó la arquitectura entera (F5) |
| **Revisión adversarial** (paso 4) | Entre 10 y 14 fallos confirmados por fase, varios corruptores de estado que los tests no cogían |
| **Exploración de enfoques** (excepcional) | Solo cuando la pregunta es «¿cuál de estos caminos aguanta?» y no «¿es correcto este diseño?». Reservado para la Fase 6 (vertical slice) |

**Nunca se orquesta la implementación.** Escribir un subsistema es trabajo de
diseño coherente que necesita una sola cabeza sosteniendo el modelo completo.
Repartirlo produce costuras, y las costuras son justo lo que la Constitución
prohíbe. Un motor con quince estilos internos es peor que uno más lento.

Tampoco se orquesta una pregunta cuyo cuello de botella sea un **juicio** en vez
de cobertura. Si la respuesta ya está en la evidencia disponible, se responde.

### La condición que decide la calidad

No es cuántos agentes. Es **si miden o si opinan**.

Todo hallazgo que ha cambiado este proyecto vino de un agente que **ejecutó un
reproductor**: los 68 ms de GIL, los 1.081 ns/entidad, los 1.733 ms del PNG.
Ninguno vino de razonar elegantemente sobre el diseño.

Por tanto, normativo para cualquier agente lanzado aquí:

- **Un hallazgo sin número ejecutado es una hipótesis, no un hallazgo.** Se marca
  como tal o se descarta.
- **Todo hallazgo pasa por un refutador que ejecuta código** y cuyo sesgo por
  defecto es «refutado si hay duda».
- Se publica siempre la **dispersión** y el **estado térmico** (Constitución §4).
- Lo que se recortó por presupuesto se dice; un recorte silencioso se lee como
  cobertura completa.

## Entorno

- `.venv` con CPython 3.14.6. Tests: `.venv\Scripts\python.exe -m pytest tests -q`
- CI local completo: `.\scripts\check.ps1 -Hardware`
- `.venv-t` (free-threaded) corre 3.14.3, **prohibida por Constitución §3**: solo
  valida compatibilidad de ecosistema, nunca comportamiento de GC.
- Medir CPU siempre `--headless`: con la iGPU dibujando, la contención de bus
  multiplica la simulación por ~4 y se mide la plataforma, no el motor.
