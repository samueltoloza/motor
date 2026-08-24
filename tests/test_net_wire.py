"""Banco del subsistema 48b de la Fase 13 — el formato de cable.

Aquí vive el **criterio C2**, reescrito por el panel. El sabotaje que declaraba
el diseño v1 —mandar `save()`— **aprueba los dos umbrales** si el banco no
importa `games.colonia`: 48 B de suelo y 20,0 B por entidad. Un sabotaje que
pasa el criterio no arbitra nada.

El sabotaje que sí rompe es **mandar `World.snapshot()` serializado**, que es lo
que un formato de cable «obvio» haría, y cuyo suelo fijo el panel midió en
**319.200 B** — 312 veces el kibibyte que C2 permite.
"""

import io
import pickle

import numpy as np
import pytest

from engine.ecs import World, component, f32, u32
from engine.net import FieldSpec, WireError, WireSchema, apply_packet
from engine.net.wire import WIRE_HEADER, WIRE_VERSION

#: El esquema de la colonia, que es la escena que existe. Los tamaños de C2 se
#: miden sobre él y no sobre uno inventado para que salgan las cuentas.
ESQUEMA = WireSchema(
    [
        FieldSpec("pos", "float32", width=3),
        FieldSpec("accion", "uint8"),
        FieldSpec("fatiga", "float16"),
        FieldSpec("carga", "float16"),
        FieldSpec("objetivo", "uint32"),
    ]
)

#: Los umbrales que C2 declara.
C2_BYTES_POR_ENTIDAD = 60
C2_SUELO_FIJO = 1024


@component
class Pos:
    x: f32
    y: f32


@component
class Agente:
    accion: u32


def _columnas(n: int, rng=None):
    rng = rng or np.random.default_rng(3)
    return {
        "pos": rng.uniform(-100.0, 100.0, (n, 3)).astype(np.float32),
        "accion": rng.integers(0, 4, n, dtype=np.uint8),
        "fatiga": rng.random(n, dtype=np.float32).astype(np.float16),
        "carga": rng.random(n, dtype=np.float32).astype(np.float16),
        "objetivo": rng.integers(0, 10_000, n, dtype=np.uint32),
    }


class TestEsquema:
    def test_un_esquema_sin_campos_se_rechaza(self) -> None:
        with pytest.raises(WireError, match="no replica nada"):
            WireSchema([])

    def test_campos_repetidos_se_rechazan(self) -> None:
        with pytest.raises(WireError, match="repetidos"):
            WireSchema([FieldSpec("x"), FieldSpec("x")])

    def test_un_tipo_que_no_esta_en_el_cable_se_rechaza(self) -> None:
        with pytest.raises(WireError, match="no está en el cable"):
            FieldSpec("x", "complex128")

    def test_escala_cero_se_rechaza(self) -> None:
        """Dividir por cero al leer borraría el campo, y el paquete se
        decodificaría sin error."""
        with pytest.raises(WireError, match="borraría"):
            FieldSpec("x", "int16", scale=0.0)


class TestIdaYVuelta:
    def test_va_y_vuelve_sin_perder_nada(self) -> None:
        cols = _columnas(500)
        ids = np.arange(1, 501, dtype=np.uint32)
        paquete = ESQUEMA.unpack(ESQUEMA.pack(ids, cols, tick=77))
        assert paquete.tick == 77 and not paquete.baseline
        assert np.array_equal(paquete.net_ids, ids)
        assert np.array_equal(paquete.columns["pos"], cols["pos"])
        assert np.array_equal(paquete.columns["accion"], cols["accion"])
        assert np.array_equal(paquete.columns["objetivo"], cols["objetivo"])

    def test_un_paquete_vacio_es_legal(self) -> None:
        """Un tick en que nadie ve nada no es un error: es un tick tranquilo."""
        ids = np.zeros(0, dtype=np.uint32)
        cols = {
            f.name: np.zeros((0, f.width) if f.width > 1 else 0, f.dtype) for f in ESQUEMA.fields
        }
        paquete = ESQUEMA.unpack(ESQUEMA.pack(ids, cols))
        assert paquete.net_ids.size == 0

    def test_la_marca_de_foto_completa_viaja(self) -> None:
        cols = _columnas(10)
        ids = np.arange(1, 11, dtype=np.uint32)
        assert ESQUEMA.unpack(ESQUEMA.pack(ids, cols, baseline=True)).baseline

    def test_falta_un_campo_y_se_rechaza(self) -> None:
        """Mandarlo sin él dejaría al receptor con los campos corridos."""
        cols = _columnas(10)
        del cols["carga"]
        with pytest.raises(WireError, match="campos corridos"):
            ESQUEMA.pack(np.arange(1, 11, dtype=np.uint32), cols)

    def test_una_columna_con_otra_forma_se_rechaza(self) -> None:
        cols = _columnas(10)
        cols["pos"] = cols["pos"][:, :2]
        with pytest.raises(WireError, match="forma"):
            ESQUEMA.pack(np.arange(1, 11, dtype=np.uint32), cols)

    def test_otra_version_se_rechaza(self) -> None:
        """Un cliente viejo aplicando un paquete nuevo no da error: da un mundo
        con los campos corridos."""
        cols = _columnas(10)
        datos = ESQUEMA.pack(np.arange(1, 11, dtype=np.uint32), cols)
        otro = WireSchema(ESQUEMA.fields, version=WIRE_VERSION + 1)
        with pytest.raises(WireError, match="versión"):
            otro.unpack(datos)

    def test_un_paquete_ajeno_se_rechaza(self) -> None:
        with pytest.raises(WireError, match="magic"):
            ESQUEMA.unpack(b"\x00" * 32)

    def test_bytes_de_sobra_se_rechazan(self) -> None:
        """Sobrar bytes significa que el emisor y el esquema no dicen lo mismo,
        y seguir adelante daría valores plausibles y falsos."""
        cols = _columnas(4)
        datos = ESQUEMA.pack(np.arange(1, 5, dtype=np.uint32), cols)
        with pytest.raises(WireError, match="sobran"):
            ESQUEMA.unpack(datos + b"xxxx")


class TestCuantizacion:
    def test_int16_con_escala_da_centimetros(self, capsys) -> None:
        """`int16` con escala 100 replica metros con centímetro de resolución en
        2 B. `float16` cuesta lo mismo y su paso **crece con la magnitud**: a
        1.000 m ya vale 0,5 m."""
        esquema = WireSchema([FieldSpec("pos", "int16", width=3, scale=100.0)])
        rng = np.random.default_rng(1)
        pos = rng.uniform(-300.0, 300.0, (2000, 3)).astype(np.float32)
        vuelto = esquema.unpack(esquema.pack(np.arange(2000, dtype=np.uint32), {"pos": pos}))
        error_int = float(np.abs(vuelto.columns["pos"] - pos).max())
        error_f16 = float(np.abs(pos.astype(np.float16).astype(np.float32) - pos).max())
        with capsys.disabled():
            print(
                f"\n48b/cuantizacion - 2 B por componente, posiciones en +-300 m\n"
                f"  int16 con escala 100: error maximo {error_int * 100:.4f} cm\n"
                f"  float16:              error maximo {error_f16 * 100:.4f} cm"
            )
        assert error_int <= 0.01, "el int16 con escala 100 tiene que dar centímetro"
        assert error_f16 > error_int, "si el float16 no fuera peor, la escala sobraría"


class TestScratch:
    def test_el_bloque_de_scratch_va_y_vuelve(self) -> None:
        """Lo impone C9: replicar solo el ECS deja al cliente divergiendo
        0,700023 m, y con el scratch, 0,000000 m exactos."""
        bloque = {
            "games.colonia.gameplay": {
                "destinos": np.linspace(0, 1, 64, dtype=np.float32),
                "turno": np.array([7], dtype=np.int64),
            },
            "otro.modulo": {"marca": np.zeros((3, 4), dtype=np.uint8)},
        }
        cols = _columnas(10)
        datos = ESQUEMA.pack(np.arange(1, 11, dtype=np.uint32), cols, scratch=bloque)
        vuelto = ESQUEMA.unpack(datos).scratch
        assert set(vuelto) == set(bloque)
        for modulo, piezas in bloque.items():
            for nombre, arr in piezas.items():
                assert np.array_equal(vuelto[modulo][nombre], arr)
                assert vuelto[modulo][nombre].dtype == arr.dtype
                assert vuelto[modulo][nombre].shape == arr.shape

    def test_los_bytes_no_dependen_del_orden_de_los_modulos(self) -> None:
        """Dos servidores con los mismos módulos cargados en otro orden tienen
        que producir los mismos bytes, o cualquier comparación byte a byte
        —incluido el checksum de una partida— deja de valer."""
        a = {"z.mod": {"x": np.zeros(4, np.float32)}, "a.mod": {"y": np.ones(2, np.uint8)}}
        b = {"a.mod": {"y": np.ones(2, np.uint8)}, "z.mod": {"x": np.zeros(4, np.float32)}}
        ids = np.zeros(0, dtype=np.uint32)
        cols = {
            f.name: np.zeros((0, f.width) if f.width > 1 else 0, f.dtype) for f in ESQUEMA.fields
        }
        assert ESQUEMA.pack(ids, cols, scratch=a) == ESQUEMA.pack(ids, cols, scratch=b)

    def test_un_tipo_que_no_cabe_en_el_cable_se_rechaza(self) -> None:
        cols = _columnas(2)
        malo = {"m": {"x": np.zeros(2, dtype=np.complex128)}}
        with pytest.raises(WireError, match="no está en el cable"):
            ESQUEMA.pack(np.arange(1, 3, dtype=np.uint32), cols, scratch=malo)


class TestC2:
    """**Criterio C2 de la Fase 13.** El cable es lineal y no hereda lastre."""

    @staticmethod
    def _mundo_colonia(n: int) -> World:
        """**La escena real, no una de juguete.**

        Medir el sabotaje sobre dos componentes inventados da 44,08 B/agente y
        745 B de suelo: pasa los dos umbrales y el criterio no arbitra. Sobre la
        colonia —cinco componentes, que es lo que un juego tiene— el mismo
        sabotaje da 62,28 B/agente y 1.827 B de suelo, y sí separa. La escena es
        parte del criterio.
        """
        import games.colonia.gameplay as g

        rng = np.random.default_rng(3)
        recursos = max(int(n * 0.4), 8)
        w = World()
        w.spawn_batch(
            n,
            g.Pos(xyz=rng.uniform(-100.0, 100.0, (n, 3)).astype(np.float32)),
            g.Agente(
                accion=np.zeros(n, np.uint8),
                fatiga=np.zeros(n, np.float32),
                carga=np.zeros(n, np.float32),
                objetivo=np.full(n, g.SIN_OBJETIVO, np.uint32),
                cerca=np.ones(n, np.float32),
            ),
            g.Material(slot=np.zeros(n, np.uint32)),
        )
        w.spawn_batch(
            recursos,
            g.Pos(xyz=rng.uniform(-100.0, 100.0, (recursos, 3)).astype(np.float32)),
            g.Recurso(
                cantidad=np.full(recursos, 12.0, np.float32),
                plazas=np.full(recursos, 3, np.uint8),
            ),
        )
        w.spawn(g.Colonia(almacenado=0.0, recolecciones=0, frame=0))
        return w

    @staticmethod
    def _pickled(obj) -> int:
        buffer = io.BytesIO()
        pickle.dump(obj, buffer, protocol=pickle.HIGHEST_PROTOCOL)
        return buffer.tell()

    def test_los_bytes_por_entidad_son_lineales(self, capsys) -> None:
        medidas = []
        for n in (1_000, 10_000, 20_000):
            cols = _columnas(n)
            ids = np.arange(1, n + 1, dtype=np.uint32)
            total = len(ESQUEMA.pack(ids, cols))
            medidas.append((n, total, (total - ESQUEMA.fixed_overhead) / n))
        with capsys.disabled():
            print(
                f"\nC2 - bytes por entidad replicada (umbral {C2_BYTES_POR_ENTIDAD} B)\n"
                + "\n".join(
                    f"  {n:>6,} entidades: {total:>9,} B  ->  {por:.2f} B/entidad"
                    for n, total, por in medidas
                )
                + f"\n  declarado por el esquema: {ESQUEMA.bytes_per_entity} B/entidad"
                + f"\n  margen sobre el umbral:   "
                f"{C2_BYTES_POR_ENTIDAD - ESQUEMA.bytes_per_entity} B"
            )
        for n, _total, por in medidas:
            assert por <= C2_BYTES_POR_ENTIDAD, f"{por:.2f} B/entidad con {n} entidades"
        # **Lineal de verdad**: el coste por entidad no puede depender de cuántas
        # haya, o el formato tendría un término que crece y a 20.000 se nota.
        assert max(p for _, _, p in medidas) - min(p for _, _, p in medidas) < 0.01

    def test_el_suelo_fijo_cabe_en_un_kibibyte(self, capsys) -> None:
        ids = np.zeros(0, dtype=np.uint32)
        cols = {
            f.name: np.zeros((0, f.width) if f.width > 1 else 0, f.dtype) for f in ESQUEMA.fields
        }
        vacio = len(ESQUEMA.pack(ids, cols))
        with capsys.disabled():
            print(
                f"\nC2/suelo - paquete sin entidades ni scratch\n"
                f"  {vacio} B (umbral {C2_SUELO_FIJO} B) · cabecera {WIRE_HEADER.size} B"
            )
        assert vacio <= C2_SUELO_FIJO
        assert vacio == ESQUEMA.fixed_overhead

    def test_el_sabotaje_de_mandar_el_snapshot_no_cabe(self, capsys) -> None:
        """**El sabotaje declarado de C2**, medido sobre la escena real.

        Separa por las dos mitades, pero con márgenes muy distintos, y eso hay
        que decirlo: el suelo lo descalifica con holgura y los bytes por entidad
        por los pelos.
        """
        suelo = self._pickled(self._mundo_colonia(1).snapshot())
        por_entidad = [
            (n, self._pickled(self._mundo_colonia(n).snapshot()) / n) for n in (1_000, 10_000)
        ]
        cable = ESQUEMA.bytes_per_entity
        with capsys.disabled():
            print(
                f"\nC2/sabotaje - mandar World.snapshot() serializado (escena real)\n"
                f"  suelo con UN agente: {suelo:,} B contra {C2_SUELO_FIJO} B  ->  "
                f"{suelo / C2_SUELO_FIJO:.2f}x el umbral\n"
                + "\n".join(
                    f"  {n:>6,} agentes: {por:.2f} B/entidad contra "
                    f"{C2_BYTES_POR_ENTIDAD}  ->  {por / C2_BYTES_POR_ENTIDAD:.2f}x"
                    for n, por in por_entidad
                )
                + f"\n  el formato de cable: {ESQUEMA.fixed_overhead} B de suelo y "
                f"{cable} B/entidad  ->  {por_entidad[-1][1] / cable:.2f}x mejor"
            )
        assert suelo > C2_SUELO_FIJO
        assert all(por > C2_BYTES_POR_ENTIDAD for _n, por in por_entidad), (
            "el snapshot cabe en el umbral por entidad: esa mitad de C2 no separa"
        )

    def test_la_escena_de_juguete_NO_hace_arbitrar_a_C2(self, capsys) -> None:
        """**La escena es parte del criterio, y aquí está el número.**

        Con dos componentes inventados, el sabotaje aprueba los dos umbrales y
        C2 no verifica nada. No es un test del motor: es la prueba de que medir
        C2 sobre una escena cómoda lo desactiva, para que nadie lo haga.
        """
        w = World()
        w.spawn_batch(
            1_000,
            Pos(x=np.zeros(1_000, np.float32), y=np.zeros(1_000, np.float32)),
            Agente(accion=np.zeros(1_000, np.uint32)),
        )
        por_entidad = self._pickled(w.snapshot()) / 1_000
        chico = World()
        chico.spawn(Pos(x=1.0, y=2.0), Agente(accion=0))
        suelo = self._pickled(chico.snapshot())
        with capsys.disabled():
            print(
                f"\nC2/la escena decide - el MISMO sabotaje sobre dos componentes\n"
                f"  suelo: {suelo:,} B contra {C2_SUELO_FIJO}  ->  PASA\n"
                f"  por entidad: {por_entidad:.2f} B contra {C2_BYTES_POR_ENTIDAD}  ->  PASA\n"
                f"  sobre la colonia el mismo sabotaje suspende las dos"
            )
        assert suelo <= C2_SUELO_FIJO and por_entidad <= C2_BYTES_POR_ENTIDAD, (
            "si el sabotaje suspendiera también con la escena de juguete, esta advertencia sobraría"
        )

    #: El sabotaje de la v1 se mide en **subproceso limpio**, y no es un detalle
    #: de montaje: el panel dijo que `save()` aprueba los umbrales «si el banco
    #: no importa `games.colonia`», y eso es literal. Con la colonia importada su
    #: scratch entra en el fichero y `save()` pasa de 48 B a **787.149 B**.
    #:
    #: O sea que el veredicto de aquel criterio **dependía del orden de los
    #: imports del banco**, que es peor que un criterio que no arbitra: es uno
    #: que arbitra distinto según qué test corriera antes.
    GUION_SAVE = (
        "import sys, tempfile; from pathlib import Path;"
        "sys.path[:0] = ['src'];"
        "from engine.ecs import World, component, f32, u32;"
        "from engine.serial import save;"
        "Pos = component(type('Pos', (), {'__annotations__': {'x': f32, 'y': f32}}));"
        "w = World(); w.spawn(Pos(x=1.0, y=2.0));"
        "print(save(w, Path(tempfile.mkdtemp()) / 'p.msave'))"
    )

    def test_el_sabotaje_que_declaraba_la_v1_NO_arbitraba(self, capsys) -> None:
        """`save()` sobre un mundo mínimo aprueba el umbral de suelo.

        No es un test del motor: es la prueba de que aquel sabotaje no separaba,
        para que nadie vuelva a proponerlo sin ver el número.
        """
        import subprocess
        import sys as _sys

        limpio = int(
            subprocess.run(
                [_sys.executable, "-c", self.GUION_SAVE],
                capture_output=True,
                text=True,
                check=True,
            ).stdout.strip()
        )
        # Y el mismo `save()` con la colonia ya importada, que es lo que pasa en
        # este mismo fichero unos tests más arriba.
        import tempfile
        from pathlib import Path

        from engine.serial import save

        chico = World()
        chico.spawn(Pos(x=1.0, y=2.0), Agente(accion=0))
        sucio = save(chico, Path(tempfile.mkdtemp()) / "p.msave")
        with capsys.disabled():
            print(
                f"\nC2/el sabotaje que declaraba la v1 - save() de un mundo minimo\n"
                f"  en subproceso LIMPIO:        {limpio:,} B  ->  "
                f"{'PASA el umbral' if limpio <= C2_SUELO_FIJO else 'no pasa'} "
                f"(umbral {C2_SUELO_FIJO} B)\n"
                f"  con games.colonia importada: {sucio:,} B  ->  no pasa\n"
                f"  el veredicto de aquel criterio lo decidia el orden de los imports"
            )
        assert limpio <= C2_SUELO_FIJO, (
            "si `save()` no cupiera en el suelo ni en subproceso limpio, el "
            "sabotaje de la v1 habría arbitrado y esta explicación sobraría"
        )
        assert sucio > limpio * 100, (
            "el scratch de la colonia tiene que ser lo que dispara el tamaño: si "
            "no, la explicación de por qué el criterio era inestable no se sostiene"
        )


class TestCable6RangoDelCable:
    """CABLE-6: un valor que no cabe en el tipo **envolvía en silencio**.

    Estaba dentro de un lote de 19 hallazgos que la Fase 19 cerró «aceptando el
    riesgo» sin mirar dentro; su propia revisión adversarial lo sacó y lo midió.

    `astype` a un entero no lanza, no avisa y no cuenta: envuelve. Con el esquema
    **exacto** de la colonia —`int16` con `scale=100`, o sea ±327,67 m— eso daba
    **400,00 m → −255,36 m** y **5.000 → −242,88**. El cliente recibía una
    posición perfectamente formada a 655 metros de donde debía estar.

    Latente solo porque el mundo de la colonia es ±110 m. Cualquier juego con un
    mundo mayor que el rango del campo corrompía posiciones desde el primer frame.
    """

    ESQ = WireSchema([FieldSpec("pos", "int16", width=3, scale=100.0)])

    def _pack(self, x: float):
        pos = np.array([[x, 0.0, 0.0]], dtype=np.float32)
        return self.ESQ.pack(np.array([1], dtype=np.uint32), {"pos": pos}, tick=0, baseline=True)

    @pytest.mark.parametrize("x", [400.0, -400.0, 5000.0, 32768.0])
    def test_un_valor_que_no_cabe_LANZA_en_vez_de_envolver(self, x: float) -> None:
        with pytest.raises(WireError, match="fuera del rango"):
            self._pack(x)

    @pytest.mark.parametrize("x", [0.0, 100.0, 327.0, -327.0])
    def test_lo_que_SI_cabe_sigue_pasando(self, x: float) -> None:
        """El otro lado, y el que más daño haría si fallara: una guarda demasiado
        estrecha rompería a todos los juegos que hoy funcionan."""
        datos = self._pack(x)
        estado = apply_packet({}, self.ESQ.unpack(datos), self.ESQ)
        assert abs(float(np.asarray(estado[1]["pos"])[0]) - x) <= 0.01

    def test_el_mensaje_dice_QUE_HACER(self) -> None:
        """Un error que solo dice «fuera de rango» deja al llamante adivinando
        entre ampliar el tipo, bajar la escala o recortar el mundo."""
        with pytest.raises(WireError) as exc:
            self._pack(400.0)
        mensaje = str(exc.value)
        assert "int16" in mensaje and "scale=100" in mensaje
        assert "EN SILENCIO" in mensaje
