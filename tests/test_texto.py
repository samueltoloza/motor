"""Tests de la Fase 9 (texto y HUD).

**Casi todo corre sin GPU**, igual que en la Fase 8 y por la misma razón: el
verificador del criterio A entra imágenes y saca números, así que se prueba
contra fotogramas sintéticos de **verdad conocida** —discos de radio y centro
exactos— y no contra la imagen que produce el shader. Un instrumento que solo se
puede probar contra su propia salida no se puede probar.

Cada test de esta suite corresponde a un defecto que estaba vivo y que ningún
test cogía. Los que llevan `_control_` existen para demostrar que su pareja
puede fallar: un test que pasa con el defecto puesto no controla nada.
"""

import numpy as np
import pytest
from benchmarks._verificar_texto import (
    centroides_de_tinta,
    componentes_conexas,
    criterio_a,
    masas_de_tinta,
    nivel_de_fondo,
    umbral_de_forma,
)

from engine.text import Fuente
from engine.text import fuente as fmod

PANEL = 48
TINTA = 230


# -- utilidades de imagen sintética ------------------------------------------


def _lienzo(alto: int, ancho: int) -> np.ndarray:
    img = np.full((alto, ancho, 4), PANEL, dtype=np.uint8)
    img[:, :, 3] = 255
    return img


def _disco(img: np.ndarray, cx: float, cy: float, radio: float, nivel: int = TINTA) -> None:
    """Disco de borde duro: la cobertura es 0 o 1, sin rampa.

    Con borde duro el centroide y el área son exactos y no dependen de cómo el
    verificador interprete el antialiasing, que es lo que se quiere aislar aquí.
    """
    alto, ancho = img.shape[:2]
    ys, xs = np.mgrid[0:alto, 0:ancho]
    img[np.hypot(xs - cx, ys - cy) <= radio, :3] = nivel


def _a_lineal(byte):
    c = np.asarray(byte, dtype=np.float64) / 255.0
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _a_srgb(lin):
    v = np.where(lin <= 0.0031308, 12.92 * lin, 1.055 * np.clip(lin, 0, None) ** (1 / 2.4) - 0.055)
    return np.clip(v * 255.0, 0, 255).round()


def _disco_suave(img: np.ndarray, cx: float, cy: float, radio: float) -> None:
    """Disco con rampa de un píxel. **Su centroide es exacto por simetría.**

    El de borde duro no vale para probar el centroide: la discretización mete un
    error de hasta 0,09 px sobre radio 5, que es mayor que lo que el instrumento
    tiene que resolver. Con rampa, los pesos siguen siendo una función radial de
    la distancia y cualquier transformación monótona de ellos —la resta del
    fondo, la banda muerta— conserva la simetría, así que el centroide medido es
    el centro geométrico y no una aproximación.
    """
    alto, ancho = img.shape[:2]
    ys, xs = np.mgrid[0:alto, 0:ancho]
    cob = np.clip(radio + 0.5 - np.hypot(xs - cx, ys - cy), 0.0, 1.0)
    # Se mezcla en LUZ LINEAL y se codifica a sRGB, que es lo que hace el
    # hardware al escribir en un destino `..._SRGB`. Mezclar en bytes daria un
    # disco cuya masa no vale pi r^2 al leerla, y el test estaria midiendo la
    # gamma del generador en vez del instrumento.
    mezcla = _a_lineal(PANEL) + cob * (_a_lineal(TINTA) - _a_lineal(PANEL))
    img[:, :, :3] = np.maximum(img[:, :, :3], _a_srgb(mezcla).astype(np.uint8)[:, :, None])


def _cajas(f: Fuente, texto: str, ox: float, oy: float, px_em: float) -> list[tuple[float, float]]:
    """Centro de la caja de tinta de cada glifo no vacío, en píxeles."""
    cx0, cy0, cw, ch = f.caja
    tapa = f.celda_y0 + f.avance
    return [
        (
            ox + (i * f.avance + cx0 + cw * 0.5) * px_em,
            oy + (tapa - (cy0 + ch * 0.5)) * px_em,
        )
        for i, c in enumerate(texto)
        if c != " "
    ]


# -- geometría de la fuente ---------------------------------------------------


class TestGeometriaDeLaFuente:
    """Las invariantes que estaban rotas y que nadie comprobaba.

    Ninguna de las tres daba un error: la primera se veía como trazos finos, la
    segunda como manchas fusionadas y la tercera no se veía en absoluto.
    """

    def test_la_celda_contiene_la_tinta(self) -> None:
        """La celda cubría em y de 0 a 0,714 y la tinta va de −0,0375 a 0,7375:
        los trazos de la línea de base y de la tapa salían **a media anchura**,
        recortados por el borde de la celda."""
        assert fmod.CELDA_Y0 <= fmod.CAJA_Y0
        assert fmod.CAJA_Y0 + fmod.ALTO_CAJA <= fmod.CELDA_Y0 + fmod.AVANCE
        assert fmod.ANCHO_CAJA <= fmod.AVANCE

    def test_el_hueco_entre_glifos_aguanta_el_cuerpo_minimo(self) -> None:
        """A 0,714 de avance el hueco era 0,059 em = **0,94 px a 16 px/em**,
        menos que el paso entre centros de píxel: ningún centro cae dentro y los
        glifos se tocan aunque el umbral sea perfecto. Medido, `SIM 1.07 MS`
        daba 5 manchas de 9 con el render correcto."""
        hueco_px = (fmod.AVANCE - fmod.ANCHO_CAJA) * fmod.PX_EM_MINIMO
        assert hueco_px >= 2.0, f"hueco {hueco_px:.2f} px al cuerpo mínimo"

    def test_ningun_par_de_glifos_comparte_geometria(self) -> None:
        """`S` y `5` tenían el mismo polígono byte a byte. No lo vio nadie
        mirando el render: en un HUD, «5 MS» y «S MS» salían idénticos."""
        vistos: dict[tuple, str] = {}
        for c in fmod._ORDEN:
            if not fmod.TRAZOS.get(c):
                continue
            clave = tuple(sorted(map(tuple, fmod._segmentos(c).tolist())))
            assert clave not in vistos, f"{c!r} tiene la misma geometría que {vistos[clave]!r}"
            vistos[clave] = c

    def test_ningun_glifo_recorre_un_segmento_dos_veces(self) -> None:
        """La `B` recorría su barra central **dos veces** —ida y vuelta dentro de
        una sola polilínea—. El segmento duplicado contaba doble en las tres
        métricas analíticas (área, centroide y perfil) y disparaba A3 al 89 % del
        umbral contra texto **sano** en cuanto una etiqueta llevase esa letra."""
        for c in fmod._ORDEN:
            if not fmod.TRAZOS.get(c):
                continue
            seg = fmod._segmentos(c).tolist()
            sin_orientar = {tuple(sorted([tuple(x[:2]), tuple(x[2:])])) for x in seg}
            assert len(sin_orientar) == len(seg), f"{c!r} repite {len(seg) - len(sin_orientar)}"

    def test_el_panel_del_hud_cubre_su_texto(self) -> None:
        """La RHI no mezcla alfa: el texto se compone **contra el panel opaco**,
        así que «el panel contiene al texto» es invariante de CORRECCIÓN, no de
        estética. Con el ancho fijo de 11 celdas y la configuración por defecto
        del slice —20.000 agentes, 13 celdas— el texto se salía +12,32 px, y ahí
        fuera lo que se pinta es tinta sobre la escena."""
        # `__main__.py` del slice parsea `sys.argv` AL IMPORTAR, asi que
        # importarlo desde pytest revienta con el nombre del fichero de test.
        # Queda anotado como acoplamiento: la configuracion deberia leerse en
        # `main()`, no en el modulo.
        import sys

        guardado = sys.argv
        sys.argv = ["colonia"]
        try:
            from games.colonia.__main__ import (
                HUD_AVANCE,
                HUD_INTERLINEA,
                HUD_ORIGEN,
                _componer_hud,
            )
        finally:
            sys.argv = guardado

        class _Espia:
            px_em = 24

            def __init__(self):
                self.paneles = []
                self.etiquetas = []

            def limpiar(self):
                self.paneles.clear()
                self.etiquetas.clear()

            def panel_rect(self, x, y, ancho, alto):
                self.paneles.append((x, y, ancho, alto))

            def label(self, x, y, texto):
                self.etiquetas.append((x, y, texto))

        for agentes in (1_000, 20_000, 1_000_000):
            h = _Espia()
            _componer_hud(h, 123456, 1.07, agentes)
            px, py, pw, ph = h.paneles[0]
            for x, y, texto in h.etiquetas:
                derecha = x + len(texto) * HUD_AVANCE * h.px_em
                assert derecha <= px + pw + 1e-9, (
                    f"con {agentes} agentes, {texto!r} llega a {derecha:.2f} px y el panel "
                    f"acaba en {px + pw:.2f}"
                )
                assert y + h.px_em * HUD_INTERLINEA <= py + ph + 1e-9
            assert (px, py) <= HUD_ORIGEN

    def test_la_caja_es_superconjunto_de_todos_los_glifos(self) -> None:
        """La caja estaba **declarada a ojo** en (0, 0, 0,646, 0,700) y la tinta
        real ocupa 0,655 × 0,775: recortaba media anchura de trazo por tres
        lados, y ese recorte sesga el centroide MEDIDO, que es lo que A1 mide."""
        w = fmod.ANCHURA_TRAZO * 0.5
        x0, y0, ancho, alto = fmod.CAJA_X0, fmod.CAJA_Y0, fmod.ANCHO_CAJA, fmod.ALTO_CAJA
        for c in fmod._ORDEN:
            if not fmod.TRAZOS.get(c):
                continue
            s = fmod._segmentos(c)
            assert min(s[:, 0].min(), s[:, 2].min()) - w >= x0 - 1e-9, c
            assert max(s[:, 0].max(), s[:, 2].max()) + w <= x0 + ancho + 1e-9, c
            assert min(s[:, 1].min(), s[:, 3].min()) - w >= y0 - 1e-9, c
            assert max(s[:, 1].max(), s[:, 3].max()) + w <= y0 + alto + 1e-9, c

    def test_el_centroide_de_un_glifo_simetrico_cae_en_el_centro(self) -> None:
        """Comprobación de forma cerrada: `O` es un rectángulo de trazo uniforme
        y su centroide ponderado por longitud tiene que estar en su centro."""
        cx, cy = Fuente().centroide_de("O")[0]
        assert cx == pytest.approx((fmod._X0 + fmod._X2) * 0.5, abs=1e-9)
        assert cy == pytest.approx((fmod._Y0 + fmod._Y2) * 0.5, abs=1e-9)

    def test_el_area_analitica_de_un_trazo_recto(self) -> None:
        """`|` es una sola polilínea recta de `_Y2 − _Y0` de largo: el área es el
        rectángulo más los dos casquetes de extremo, que juntos son un disco."""
        w = fmod.ANCHURA_TRAZO
        esperada = (fmod._Y2 - fmod._Y0) * w + np.pi * (w * 0.5) ** 2
        assert float(Fuente().area_de("|")[0]) == pytest.approx(esperada, rel=1e-12)

    def test_el_area_distingue_el_cero_de_la_o(self) -> None:
        """El punto ciego de A1 y A2, dicho en la única magnitud que lo ve: los
        dos glifos difieren en una diagonal entera, sus centroides coinciden
        exactamente por simetría y ambos son de una pieza."""
        f = Fuente()
        assert f.centroide_de("0")[0] == pytest.approx(f.centroide_de("O")[0], abs=1e-12)
        assert f.componentes_de("0") == f.componentes_de("O")
        assert float(f.area_de("0")[0] / f.area_de("O")[0]) > 1.3


# -- atlas y rasterizador -----------------------------------------------------


def _columna_de_la_barra_baja(atlas: dict, celda: int) -> np.ndarray:
    """La columna del atlas que cruza la barra inferior del glifo `0`."""
    k = fmod._ORDEN.index("0")
    fila, col = divmod(k, atlas["columnas"])
    cel = atlas["atlas"][fila * celda : (fila + 1) * celda, col * celda : (col + 1) * celda]
    # x ≈ 0,35 em: el centro del glifo, donde la barra inferior tiene tinta y la
    # diagonal pasa muy por encima (a y ≈ 0,35).
    x = round(fmod._X1 / fmod.AVANCE * celda)
    return cel[:, min(x, celda - 1)]


class TestAtlas:
    CELDA = 64

    def test_la_celda_no_recorta_los_trazos_del_borde(self) -> None:
        """La fila inferior de la celda tiene que estar **fuera** de la tinta. Si
        cae dentro, la barra de la línea de base sale a media anchura y no hay
        error de por medio: solo se ve como un trazo más fino que los demás."""
        col = _columna_de_la_barra_baja(Fuente().construir_atlas(self.CELDA), self.CELDA)
        assert col[-1] <= 127, f"la fila inferior de la celda es tinta (byte {col[-1]})"
        assert col[0] <= 127, f"la fila superior de la celda es tinta (byte {col[0]})"

    def test_la_barra_baja_tiene_la_anchura_completa(self) -> None:
        """Y con el grosor que le toca, no la mitad. En el cuarto inferior de la
        celda solo hay una banda de tinta —la diagonal pasa a y ≈ 0,35— así que
        contarla mide directamente el grosor de la barra."""
        col = _columna_de_la_barra_baja(Fuente().construir_atlas(self.CELDA), self.CELDA)
        cuarto = col[int(self.CELDA * 0.75) :]
        filas = int((cuarto > 127).sum())
        esperadas = fmod.ANCHURA_TRAZO / fmod.AVANCE * self.CELDA
        assert abs(filas - esperadas) <= 1.0, f"{filas} filas de tinta, esperadas ≈{esperadas:.1f}"

    def test_control_sin_desplazar_la_celda_la_barra_baja_se_recorta(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """El control de los dos anteriores. Con el origen de la celda en 0
        —como estaba— la línea de base cae **en el borde inferior**, la fila de
        abajo es tinta y el grosor se queda en la mitad. Sin este test, los dos
        de arriba podrían estar pasando por una razón que no es el desplazamiento.
        """
        monkeypatch.setattr(fmod, "CELDA_Y0", 0.0)
        col = _columna_de_la_barra_baja(Fuente().construir_atlas(self.CELDA), self.CELDA)
        assert col[-1] > 127, "con la celda sin desplazar la fila inferior debería ser tinta"
        cuarto = col[int(self.CELDA * 0.75) :]
        filas = int((cuarto > 127).sum())
        esperadas = fmod.ANCHURA_TRAZO / fmod.AVANCE * self.CELDA
        assert filas < esperadas * 0.75, f"{filas} filas: debería estar recortada, no completa"

    def _tinta_del_cero(self, celda: int) -> float:
        a = Fuente().construir_atlas(celda)
        k = fmod._ORDEN.index("0")
        fila, col = divmod(k, a["columnas"])
        cel = a["atlas"][fila * celda : (fila + 1) * celda, col * celda : (col + 1) * celda]
        return float((cel > 127).mean())

    def test_la_forma_codificada_converge_con_la_celda(self) -> None:
        """Criterio E: el byte codifica la DISTANCIA, no la cobertura, así que la
        FORMA que el atlas guarda no depende de la resolución de la celda.

        La versión anterior comprobaba `a["atlas"].shape == (filas*32, cols*32)`
        y `a["n_glifos"] == f.n_glifos`: las dos son la misma expresión que
        construye el objeto, o sea que comparaba un array consigo mismo y no
        podía fallar.
        """
        f64, f128 = self._tinta_del_cero(64), self._tinta_del_cero(128)
        assert abs(f64 - f128) / f128 < 0.02, f"64px {f64:.5f} contra 128px {f128:.5f}"

    def test_control_el_estadistico_si_distingue_resoluciones(self) -> None:
        """El control del anterior. Si el estadístico fuese insensible, la
        convergencia de arriba sería vacía. A celda 16 la forma **sí** difiere
        —0,363 contra 0,332, un 9 %— porque a esa resolución el borde no cabe."""
        f16, f128 = self._tinta_del_cero(16), self._tinta_del_cero(128)
        assert abs(f16 - f128) / f128 > 0.05, f"16px {f16:.5f} contra 128px {f128:.5f}"


class TestRasterizadorCpu:
    def test_la_cobertura_esta_acotada(self) -> None:
        img = Fuente().rasterizar("ABC 012", 24)
        assert img.min() >= 0.0 and img.max() <= 1.0

    def test_el_suelo_de_anchura_salva_los_glifos_finos_a_ocho_pixeles(self) -> None:
        """A 8 px/em, **todos** los glifos alcanzan cobertura 0,5. Sin el suelo,
        `.` se queda en 0,403 y desaparece.

        La versión anterior de este test decía «seis glifos (E F H I L T) nunca
        alcanzan 0,5, máximo medido 0,459» y **las dos mitades eran falsas**: sin
        suelo esos seis dan 0,78 y 0,66, y el único glifo que cae por debajo es
        el punto. Peor: el test **pasaba con `ANCHURA_TRAZO = −1,0`**, porque a
        8 px/em `semi = max(w/2, 0.5/px_em)` vale 0,0625 para todo w ≤ 0,125, o
        sea que su observable era *literalmente independiente* de la magnitud que
        decía controlar. Su control está justo debajo.
        """
        f = Fuente()
        for c in fmod._ORDEN:
            if not fmod.TRAZOS.get(c):
                continue
            assert f.rasterizar(c, 8).max() >= 0.5, f"{c!r} no llega a media cobertura"

    def test_control_sin_el_suelo_el_punto_desaparece(self) -> None:
        """El control del anterior: con la anchura desnuda —sin el suelo de
        1,0 px— el punto se queda en 0,403 y no se ve. Sin este test, el de
        arriba pasaría aunque el suelo no existiera."""
        semi = fmod.ANCHURA_TRAZO * 0.5
        px_em, margen = 8, 2
        lado = round(fmod.AVANCE * px_em) + 2 * margen
        xs = (np.arange(lado, dtype=np.float64) + 0.5 - margen) / px_em
        filas = (np.arange(lado, dtype=np.float64) + 0.5 - margen) / px_em
        ys = fmod.CELDA_Y0 + fmod.AVANCE - filas
        gx, gy = np.meshgrid(xs, ys)
        d = fmod._distancia_a_segmentos(gx.ravel(), gy.ravel(), fmod._segmentos("."))
        sin_suelo = float(np.clip(0.5 + (semi - d) * px_em, 0.0, 1.0).max())
        assert sin_suelo < 0.5, f"sin suelo el punto da {sin_suelo:.4f}: el control no controla"
        assert Fuente().rasterizar(".", px_em).max() >= 0.5


# -- verificador del criterio A, contra verdad conocida -----------------------


class TestVerificadorContraVerdadConocida:
    """Discos de centro, radio y área exactos. **Cero código compartido** con el
    rasterizador, el atlas o el shader: es lo único que hace que el criterio A
    valga como control y no como espejo."""

    OX, OY, PX = 30.0, 20.0, 32.0
    TEXTO = "AB CD"

    def _imagen(self, radio: float = 5.0) -> tuple[np.ndarray, list[tuple[float, float]]]:
        f = Fuente()
        centros = _cajas(f, self.TEXTO, self.OX, self.OY, self.PX)
        img = _lienzo(120, 260)
        for cx, cy in centros:
            _disco_suave(img, cx, cy, radio)
        return img, centros

    def test_el_centroide_medido_es_el_centro_del_disco(self) -> None:
        f = Fuente()
        img, centros = self._imagen()
        medidos = centroides_de_tinta(
            img,
            self.TEXTO,
            origen_px=(self.OX, self.OY),
            px_em=self.PX,
            avance_em=f.avance,
            caja_em=f.caja,
            tapa_em=f.celda_y0 + f.avance,
        )
        assert len(medidos) == len(centros)
        for (mx, my), (cx, cy) in zip(medidos, centros, strict=True):
            assert np.hypot(mx - cx, my - cy) < 0.02, f"leyó ({mx:.3f}, {my:.3f}) de ({cx}, {cy})"

    def test_control_un_sesgo_en_el_mapeo_lo_ve_el_criterio(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """El control de verdad del mapeo em→píxel, y el anterior no lo era.

        La versión anterior movía el DISCO una cantidad conocida y comprobaba que
        la resta medido−esperado la reflejaba. Eso no puede fallar: mover el disco
        deja la resta invariante ante cualquier sesgo del mapeo, porque la ventana
        de medida se mueve con el error. Medido: el error valía
        **0,0122984137 px, idéntico** para desplazamientos de 0 a 8 px y para
        `tapa_em` ∈ {0,7375; 0,775; 0,78; 0,86}, con tolerancia 0,02. Cuatro
        mutaciones del mapeo —incluidos sesgos de 5 px— pasaban la suite entera.

        Aquí se hace al revés: la tinta se queda donde el referente analítico dice,
        y se corrompe **el mapeo del verificador**. Si A1 no crece, no controla.
        """
        f = Fuente()
        px_em = 32.0
        ox, oy = 30.0, 20.0
        texto = "AB CD"
        tapa = f.celda_y0 + f.avance
        esperados = f.centroide_de(texto)
        img = _lienzo(140, 280)
        for cx, cy in esperados:
            _disco_suave(img, ox + cx * px_em, oy + (tapa - cy) * px_em, 5.0)
        sano = criterio_a(img, texto, f, origen_px=(ox, oy), px_em=px_em)
        assert sano["a1_px"] < 0.15, f"con la tinta en su sitio A1 da {sano['a1_px']:.4f} px"

        sesgo_em = 0.15
        monkeypatch.setattr(f, "celda_y0", f.celda_y0 + sesgo_em)
        roto = criterio_a(img, texto, f, origen_px=(ox, oy), px_em=px_em)
        assert roto["a1_px"] > sesgo_em * px_em * 0.8, (
            f"un sesgo de {sesgo_em * px_em:.1f} px en el mapeo da A1 {roto['a1_px']:.4f}: "
            "el criterio no ve el error que dice medir"
        )

    def test_la_masa_medida_es_el_area_del_disco(self) -> None:
        """En em cuadrados, que es la unidad en la que A3 compara contra el área
        analítica del trazo."""
        f = Fuente()
        radio = 6.0
        img, _ = self._imagen(radio)  # con rampa: la masa vale pi r^2, no el
        # recuento del disco digital, que a radio 6 se queda 4,3 % corto
        masas = masas_de_tinta(
            img,
            self.TEXTO,
            origen_px=(self.OX, self.OY),
            px_em=self.PX,
            avance_em=f.avance,
            caja_em=f.caja,
            tapa_em=f.celda_y0 + f.avance,
        )
        esperada = np.pi * radio**2 / self.PX**2
        assert masas == pytest.approx(esperada, rel=0.015)

    def test_el_cociente_mediano_de_masa_ve_una_deriva_global(self) -> None:
        """`a3_cociente_mediano` existe porque A3 **normaliza por la mediana** y
        es por tanto ciego a una corrupción que engorde TODOS los trazos por
        igual. Hasta ahora ese campo no lo leía nadie —ni un test, ni el banco—,
        o sea que el punto ciego seguía abierto con el remedio ya escrito.
        """
        f = Fuente()
        texto = self.TEXTO
        tapa = f.celda_y0 + f.avance
        medidos = []
        for radio in (5.0, 6.5):
            img = _lienzo(120, 260)
            for cx, cy in _cajas(f, texto, self.OX, self.OY, self.PX):
                _disco_suave(img, cx, cy, radio)
            masas = masas_de_tinta(
                img,
                texto,
                origen_px=(self.OX, self.OY),
                px_em=self.PX,
                avance_em=f.avance,
                caja_em=f.caja,
                tapa_em=tapa,
            )
            medidos.append(float(np.median(masas / f.area_de(texto))))
        cociente = medidos[1] / medidos[0]
        assert cociente == pytest.approx((6.5 / 5.0) ** 2, rel=0.05), (
            f"la mediana pasa de {medidos[0]:.4f} a {medidos[1]:.4f}: no sigue al área"
        )

    def test_las_manchas_se_cuentan_una_por_disco(self) -> None:
        img, centros = self._imagen()
        assert componentes_conexas(img) == len(centros)

    def test_el_nivel_de_fondo_es_el_panel_y_no_el_cero(self) -> None:
        """El texto se compone contra el panel OPACO —la RHI no mezcla alfa—. Con
        un suelo absoluto de 8, el panel entero (≈48/255) contaba como tinta: las
        manchas salían 1 y el fondo dominaba los centroides."""
        img, _ = self._imagen()
        assert nivel_de_fondo(img) == pytest.approx(PANEL, abs=1.0)


class TestUmbralDeForma:
    """A1 y A2 medían con el mismo umbral y miden cosas distintas: A1 es un
    momento y quiere pesos blandos; A2 es TOPOLOGÍA, y la topología de una forma
    de campo de distancias está definida en cobertura 0,5."""

    def _dos_discos_con_puente(self) -> np.ndarray:
        img = _lienzo(60, 120)
        _disco(img, 40.0, 30.0, 10.0)
        _disco(img, 66.0, 30.0, 10.0)
        # Puente tenue: la cola del antialiasing entre dos glifos vecinos. Está
        # por encima del fondo pero muy por debajo de la tinta plena.
        img[28:33, 49:58, :3] = PANEL + 12
        return img

    def test_la_cola_del_antialiasing_no_une_dos_formas_separadas(self) -> None:
        assert componentes_conexas(self._dos_discos_con_puente()) == 2

    def test_control_con_el_umbral_de_fondo_si_las_une(self) -> None:
        """El control del anterior: con el umbral que había —cualquier cosa por
        encima del fondo— el puente cuenta como tinta y las dos formas salen como
        una. Es exactamente el modo de fallo que daba 5 manchas de 9."""
        img = self._dos_discos_con_puente()
        viejo = nivel_de_fondo(img) + 4.0
        assert componentes_conexas(img, suelo=viejo) == 1

    def test_el_umbral_cae_entre_el_panel_y_la_tinta(self) -> None:
        img, _ = _lienzo(60, 120), None
        _disco(img, 60.0, 30.0, 10.0)
        u = umbral_de_forma(img)
        assert PANEL < u < TINTA


# -- extremo a extremo, con GPU -----------------------------------------------


@pytest.mark.window
@pytest.mark.gpu
class TestCriterioAConGpu:
    """Lo que exige ventana. **El CI por defecto lo salta**, que es el riesgo que
    el diseño declara: un criterio falsable que no se ejecuta. Se corre con
    `check.ps1 -Hardware`.

    Umbrales: A1 medido 0,69–0,91 px sobre tres cadenas y tres cuerpos —el panel
    había predicho por simulación independiente un suelo de 0,70–1,06—, y A3
    medido 0,048–0,090. Los límites de aquí dejan margen sobre esos números.
    """

    TEXTO = "SIM 1.07 MS"
    OX, OY = 20.0, 40.0
    CUERPOS = (16, 24, 32)

    @staticmethod
    def _arnes():
        from engine.core import EngineConfig, GcPolicy, RunMode
        from engine.platform import WindowConfig
        from engine.render import OffscreenTarget, TextOverlayFeature
        from engine.rhi import DepthAttachment, TextureFormat, TextureUsage
        from engine.runtime import Engine

        ancho, alto = 800, 220
        PX_INICIAL = TestCriterioAConGpu.CUERPOS[0]
        engine = Engine(
            EngineConfig(app_name="texto-test", mode=RunMode.PERF, gc_policy=GcPolicy.ENGINE),
            window_config=WindowConfig(title="texto-test", width=ancho, height=alto),
            headless=False,
        )
        # UN SOLO overlay para los tres cuerpos, y el cuerpo se cambia en
        # caliente. El arnes anterior creaba uno por cuerpo --tres `Fuente`, tres
        # atlas construidos-- que es literalmente la NEGACION del criterio E, y
        # aun asi el test pasaba, porque leia `generaciones_atlas` de un solo
        # overlay y el motor llama a `build()` una vez por feature: valia 1 por
        # construccion.
        ov = TextOverlayFeature(engine.gfx, ancho=ancho, alto=alto, px_em=PX_INICIAL)
        engine.add_feature(ov)
        overlays = {px: ov for px in TestCriterioAConGpu.CUERPOS}
        engine.start(scene=lambda w: None)
        destino = OffscreenTarget(
            engine.gfx, width=ancho, height=alto, format=engine.gfx.surface_format, label="texto"
        )
        prof = engine.gfx.create_texture(
            width=ancho,
            height=alto,
            format=TextureFormat.DEPTH32_FLOAT,
            usage=TextureUsage.RENDER_TARGET,
            label="texto-prof",
        )

        def dibujar(px: int, emitir) -> tuple[np.ndarray, int]:
            ov.px_em = px
            img, draws = None, 0
            for _ in range(4):
                ov.limpiar()
                ov.panel_rect(0, 0, ancho, alto)
                emitir(ov)
                frame = engine.gfx.begin_frame()
                if frame is None:
                    continue
                ov.extract(frame)
                paso = frame.render_pass(
                    colors=(destino.attachment(),),
                    depth=DepthAttachment(texture=prof),
                    label="texto",
                )
                ov.render(paso)
                paso.end()
                frame.finish()
                img, draws = destino.read().copy(), frame.draws
            return img, draws

        return engine, overlays, dibujar

    def test_el_texto_sano_pasa_las_tres_clausulas(self) -> None:
        f = Fuente()
        engine, _, dibujar = self._arnes()
        try:
            for px in self.CUERPOS:
                img, _ = dibujar(px, lambda ov: ov.label(self.OX, self.OY, self.TEXTO))
                r = criterio_a(img, self.TEXTO, f, origen_px=(self.OX, self.OY), px_em=px)
                assert r["a1_px"] <= 1.5, f"A1 {r['a1_px']:.3f} px a {px} px/em"
                assert r["a2_ok"], f"A2 {r['a2_manchas']}/{r['a2_esperadas']} a {px} px/em"
                assert r["a3_masa"] <= 0.20, f"A3 {r['a3_masa']:.4f} a {px} px/em"
                assert r["glifos_sin_tinta"] == 0
        finally:
            engine.close()

    def test_un_glifo_cambiado_lo_caza_A3_y_solo_A3(self) -> None:
        """El punto ciego, medido de punta a punta. `0` y `O` difieren en una
        diagonal entera, pero sus centroides coinciden y ambos son de una pieza:
        A1 da cociente 1,00× y A2 sale 9/9 en los tres cuerpos. Sin A3 el
        criterio no podía fallar ante un glifo equivocado."""
        f = Fuente()
        engine, _, dibujar = self._arnes()
        try:
            for px in self.CUERPOS:
                sana, _ = dibujar(px, lambda ov: ov.label(self.OX, self.OY, self.TEXTO))
                mala, _ = dibujar(px, lambda ov: ov.label(self.OX, self.OY, "SIM 1.O7 MS"))
                r0 = criterio_a(sana, self.TEXTO, f, origen_px=(self.OX, self.OY), px_em=px)
                r1 = criterio_a(mala, self.TEXTO, f, origen_px=(self.OX, self.OY), px_em=px)
                assert r1["a1_px"] == pytest.approx(r0["a1_px"], rel=0.02), "A1 no debería verlo"
                assert r1["a2_ok"], "A2 tampoco debería verlo: ambos son de una pieza"
                assert r1["a3_masa"] / r0["a3_masa"] >= 2.5, (
                    f"A3 {r1['a3_masa'] / r0['a3_masa']:.2f}× a {px} px/em: debería cazarlo"
                )
        finally:
            engine.close()

    def test_apretar_el_avance_hasta_fundir_los_glifos_lo_caza_A2(self) -> None:
        """La demostración de que A2 puede fallar. Al hueco de operación —3,28 px
        a 16 px/em— sale 9/9; a 0,25 px de hueco los glifos se funden y lo caza.
        A hueco negativo el estadístico deja de ser monótono, así que A2 vale
        como control de fusión y no como medida continua de apretado."""
        f = Fuente()
        engine, _, dibujar = self._arnes()

        def apretado(k: float):
            return lambda ov: [
                ov.label(self.OX + i * f.avance * 16 * k, self.OY, c)
                for i, c in enumerate(self.TEXTO)
                if c != " "
            ]

        try:
            sana, _ = dibujar(16, apretado(1.0))
            rota, _ = dibujar(16, apretado(0.78))
            f_ = f
            assert criterio_a(sana, self.TEXTO, f_, origen_px=(self.OX, self.OY), px_em=16)["a2_ok"]
            r = criterio_a(rota, self.TEXTO, f_, origen_px=(self.OX, self.OY), px_em=16)
            assert not r["a2_ok"], (
                f"A2 dio {r['a2_manchas']}/{r['a2_esperadas']} con los glifos juntos"
            )
        finally:
            engine.close()

    def test_un_solo_draw_y_un_solo_atlas(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Criterios B y E, contados donde de verdad se construyen los atlas.

        El observable de E es «se construyó **exactamente una** vez»:
        `regeneraciones == 0` lo satisface también un atlas que no se construye
        nunca, y ese sistema entrega texto invisible. Pero leer
        `generaciones_atlas` de UN overlay tampoco vale: el motor llama a
        `build()` una vez por feature, así que ese contador da 1 por
        construcción. Aquí se cuentan las llamadas reales a `construir_atlas` de
        **cualquier** `Fuente`, y se dibujan los tres cuerpos con el mismo atlas.
        """
        llamadas = []
        original = Fuente.construir_atlas

        def contando(self_, celda_px, **kw):
            llamadas.append(celda_px)
            return original(self_, celda_px, **kw)

        monkeypatch.setattr(Fuente, "construir_atlas", contando)
        engine, overlays, dibujar = self._arnes()
        try:
            for px in self.CUERPOS:
                _, draws = dibujar(px, lambda ov: ov.label(self.OX, self.OY, self.TEXTO))
                assert draws == 1, f"{draws} draws a {px} px/em"
            ov = overlays[24]
            assert len(llamadas) == 1, f"{len(llamadas)} atlas construidos: {llamadas}"
            assert ov.generaciones_atlas == 1
            # panel + los glifos no vacíos, y nada más: los espacios no se emiten.
            esperadas = 1 + sum(1 for c in self.TEXTO if c != " ")
            assert ov.instancias == esperadas
            # El motor lee `instances`, no `instancias`. Sin este assert el
            # contador que publica el slice puede quedarse en cero sin que nadie
            # se entere, y con el el sabotaje (iii) se vuelve invisible.
            assert ov.instances == esperadas
        finally:
            engine.close()
