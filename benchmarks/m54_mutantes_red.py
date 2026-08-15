"""Subsistema 54 — barrido de mutantes de la deuda de instrumento de la Fase 13.

Catorce mutantes destructivos: ocho sobre la maquinaria de acuse (NET-2), tres
sobre la mitad «generación» del mapa de identidad (ID-2) y tres sobre la frontera
del socket (NET-4). Se aplican de uno en uno, se corre la batería de red entera y
se apunta quién los caza.

Un mutante que sobrevive no es un defecto del producto: es un test que no
ejercita lo que dice ejercitar.

**Se ejecuta a mano y no va en el CI**, porque modifica el árbol y lo restaura:
meterlo en la batería significaría que un CI interrumpido deja el repositorio
mutado. La restauración va en un `finally`, y un `finally` no sobrevive a un
Ctrl-C en el sitio equivocado.

    .venv\\Scripts\\python.exe benchmarks/m54_mutantes_red.py

Quitando `tests/test_net_protocol.py` de la batería se reproduce lo que la
revisión de la Fase 13 midió: **siete de los ocho de NET-2 sobreviven al banco
de producto**, porque la maquinaria de acuse **no tiene consumidor**. Ese hueco
no lo cierra un test: lo cierra el subsistema 51.
"""

import pathlib
import subprocess
import sys

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PY = RAIZ / ".venv/Scripts/python.exe"
BATERIA = [
    "tests/test_net_protocol.py",
    "tests/test_net_identity.py",
    "tests/test_net_client.py",
    "tests/test_net_server.py",
    "tests/test_net_delta.py",
    "tests/test_net_wire.py",
    "tests/test_net_interest.py",
    "tests/test_net_bucle.py",
    "tests/test_net_barrido.py",
    "tests/test_net_acuse.py",
    "tests/test_net_producto.py",
    "tests/test_layering.py",
]

PROTOCOL = "src/engine/net/protocol.py"
IDENTITY = "src/engine/net/identity.py"
UDP = "src/engine/net/udp.py"
SERVER = "src/engine/net/server.py"
INTEREST = "src/engine/net/interest.py"
GRID = "src/engine/spatial/grid.py"

MUTANTES = [
    # -- NET-2: la maquinaria de acuse ------------------------------------
    (
        "NET2-1",
        "ack_bits() devuelve 0 siempre",
        PROTOCOL,
        "        bits = 0\n        for i in range(ACK_WINDOW):",
        "        bits = 0\n        for i in range(0):",
    ),
    (
        "NET2-2",
        "_absorb_acks no absorbe nada",
        PROTOCOL,
        "    if not header.acks_anything:\n        return []",
        "    if True:\n        return []",
    ),
    (
        "NET2-3",
        "acked_sequences ignora el mapa de bits",
        PROTOCOL,
        "    out.extend((header.ack - 1 - i) & 0xFFFF for i in range(ACK_WINDOW) if bits & (1 << i))",  # noqa: E501
        "    out.extend(())",
    ),
    (
        "NET2-4",
        "was_acked dice que si a todo",
        PROTOCOL,
        "        return (int(sequence) & 0xFFFF) in self._acked",
        "        return True",
    ),
    (
        "NET2-5",
        "latest_acked no devuelve nunca nada",
        PROTOCOL,
        "        if not self._acked:\n            return None",
        "        if True:\n            return None",
    ),
    (
        "NET2-6",
        "FLAG_ACK nunca se pone",
        PROTOCOL,
        "        base_flags = FLAG_ACK if self.started else 0",
        "        base_flags = 0",
    ),
    (
        "NET2-7",
        "sequence_newer compara con > a secas",
        PROTOCOL,
        "    return ((a > b) and (a - b <= SEQUENCE_HALF)) or ((a < b) and (b - a > SEQUENCE_HALF))",  # noqa: E501
        "    return a > b",
    ),
    (
        "NET2-8",
        "el mapa de acuse no viaja en la cabecera",
        PROTOCOL,
        "                ack_bits=acks,",
        "                ack_bits=0,",
    ),
    # -- ID-2: la mitad «generacion» --------------------------------------
    (
        "ID2-1",
        "net_id_of no comprueba la generacion",
        IDENTITY,
        "        if self._gen_by_index[index] != (int(entity) >> _INDEX_BITS):\n            return None",  # noqa: E501
        "        if False:\n            return None",
    ),
    (
        "ID2-2",
        "net_ids_of no comprueba la generacion",
        IDENTITY,
        "        casa = self._gen_by_index[idx] == (ent[dentro] >> _INDEX_BITS)",
        "        casa = np.ones(idx.size, dtype=bool)",
    ),
    (
        "ID2-3",
        "sync no ve morir a un slot reciclado",
        IDENTITY,
        "        muerto = enlazado & (~presente | (gen_ahora != self._gen_by_index))",
        "        muerto = enlazado & ~presente",
    ),
    # -- NET-4: la frontera del socket ------------------------------------
    (
        "NET4-1",
        "el socket queda BLOQUEANTE",
        UDP,
        "        self._socket.setblocking(False)",
        "        self._socket.setblocking(True)",
    ),
    (
        "NET4-2",
        "pump lee un datagrama por llamada, no hasta agotar",
        UDP,
        "            for handler in self._handlers:\n                handler(sender, datagram)\n            delivered += 1",  # noqa: E501
        "            for handler in self._handlers:\n                handler(sender, datagram)\n            return delivered + 1",  # noqa: E501
    ),
    (
        "NET4-3",
        "send no manda nada",
        UDP,
        "        self._socket.sendto(datagram, target)",
        "        pass",
    ),
    # -- 51: el acuse cableado (Fase 14) ----------------------------------
    (
        "ACU-1",
        "el servidor no anota que secuencias lleva cada tick",
        SERVER,
        "        if secuencias:\n            session.missing_of_tick[self.tick] = secuencias",
        "        if False:\n            session.missing_of_tick[self.tick] = secuencias",
    ),
    (
        "ACU-2",
        "un tick se da por bueno con el PRIMER acuse, sin exigir todas",
        SERVER,
        "            faltan.discard(seq)\n            if faltan:\n                continue",
        "            faltan.discard(seq)\n            if False:\n                continue",
    ),
    (
        "ACU-3",
        "la base puede RETROCEDER con un acuse reordenado",
        SERVER,
        "            if session.acked_tick is None or tick > session.acked_tick:",
        "            if True:",
    ),
    (
        "ACU-4",
        "los acuses solo se absorben si el mensaje era nuevo",
        SERVER,
        "            self._absorb_acks(session, header)",
        "            if message:\n                self._absorb_acks(session, header)",
    ),
    (
        "ACU-5",
        "el registro no se poda nunca",
        SERVER,
        "        if len(session.missing_of_tick) <= self.ack_horizon:\n            return",
        "        if True:\n            return",
    ),
    # -- 53: los bancos sobre el producto (Fase 14) -----------------------
    (
        "PRO-1",
        "el interes mete la posicion del cliente hacia dentro (ciego en el filo)",
        INTEREST,
        "    offsets, members, candidates = grid.within_radius(clients_xz, entities_xz, radius)",
        "    _dentro = np.clip(np.asarray(clients_xz, np.float32), radius, 240.0 - radius)\n"
        "    offsets, members, candidates = grid.within_radius(_dentro, entities_xz, radius)",
    ),
    (
        "PRO-2",
        "la consulta por radio se pasa de largo (radio al cuadrado mal)",
        GRID,
        "        r2 = np.float32(radius * radius)",
        "        r2 = np.float32(radius * radius * 1.02)",
    ),
]


def main() -> int:
    vivos = []
    for ident, que, ruta, antes, despues in MUTANTES:
        fichero = RAIZ / ruta
        original = fichero.read_text(encoding="utf8")
        if original.count(antes) != 1:
            print(f"  ANCLA MALA  {ident} · {que} ({original.count(antes)} coincidencias)")
            vivos.append(ident)
            continue
        try:
            fichero.write_text(original.replace(antes, despues), encoding="utf8", newline="")
            r = subprocess.run(
                [
                    str(PY),
                    "-m",
                    "pytest",
                    *BATERIA,
                    "-x",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "--no-header",
                    "-r",
                    "f",
                ],
                capture_output=True,
                text=True,
                cwd=RAIZ,
                timeout=300,
            )
        except subprocess.TimeoutExpired:
            # **Un mutante que CUELGA no es un mutante que sobrevive, y tampoco
            # uno cazado.** Casi siempre significa que el mutante está mal
            # escrito —ACU-1 empezó siendo un bucle infinito en vez de un defecto
            # semántico— así que se dice y se sigue, en vez de dejar que se lleve
            # el barrido entero por delante.
            print(f"  COLGADO     {ident} · {que}  <- mutante mal escrito, revisar")
            vivos.append(ident)
            continue
        finally:
            fichero.write_text(original, encoding="utf8", newline="")
        if r.returncode == 0:
            print(f"  SOBREVIVE   {ident} · {que}")
            vivos.append(ident)
        else:
            culpa = [ln for ln in r.stdout.splitlines() if ln.startswith("FAILED")]
            corto = culpa[0].split(" - ")[0].split("::")[-1] if culpa else "(sin FAILED)"
            print(f"  cazado      {ident} · {que}\n                 -> {corto}")

    print(f"\nSOBREVIVEN {len(vivos)} de {len(MUTANTES)}: {', '.join(vivos) or 'ninguno'}")
    return len(vivos)


if __name__ == "__main__":
    sys.exit(0 if main() >= 0 else 1)
