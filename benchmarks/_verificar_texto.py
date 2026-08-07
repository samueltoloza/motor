"""Verificador del criterio A. **Vive fuera del motor a propósito.**

Entra un fotograma y una cadena; salen números. No importa el rasterizador, no
importa el atlas y no importa el shader: solo la tabla de métricas, que es el
otro camino. La Fase 8 pagó dos veces por instrumentos que compartían código con
lo verificado —el conversor píxel→r_s publicaba −0,0000 % *por construcción*— y
esta fase nace con esa sospecha encima.

Tres prescripciones que el panel tuvo que añadir y sin las cuales no discrimina:

1. **El referente es `pluma + centroide analítico`, no `pluma + avance/2`.** Con
   `avance/2`, sobre 12 cadenas del HUD a tres tamaños, **0 de 36 casos** llegan
   al 2× y en la mitad de las rondas el texto corrupto puntúa mejor.
2. **La tinta se asigna por la CAJA del glifo**, no por la banda del avance.
   Factor 8,8× en el suelo del nulo, y la diferencia entre cazar 5/12 y 12/12.
3. **La no-circularidad se demuestra inyectando un defecto**, no publicando un
   nulo bajo. Un nulo bajo lo tiene también el espejo.
"""

import numpy as np


def _luminancia(img: np.ndarray) -> np.ndarray:
    return img[:, :, :3].astype(np.float64).mean(axis=2)


def nivel_de_fondo(img: np.ndarray) -> float:
    """El nivel del panel, no un absoluto.

    El texto se compone CONTRA EL PANEL OPACO —la RHI no mezcla alfa— así que
    la tinta es lo que se separa del panel, no lo que supera un umbral fijo. Con
    un suelo absoluto de 8, el panel entero (que codifica a ~48/255 en sRGB)
    cuenta como tinta: las manchas conexas salen 1 y los centroides los domina
    el fondo. La mediana es robusta porque el panel ocupa la mayor parte.
    """
    return float(np.median(_luminancia(img)))


def umbral_de_forma(img: np.ndarray) -> float:
    """Umbral de A2: el punto medio entre el panel y la tinta plena.

    **A1 y A2 miden cosas distintas y por eso no comparten umbral.** A1 es un
    momento y quiere pesos blandos, asi que usa la banda muerta y conserva la
    informacion de subpixel. A2 es TOPOLOGIA, y la topologia de una forma de
    campo de distancias esta definida en cobertura 0,5: contar como tinta todo
    lo que supera el fondo mide el soporte del nucleo de antialiasing, que es un
    conjunto mas grande que la forma y une lo que la forma separa.

    El pico se toma como maximo y no como percentil: sobre un panel plano el
    render no tiene ruido, y un percentil alto sobre la imagen ENTERA devuelve el
    panel en cuanto el texto ocupa poca superficie --medido: a 16 px/em el p99,5
    de un fotograma de 640x200 daba 57,67, exactamente el nivel del panel--.
    """
    lum = _luminancia(img)
    base = nivel_de_fondo(img)
    return base + 0.5 * (float(lum.max()) - base)


def centroides_de_tinta(
    img: np.ndarray,
    texto: str,
    *,
    origen_px: tuple[float, float],
    px_em: float,
    avance_em: float,
    caja_em: tuple[float, float, float, float],
    tapa_em: float,
    suelo: float | None = None,
) -> np.ndarray:
    """Centroide de tinta de cada glifo con tinta, en píxeles.

    La tinta se recorta con la **caja del glifo** desplazada por la pluma. Las
    cajas de glifos contiguos no se solapan por construcción (0,655 em de caja
    contra 0,86 de avance), así que la asignación es exacta. El hueco de 0,205 em
    no es holgura de sobra: a 0,059 em, que era el valor original, los glifos se
    tocaban y A2 daba 5 manchas de 9 sobre un render CORRECTO.

    `suelo` resta la cuantización a 8 bits: sin banda muerta, y en cuanto la
    región medida no es simétrica, el fondo sesga el centroide 0,277 px.
    """
    lum = _luminancia(img)
    base = nivel_de_fondo(img) if suelo is None else suelo
    # Banda muerta de 4 niveles sobre el fondo: resta la cuantizacion a 8 bits.
    # Sin ella, y en cuanto la region medida no es simetrica, el fondo sesga el
    # centroide 0,277 px.
    tinta = np.clip(lum - base - 4.0, 0.0, None)
    alto, ancho = tinta.shape
    ox, oy = origen_px
    cx0, cy0, cw, ch = caja_em
    salida = []
    for i, c in enumerate(texto):
        if c == " ":
            continue
        x0 = ox + (i * avance_em + cx0) * px_em
        x1 = x0 + cw * px_em
        # `tapa_em` es la coordenada em de la fila superior del quad. No es
        # `caja[3]` ni `avance`: la celda esta desplazada `celda_y0` para no
        # recortar los trazos de la base, y la caja de tinta empieza por debajo
        # de la linea de base. Confundir cualquiera de las tres mete un sesgo
        # constante en em, que se reconoce porque CRECE con el cuerpo.
        y0 = oy + (tapa_em - (cy0 + ch)) * px_em
        y1 = oy + (tapa_em - cy0) * px_em
        a, b = int(np.floor(y0)), int(np.ceil(y1))
        d, e = int(np.floor(x0)), int(np.ceil(x1))
        a, b = max(a, 0), min(b, alto)
        d, e = max(d, 0), min(e, ancho)
        if b <= a or e <= d:
            continue
        w = tinta[a:b, d:e]
        total = w.sum()
        if total <= 0.0:
            salida.append((np.nan, np.nan))
            continue
        ys, xs = np.mgrid[a:b, d:e]
        salida.append((float((xs * w).sum() / total), float((ys * w).sum() / total)))
    return np.asarray(salida, dtype=np.float64).reshape(-1, 2)


def _a_lineal(v: np.ndarray) -> np.ndarray:
    """sRGB -> lineal. Transformada cerrada del estandar, no del motor.

    La cobertura hay que leerla en lineal: el destino es `..._SRGB` y el
    hardware codifica al escribir, asi que en bytes la mezcla panel/tinta no es
    proporcional a la cobertura. Sin esto la masa de tinta sale sesgada.
    """
    c = v / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def masas_de_tinta(
    img: np.ndarray,
    texto: str,
    *,
    origen_px: tuple[float, float],
    px_em: float,
    avance_em: float,
    caja_em: tuple[float, float, float, float],
    tapa_em: float,
) -> np.ndarray:
    """Area de tinta de cada glifo, en em cuadrados.

    Tercera clausula del criterio A, y existe porque las otras dos tienen un
    punto ciego MEDIDO: `0` y `O` se diferencian en una diagonal entera, sus
    centroides coinciden en (0,35, 0,35) por simetria y ambos son de una pieza,
    asi que A1 daba 1,00x y A2 9/9 con el glifo cambiado. Un criterio que no
    puede fallar no controla.
    """
    lin = _a_lineal(_luminancia(img))
    base = float(np.median(lin))
    pico = float(lin.max())
    cob = np.clip((lin - base) / max(pico - base, 1e-12), 0.0, 1.0)
    alto, ancho = cob.shape
    ox, oy = origen_px
    cx0, cy0, cw, ch = caja_em
    salida = []
    for i, c in enumerate(texto):
        if c == " ":
            continue
        x0 = ox + (i * avance_em + cx0) * px_em
        d, e = int(np.floor(x0)), int(np.ceil(x0 + cw * px_em))
        a = int(np.floor(oy + (tapa_em - (cy0 + ch)) * px_em))
        b = int(np.ceil(oy + (tapa_em - cy0) * px_em))
        a, b = max(a, 0), min(b, alto)
        d, e = max(d, 0), min(e, ancho)
        salida.append(float(cob[a:b, d:e].sum()) / (px_em * px_em) if b > a and e > d else 0.0)
    return np.asarray(salida, dtype=np.float64)


def perfil_de_tinta(
    img: np.ndarray,
    texto: str,
    *,
    origen_px: tuple[float, float],
    px_em: float,
    avance_em: float,
    caja_em: tuple[float, float, float, float],
    tapa_em: float,
    rejilla: int = 3,
) -> np.ndarray:
    """Reparto de la tinta de cada glifo en una rejilla, normalizado a suma 1."""
    lin = _a_lineal(_luminancia(img))
    base = float(np.median(lin))
    cob = np.clip((lin - base) / max(float(lin.max()) - base, 1e-12), 0.0, 1.0)
    alto, ancho = cob.shape
    ox, oy = origen_px
    cx0, cy0, cw, ch = caja_em
    salida = []
    for i, c in enumerate(texto):
        if c == " ":
            continue
        x0 = ox + (i * avance_em + cx0) * px_em
        x1 = x0 + cw * px_em
        y0 = oy + (tapa_em - (cy0 + ch)) * px_em
        y1 = oy + (tapa_em - cy0) * px_em
        ys, xs = np.mgrid[0:alto, 0:ancho]
        dentro = (xs >= x0) & (xs < x1) & (ys >= y0) & (ys < y1)
        ix = np.clip(((xs - x0) / (x1 - x0) * rejilla).astype(np.int64), 0, rejilla - 1)
        # La fila 0 del perfil analitico es la de ABAJO --su eje y crece hacia
        # arriba desde la linea de base-- y la fila 0 de la imagen es la de
        # arriba. Sin invertir, el perfil medido sale reflejado y el clasificador
        # intercambia justo el par espejo: leia 2 donde habia 5 y al reves.
        iy = (
            rejilla
            - 1
            - np.clip(((ys - y0) / (y1 - y0) * rejilla).astype(np.int64), 0, rejilla - 1)
        )
        h = np.zeros((rejilla, rejilla), dtype=np.float64)
        np.add.at(h, (iy[dentro], ix[dentro]), cob[dentro])
        total = h.sum()
        salida.append((h / total).ravel() if total > 0 else h.ravel())
    return np.asarray(salida, dtype=np.float64).reshape(-1, rejilla * rejilla)


def decodificar(
    img: np.ndarray,
    n_celdas: int,
    fuente,
    *,
    origen_px: tuple[float, float],
    px_em: float,
    alfabeto: str = "0123456789",
    rejilla: int = 5,
) -> str:
    """Lee la cadena DE LA IMAGEN. **No mira lo que se pinto.**

    Es el referente del criterio G: comparar el valor decodificado contra la
    cadena que se decidio pintar da 0,0000 de desajuste en un sistema sano, en
    uno congelado, en uno desfasado y en uno que pinta otro contador --las
    cuatro--, que es la trampa de la Fase 8 reproducida por accidente.

    Clasifica por el reparto de masa en la rejilla, que sale de `TRAZOS` y no
    del campo de distancias. Area y centroide no valdrian: `2` y `5` son
    rotaciones de 180 grados una de otra y ambas magnitudes son invariantes
    --0,00 sigmas de separacion sobre las dos juntas--.

    La rejilla 5x5 esta ELEGIDA POR MEDIDA, no derivada, y el barrido no es
    monotono: sobre 40 campos a 24 px/em, 3x3 falla 9 digitos, 4x4 falla 16,
    6x6 falla 13 y 5x5 falla 0. Es el punto donde la rejilla separa los pares
    dificiles sin resolver todavia la diferencia entre el esqueleto analitico y
    el trazo grueso que se mide. Validado despues sobre 120 campos por cuerpo:

        px_em 16 -> 115/720 digitos mal    (NO admite decodificacion)
        px_em 24 -> 0/720
        px_em 32 -> 0/720

    Por eso el HUD del slice va a 24 px/em y el suelo se publica en vez de
    esconderse.
    """
    hueco = " " * n_celdas
    medidos = perfil_de_tinta(
        img,
        hueco.replace(" ", "0"),
        origen_px=origen_px,
        px_em=px_em,
        avance_em=fuente.avance,
        caja_em=fuente.caja,
        tapa_em=fuente.celda_y0 + fuente.avance,
        rejilla=rejilla,
    )
    patrones = fuente.perfil_de(alfabeto, rejilla)
    salida = []
    for fila in medidos:
        if fila.sum() <= 0.0:
            salida.append(" ")
            continue
        salida.append(alfabeto[int(np.abs(patrones - fila).sum(axis=1).argmin())])
    return "".join(salida)


def componentes_conexas(img: np.ndarray, *, suelo: float | None = None) -> int:
    """Manchas de tinta **8-conexas**. La conectividad vale 3,6–3,75×.

    Union-find sobre los vecinos ya visitados. No comparte nada con el
    rasterizador: es topología sobre píxeles.
    """
    u = umbral_de_forma(img) if suelo is None else suelo
    marca = _luminancia(img) > u
    alto, ancho = marca.shape
    padre: dict[int, int] = {}

    def raiz(x: int) -> int:
        while padre[x] != x:
            padre[x] = padre[padre[x]]
            x = padre[x]
        return x

    def unir(a: int, b: int) -> None:
        ra, rb = raiz(a), raiz(b)
        if ra != rb:
            padre[rb] = ra

    ys, xs = np.nonzero(marca)
    for y, x in zip(ys.tolist(), xs.tolist(), strict=True):
        k = y * ancho + x
        padre[k] = k
        for dy, dx in ((-1, -1), (-1, 0), (-1, 1), (0, -1)):
            vy, vx = y + dy, x + dx
            if 0 <= vy < alto and 0 <= vx < ancho and marca[vy, vx]:
                unir((vy * ancho + vx), k)
    return len({raiz(k) for k in padre})


def criterio_a(
    img: np.ndarray,
    texto: str,
    fuente,
    *,
    origen_px: tuple[float, float],
    px_em: float,
) -> dict:
    """A1 (posición) y A2 (piezas), con su referente y sus dos números."""
    medidos = centroides_de_tinta(
        img,
        texto,
        origen_px=origen_px,
        px_em=px_em,
        avance_em=fuente.avance,
        caja_em=fuente.caja,
        tapa_em=fuente.celda_y0 + fuente.avance,
    )
    esperados_em = fuente.centroide_de(texto)
    ox, oy = origen_px
    # El eje y de la imagen crece hacia abajo y el de la fuente hacia arriba
    # desde la línea de base: la caja mide `caja[3]` em de alto.
    esperados = np.column_stack(
        (
            ox + esperados_em[:, 0] * px_em,
            oy + (fuente.celda_y0 + fuente.avance - esperados_em[:, 1]) * px_em,
        )
    )
    n = min(len(medidos), len(esperados))
    if n == 0:
        return {"a1_px": float("inf"), "a2_ok": False, "glifos": 0}
    d = np.hypot(medidos[:n, 0] - esperados[:n, 0], medidos[:n, 1] - esperados[:n, 1])
    finito = np.isfinite(d)
    manchas = componentes_conexas(img)
    esperadas = fuente.componentes_de(texto)
    masas = masas_de_tinta(
        img,
        texto,
        origen_px=origen_px,
        px_em=px_em,
        avance_em=fuente.avance,
        caja_em=fuente.caja,
        tapa_em=fuente.celda_y0 + fuente.avance,
    )
    # Referente: area analitica del trazo grueso, geometria cerrada sobre TRAZOS.
    # Se normaliza por la MEDIANA de los cocientes en vez de exigir 1,0 porque
    # el area real no es longitud x anchura: los solapes en las esquinas restan
    # O(anchura^2) por union, y ese sesgo es comun a todos los glifos. Normalizar
    # lo cancela y deja aislado lo que A3 busca: un glifo que no encaja con los
    # demas. El cociente mediano se publica aparte para que una deriva global
    # --toda la tinta mas gorda o mas fina-- siga siendo visible.
    ref = fuente.area_de(texto)
    bueno = ref > 0.0
    coc = np.where(bueno, masas / np.where(bueno, ref, 1.0), np.nan)
    med = float(np.nanmedian(coc)) if bueno.any() else float("nan")
    a3 = float(np.nanmax(np.abs(coc / med - 1.0))) if med > 0 else float("inf")
    return {
        "a1_px": float(np.nanmax(d)) if finito.any() else float("inf"),
        "a1_p50_px": float(np.nanmedian(d)) if finito.any() else float("inf"),
        "glifos": int(n),
        "glifos_sin_tinta": int((~finito).sum()),
        "a2_manchas": manchas,
        "a2_esperadas": esperadas,
        "a2_ok": manchas == esperadas,
        "a3_masa": a3,
        "a3_cociente_mediano": med,
    }
