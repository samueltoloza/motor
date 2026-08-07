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


def centroides_de_tinta(
    img: np.ndarray,
    texto: str,
    *,
    origen_px: tuple[float, float],
    px_em: float,
    avance_em: float,
    caja_em: tuple[float, float, float, float],
    suelo: float | None = None,
) -> np.ndarray:
    """Centroide de tinta de cada glifo con tinta, en píxeles.

    La tinta se recorta con la **caja del glifo** desplazada por la pluma. Las
    cajas de glifos contiguos no se solapan por construcción (0,646 em de caja
    contra 0,714 de avance), así que la asignación es exacta.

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
        y1 = oy + ch * px_em
        y0 = oy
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


def componentes_conexas(img: np.ndarray, *, suelo: float | None = None) -> int:
    """Manchas de tinta **8-conexas**. La conectividad vale 3,6–3,75×.

    Union-find sobre los vecinos ya visitados. No comparte nada con el
    rasterizador: es topología sobre píxeles.
    """
    base = nivel_de_fondo(img) if suelo is None else suelo
    marca = _luminancia(img) > base + 4.0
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
    )
    esperados_em = fuente.centroide_de(texto)
    ox, oy = origen_px
    # El eje y de la imagen crece hacia abajo y el de la fuente hacia arriba
    # desde la línea de base: la caja mide `caja[3]` em de alto.
    esperados = np.column_stack(
        (
            ox + esperados_em[:, 0] * px_em,
            # El alto de la celda es `avance` em, no el de la caja: es lo que
            # el quad cubre. Confundirlos mete un sesgo que crece con el cuerpo.
            oy + (fuente.avance - esperados_em[:, 1]) * px_em,
        )
    )
    n = min(len(medidos), len(esperados))
    if n == 0:
        return {"a1_px": float("inf"), "a2_ok": False, "glifos": 0}
    d = np.hypot(medidos[:n, 0] - esperados[:n, 0], medidos[:n, 1] - esperados[:n, 1])
    finito = np.isfinite(d)
    manchas = componentes_conexas(img)
    esperadas = fuente.componentes_de(texto)
    return {
        "a1_px": float(np.nanmax(d)) if finito.any() else float("inf"),
        "a1_p50_px": float(np.nanmedian(d)) if finito.any() else float("inf"),
        "glifos": int(n),
        "glifos_sin_tinta": int((~finito).sum()),
        "a2_manchas": manchas,
        "a2_esperadas": esperadas,
        "a2_ok": manchas == esperadas,
    }
