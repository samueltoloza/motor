# ADR-0002 — Política de frontera nativa de tres niveles

**Estado:** Propuesto · **Fecha:** 2026-07-25

## Contexto

La regla fundacional del proyecto dice: «Solo se permitirá integrar módulos en C, C++ o Rust cuando un perfilador demuestre objetivamente que Python representa un cuello de botella». Tomada literalmente es incoherente: CPython mismo es C; `math`, `array`, `ssl` son C; y **no existe** forma de hablar con una GPU, crear una ventana Win32 o tocar un dispositivo de audio desde Python puro — son precondiciones, no optimizaciones, y un perfilador jamás podrá «justificarlas». Los cuatro informes de la investigación de Fase 0 convergieron independientemente en la misma resolución.

## Decisión

La regla protege la **autoría**, no el FFI. Se formaliza en tres niveles (texto normativo en Constitución §2):

- **Nivel A — Frontera de plataforma** (wgpu-py, glfw, backend de audio): permitida sin perfilador; lista blanca **cerrada** — ampliarla exige enmienda constitucional; cada entrada aislada tras una interfaz propia del motor.
- **Nivel B — numpy como lenguaje de datos:** permitido solo vectorizado por lotes; prohibido elemento-a-elemento en hot paths.
- **Nivel C — nativo first-party (C/C++/Rust propio, Cython, mypyc, numba):** prohibido por defecto; se admite únicamente con perfilado sobre presupuesto de frame real que demuestre que ni rediseño algorítmico, ni vectorización, ni GPU compute resuelven, y con fallback Python puro mantenido como referencia y test. **Cython/mypyc son Nivel C** (generan código nativo propio) y constituyen el primer escalón de escalada antes que C/Rust — esta formulación única zanja la contradicción detectada entre informes en la revisión adversarial.

## Justificación

- El coste que la regla original evita (toolchain nativa, builds por plataforma, ABI, debugging en dos lenguajes, pérdida de introspección/hot-reload) lo pagan los **mantenedores** de las bibliotecas del Nivel A, no este proyecto. La distinción operativa correcta es quién escribe y mantiene el código nativo.
- numpy no adelanta la decisión que la regla protege: si el perfilador exige un día un módulo nativo propio, el buffer protocol permite migrar columnas a Rust sin copiar. Y la regla anti-escalar del Nivel B no es solo pureza: numpy elemento-a-elemento es *más lento* que Python puro (overhead de dispatch por llamada), así que la norma obliga además al diseño SoA por lotes que el ECS necesita.
- Criterios de admisión al Nivel A (todos obligatorios): frontera hardware/OS o primitiva de datos estándar; wheels binarios oficiales para Windows (no se compila nada localmente); suelta el GIL en operaciones largas o documenta thread-safety; sustituible tras interfaz del motor.
- Precedente histórico: pyglet demuestra que bindings de plataforma vía FFI no requieren módulos nativos propios; Panda3D/Harfang demuestran que «núcleo C++ con bindings» es otro proyecto distinto — el que este proyecto explícitamente no es.

## Alternativas descartadas

- **Purismo total (solo stdlib):** inviable — sin ventana, sin GPU, sin memoria columnar real. Órdenes de magnitud por debajo de cualquier objetivo.
- **Barra libre de dependencias nativas:** destruye la tesis del proyecto (motor-pegamento sin identidad) y multiplica la superficie de fallo en hot-reload y futura migración free-threaded.
- **Regla única «solo con perfilador» aplicada también a wgpu/numpy:** circular — no hay nada que perfilar sin ellas.

## Riesgos y mitigaciones

- **Deriva de la lista blanca** («si numpy vale, scipy vale, numba vale…»): ampliación solo por enmienda constitucional con justificación escrita; numba/Cython explícitamente clasificados en Nivel C.
- **Nivel B degenerando en «numpy por todas partes»** con copias ocultas (toda operación no in-place asigna): disciplina de buffers preasignados y `out=`, auditada en revisión de código y benchmarks.
- **Nivel C como excusa para no optimizar el diseño Python** («ya lo haremos en Rust») o su inverso (purismo que retrasa años una necesidad legítima): el requisito de perfilado con presupuesto real + fallback puro corta ambos.
