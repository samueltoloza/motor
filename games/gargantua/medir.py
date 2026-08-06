"""Los instrumentos de la Fase 8. **Miden sobre el fotograma, no sobre el shader.**

Un criterio que se evalúa con el mismo código que produce la imagen firma su
propio certificado — la Fase 7 lo pagó con un verificador de física que
compartía broad phase con lo verificado, y publicaba 0,0 de penetración cuando
la broad phase estaba corrompida. Aquí no hay nada del shader: entra un array de
píxeles y salen números.

Tres cosas que este módulo hace y que el panel obligó a hacer:

1. **Estimador azimutal, no de área.** El de área se desploma a −27,9 % con el
   disco encendido, porque la imagen lenteada recorta la región negra. El
   azimutal devuelve el mismo valor con el disco encendido y apagado, porque la
   oclusión solo puede *recortar* y un percentil alto sobre azimutes es robusto
   por construcción.
2. **Endurecimiento contra moteado**, con su número publicado. Sin él, un 3 % de
   píxeles claros dentro de la sombra hunde la lectura un −31,9 %: se cambiaría
   un modo de fallo por otro.
3. **Guardianes**. El umbral de negro no es una propiedad de la sombra sino el
   suelo del cielo codificado: sin gamma, el fondo baja a 2–4/255, la región
   «negra» se come la imagen y la lectura sube **+419 % en silencio**. El
   guardián de borde lo caza y cuesta cero.
"""

import math

import numpy as np

# 3√3/2. No es un ajuste: es el parámetro de impacto crítico de Schwarzschild.
SOMBRA_TEORICA_RS = 3.0 * math.sqrt(3.0) / 2.0


class MedicionInvalida(RuntimeError):
    """El aparato se declara incapaz en vez de devolver un número bonito."""


def _centro(alto: int, ancho: int) -> tuple[float, float]:
    """Centro del fotograma **en espacio de índices**: (alto−1)/2, (ancho−1)/2.

    No es `alto/2`. Los píxeles se indexan 0..N−1, así que el centro geométrico
    de la rejilla de muestras cae medio píxel antes de `N/2`. La revisión
    adversarial midió el efecto: con el centro desalineado, la lectura del
    criterio A a 1280×720 y a 3840×2160 se degrada exactamente medio píxel, y a
    720p eso vale 0,48 % del criterio.

    El defecto es **unilateral** —siempre lee de más— y por eso no se compensaba
    solo.
    """
    return ((alto - 1) / 2.0, (ancho - 1) / 2.0)


def _luminancia(img: np.ndarray) -> np.ndarray:
    return img[:, :, :3].astype(np.float32).mean(axis=2)


def radio_sombra_px(
    img: np.ndarray,
    *,
    umbral: float = 8.0,
    azimutes: int = 720,
    percentil: float = 90.0,
    racha_minima: int = 3,
    centro: tuple[float, float] | None = None,
) -> dict:
    """Radio de la sombra en píxeles, por percentil azimutal.

    Para cada uno de `azimutes` rayos desde el centro, se busca **el último
    negro contiguo**: se avanza mientras la luminancia esté bajo `umbral` y se
    para en la primera **racha** de `racha_minima` píxeles claros. La racha es el
    endurecimiento: un píxel claro suelto dentro de la sombra —moteado de
    muestreo, un subanillo aliased— cortaría el rayo demasiado pronto y hundiría
    la lectura.

    Se devuelve el percentil declarado de esos radios, **menos medio píxel**: el
    último píxel negro tiene su centro medio píxel dentro del borde real.

    Guardianes, y los tres son de fallo silencioso:

    - **el centro no es negro** → no hay sombra que medir;
    - **la sombra toca el borde de la imagen** → el estimador está midiendo el
      encuadre, no el agujero (es lo que pasa sin gamma: el cielo cuenta como
      negro y la mancha se come el fotograma);
    - **menos del 20 % de los azimutes encuentran borde** → la lectura no
      representa a la sombra.
    """
    if img.ndim != 3 or img.shape[2] < 3:
        raise MedicionInvalida(f"se esperaba (alto, ancho, >=3), llegó {img.shape}")
    alto, ancho = img.shape[:2]
    lum = _luminancia(img)
    cy, cx = _centro(alto, ancho) if centro is None else centro

    if lum[int(cy), int(cx)] >= umbral:
        raise MedicionInvalida(
            f"el centro no es negro (luminancia {lum[int(cy), int(cx)]:.1f} ≥ {umbral}): "
            "no hay sombra que medir"
        )

    # Paso radial de medio píxel: menos que eso solo repite muestras.
    max_r = min(cy, cx, alto - cy, ancho - cx) - 1.0
    pasos = int(max_r * 2.0)
    if pasos < 8:
        raise MedicionInvalida("la imagen es demasiado pequeña para medir un radio")
    radios = np.arange(1, pasos + 1, dtype=np.float32) * 0.5
    ang = np.arange(azimutes, dtype=np.float32) * (2.0 * np.pi / azimutes)
    # (azimutes, pasos)
    xs = cx + np.cos(ang)[:, None] * radios[None, :]
    ys = cy + np.sin(ang)[:, None] * radios[None, :]
    xi = np.clip(np.rint(xs).astype(np.int32), 0, ancho - 1)
    yi = np.clip(np.rint(ys).astype(np.int32), 0, alto - 1)
    claro = lum[yi, xi] >= umbral

    # Primera racha de `racha_minima` claros consecutivos, por azimut.
    if racha_minima > 1:
        acumulado = claro.astype(np.int32)
        racha = acumulado.copy()
        for k in range(1, racha_minima):
            racha[:, k:] = np.minimum(racha[:, k:], acumulado[:, :-k])
        racha[:, : racha_minima - 1] = 0
        # El borde está `racha_minima-1` píxeles antes del final de la racha.
        disparo = racha > 0
        idx = np.argmax(disparo, axis=1) - (racha_minima - 1)
    else:
        disparo = claro
        idx = np.argmax(disparo, axis=1)
    encontrado = disparo.any(axis=1)

    n_ok = int(encontrado.sum())
    if n_ok < azimutes * 0.2:
        raise MedicionInvalida(
            f"solo {n_ok}/{azimutes} azimutes encontraron borde: la lectura no representa la sombra"
        )
    borde = radios[np.clip(idx[encontrado], 0, pasos - 1)]
    toca_borde = bool((borde >= max_r - 1.0).any())
    if toca_borde:
        raise MedicionInvalida(
            "la región negra toca el borde de la imagen: se está midiendo el encuadre. "
            "Causa típica: el target no tiene gamma y el cielo cuenta como negro"
        )
    r_px = float(np.percentile(borde, percentil)) - 0.5
    return {
        "radio_px": r_px,
        "azimutes_con_borde": n_ok,
        "azimutes": azimutes,
        "percentil": percentil,
        "racha_minima": racha_minima,
        "umbral": umbral,
        "dispersion_px": float(np.percentile(borde, 90) - np.percentile(borde, 10)),
    }


def px_por_rs(alto_px: int, fov_escala: float, distancia: float, rs: float = 1.0) -> float:
    """Conversión imagen→r_s, derivada de la **tétrada del observador estático**.

    Y ese origen es el punto: la versión anterior se derivaba **invirtiendo la
    fórmula que el propio shader conserva**, así que cualquier error del shader
    era invisible — el criterio A publicaba −0,0000 % de desviación *por
    construcción*, a cualquier distancia. La revisión adversarial lo midió:
    bisección sobre la ODE y el conversor coincidían a **ocho cifras** en cuatro
    distancias. Eso no es un criterio, es un espejo.

    Lo que hay que usar es teoría cerrada e independiente. Un fotón emitido a
    ángulo ψ de la radial **medido por un observador estático** en D tiene

        sin ψ = b · √(1 − r_s/D) / D

    (el √(1 − r_s/D) es el factor de la tétrada: e_r̂ = √(1 − r_s/r) ∂_r). El
    shader construye `dir` en base cartesiana, así que su ángulo de pantalla ES
    ψ, y la relación pantalla→ψ es `tan ψ = fov · |uv|`.

    La diferencia contra la convención de coordenadas no es despreciable y crece
    al acercar la cámara: **+1,70 % a D=30, +2,57 % a D=20, +3,98 % a D=13 y
    +5,17 % a D=10**.
    """
    b = SOMBRA_TEORICA_RS * rs
    if distancia <= rs:
        raise MedicionInvalida(f"D={distancia} no esta fuera del horizonte r_s={rs}")
    sin_psi = b * math.sqrt(1.0 - rs / distancia) / distancia
    if not (0.0 < sin_psi < 1.0):
        raise MedicionInvalida(f"D={distancia}: la sombra no cabe en el cielo (sin={sin_psi})")
    psi = math.asin(sin_psi)
    # El plano de imagen: |uv| = tan ψ / fov, y |uv| = 1 es alto/2 pixeles.
    return (alto_px / 2.0) * (math.tan(psi) / fov_escala) / b


def px_por_rs_coordenada(
    alto_px: int, fov_escala: float, distancia: float, rs: float = 1.0
) -> float:
    """La convención de COORDENADA, que es la que el shader tenía antes.

    Existe solo para que el test pueda comprobar que las dos **no coinciden**:
    si algún día vuelven a coincidir, el criterio A ha vuelto a ser un espejo.
    """
    b = SOMBRA_TEORICA_RS * rs
    sin2 = b * b / (distancia * distancia + b * b * rs / distancia)
    theta = math.asin(math.sqrt(sin2))
    return (alto_px / 2.0) * (math.tan(theta) / fov_escala) / b


def radio_sombra_rs(
    img: np.ndarray, *, fov_escala: float, distancia: float, rs: float = 1.0, **kw
) -> dict:
    """El criterio A completo: radio en r_s, su desviación y su veredicto."""
    med = radio_sombra_px(img, **kw)
    escala = px_por_rs(img.shape[0], fov_escala, distancia, rs)
    radio = med["radio_px"] / escala
    med["radio_rs"] = radio
    med["teorico_rs"] = SOMBRA_TEORICA_RS * rs
    med["desviacion_pct"] = 100.0 * (radio - SOMBRA_TEORICA_RS * rs) / (SOMBRA_TEORICA_RS * rs)
    med["px_por_rs"] = escala
    # Medio píxel del estimador, que es el suelo irreducible del umbral.
    med["medio_pixel_pct"] = 100.0 * 0.5 / max(med["radio_px"], 1e-9)
    return med


def calibrar_estimador(
    radio_px: float,
    alto: int,
    ancho: int,
    *,
    fondo: int = 33,
    ocluir: float = 0.45,
    **kw,
) -> dict:
    """Sesgo del estimador, en %, sobre un disco negro de radio **conocido**.

    El umbral del criterio A sale de medir el aparato, no de elegirlo. El
    aparato tiene dos sesgos: el medio píxel del borde (que `radio_sombra_px` ya
    resta) y el **percentil**, que el panel midió moviendo el resultado de
    +0,189 % (p75) a +0,902 % (p99).

    **El control se declara vivo o no se declara nada.** La primera versión
    medía sobre un disco perfecto —todos los azimutes idénticos, el percentil da
    igual— y devolvía 0,0000 % siempre. La segunda añadió oclusión lateral, y la
    revisión adversarial midió que **tampoco bastaba**: la banda tapa azimutes
    horizontales y el p90 se lo llevan siempre los verticales, así que `ocluir`
    no mueve el sesgo *en el percentil que el criterio A usa*. Otra vez 0,0000 %,
    y otra vez sin poder distinguir «el aparato es bueno» de «el control no
    controla».

    Lo que sí lo distingue es **barrer el percentil**: sobre la misma imagen
    ocluida el sesgo va de −0,476 % (p50) a +0,476 % (p99), y que el p90 dé cero
    pasa a ser un resultado en vez de una coincidencia. `sesgo_por_percentil`
    devuelve el barrido, y `vivo` es False si el barrido es plano — o sea si el
    control no puede fallar.
    """
    img = np.full((alto, ancho, 4), fondo, dtype=np.uint8)
    img[:, :, 3] = 255
    ys, xs = np.mgrid[0:alto, 0:ancho]
    cy, cx = _centro(alto, ancho)
    dentro = np.hypot(xs - cx, ys - cy) < radio_px
    img[dentro, :3] = 0
    if ocluir > 0.0:
        # Banda horizontal brillante que recorta la sombra **por los lados**,
        # como hace la imagen lenteada del disco. Deja el centro negro a
        # propósito: si tapara el centro, el guardián «el centro no es negro»
        # dispararía y la calibración moriría en vez de calibrar — que es lo que
        # pasó la primera vez.
        banda = (np.abs(ys - cy) < radio_px * ocluir) & (np.abs(xs - cx) > radio_px * 0.55)
        img[banda, :3] = 220

    def sesgo_a(percentil: float) -> float:
        med = radio_sombra_px(img, percentil=percentil, **kw)
        return 100.0 * (med["radio_px"] - radio_px) / radio_px

    barrido = {p: round(sesgo_a(p), 4) for p in (50.0, 75.0, 90.0, 95.0, 99.0)}
    valores = list(barrido.values())
    return {
        "sesgo_pct": barrido[90.0],
        "sesgo_por_percentil": barrido,
        # El control está VIVO si el percentil mueve el resultado. Si el barrido
        # es plano, el 0,0000 % del p90 no significa «el aparato es bueno».
        "rango_pct": round(max(valores) - min(valores), 4),
        "vivo": bool(max(valores) - min(valores) > 0.1),
    }


def contraste_radial(img: np.ndarray, *, radio_sombra_px: float, centro=None) -> float:
    """**B1**: separa una imagen con física de un círculo negro pintado.

    Existe porque **el criterio A no puede cazar la sombra pintada** por
    construcción: mide el radio de un disco negro, y un disco negro del tamaño
    correcto lo pasa (medido: +0,19 %).

    **Lo que mide es el anillo, no el máximo.** La primera versión de este
    estadístico tomaba «la mediana del máximo radial contra el fondo» y **no
    cazaba nada**: separación 1,018× contra la sombra pintada, porque el máximo
    radial de una imagen con estrellas **es una estrella**, y el saboteador
    también las dibuja. Un estadístico que la corrupción satisface igual de bien
    no es un criterio.

    Lo que la lente añade y una sombra pintada no puede tener es **brillo justo
    fuera del borde de la sombra**: el anillo de fotones y la imagen lenteada del
    disco viven en el anillo [1,0 … 1,6]·R_sombra. Se compara la mediana de ese
    anillo contra la del campo lejano (r > 3·R_sombra), que es cielo en las dos
    imágenes.
    """
    alto, ancho = img.shape[:2]
    lum = _luminancia(img)
    cy, cx = _centro(alto, ancho) if centro is None else centro
    ys, xs = np.mgrid[0:alto, 0:ancho]
    r = np.hypot(xs - cx, ys - cy)
    anillo = (r >= radio_sombra_px * 1.0) & (r < radio_sombra_px * 1.6)
    lejos = r > radio_sombra_px * 3.0
    if not anillo.any() or not lejos.any():
        return 1.0
    # Medianas: robustas a las estrellas, que son puntuales y raras. Un promedio
    # las dejaría entrar y volvería a confundir cielo con anillo.
    return float(np.median(lum[anillo])) / max(float(np.median(lum[lejos])), 1e-6)


def lateralidad(img: np.ndarray, *, radio_interior_px: float, centro=None) -> float:
    """**B2**: cociente de brillo entre los dos lados del anillo interior.

    Es **el único estadístico que caza el sabotaje del Doppler**. Invertir el
    beaming permuta los dos lados del anillo sin tocar el histograma: media,
    mediana y todos los percentiles dan separación **1,0000×** y
    `sort(sana) == sort(saboteada)` es `True`. Cualquier estadístico global
    firmaría su propio certificado.

    Se restringe al anillo interior (`r < radio_interior_px`) porque sobre el
    disco entero el margen cae a ~2,4×, a un pelo del umbral del 2× que la regla
    de la Fase 7 exige.
    """
    alto, ancho = img.shape[:2]
    lum = _luminancia(img)
    cy, cx = _centro(alto, ancho) if centro is None else centro
    ys, xs = np.mgrid[0:alto, 0:ancho]
    dx = xs - cx
    dy = ys - cy
    r = np.hypot(dx, dy)
    dentro = (r < radio_interior_px) & (lum > 1.0)
    izq = dentro & (dx < 0)
    der = dentro & (dx > 0)
    if not izq.any() or not der.any():
        return 1.0
    return float(np.median(lum[izq]) / max(np.median(lum[der]), 1e-6))
