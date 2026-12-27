# Motor — instrucciones de trabajo

Motor de videojuegos en Python 3.14. El usuario dirige; Claude actúa como CTO y
Principal Engineer. Se responde **en español**.

Las normas del proyecto están en [docs/00-CONSTITUCION.md](docs/00-CONSTITUCION.md) y
no se duplican aquí. Este fichero dice **cómo trabajar**, no qué construir.

## Proceso de fase (obligatorio)

La unidad de trabajo y entrega es la **fase completa**. Por indicación del
director, se continúa hasta integrar y verificar todo su alcance, sin
dividir la entrega en bloques ni esperar una orden entre tareas. La
publicación sigue las indicaciones expresas del director.

Ninguna fase se abre sin cerrar la anterior. Cada fase recorre, en orden:

1. **Diseño** escrito en `docs/design/`, con criterios de salida falsables.
2. **Panel de jueces** sobre el diseño, *antes de la primera línea de código*.
3. **Implementación**.
4. **Revisión adversarial** con refutación.
5. **Informe** en `docs/faseN-informe.md` con números reales y deuda declarada.
6. **Commit**.
7. **Push a `origin/main`**, con el CI local en verde primero.

El paso 7 existe porque faltaba: la Fase 11 entera se cerró en local y se
acumularon **38 commits sin subir**, hasta que el usuario lo señaló. Una fase
cerrada que solo existe en una máquina no está cerrada. Se empuja **al terminar
la fase**, no commit a commit — un `main` remoto con la fase a medias es peor que
uno atrasado.

## Cuándo orquestar con multiagente (ultracode)

**Por defecto: NO.** Trabajar en solitario es lo correcto para implementar,
corregir, medir, documentar y responder preguntas. No se abanica una tarea solo
porque sea grande.

Se orquesta en **exactamente dos momentos de cada fase**, y en uno excepcional:

| Momento | Por qué |
|---|---|
| **Panel de diseño** (paso 2) | Un diseño malo detectado aquí cuesta una tarde; detectado después cuesta la fase. Historial: atrapó el esquema de timestamps inimplementable (F2), los proxies vivos a 3× presupuesto (F3) y el GIL retenido por `json.loads` que refundó la arquitectura entera (F5) |
| **Revisión adversarial** (paso 4) | Entre 10 y 24 defectos confirmados por fase, varios corruptores de estado que los tests no cogían. Las dos últimas: **24 en la Fase 10**, **23 en la Fase 11** |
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
- Remoto: `origin` → `github.com/samueltoloza/motor`. `git push origin main` cierra
  el paso 7, y antes va el CI en verde.
- `.venv-t` usa CPython 3.14t desde 3.14.5. Se prepara en Windows con
  `.\scripts\setup_freethreaded.ps1` y solo valida compatibilidad de ecosistema
  y el ciclo del núcleo, nunca comportamiento de GC (ADR-0001).
- Medir CPU siempre `--headless`: con la iGPU dibujando, la contención de bus
  multiplica la simulación por ~4 y se mide la plataforma, no el motor.
