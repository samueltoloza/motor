"""Campaña de mutantes de la Fase 15 — los defectos que los criterios deben cazar.

    .venv/Scripts/python.exe benchmarks/m58_mutantes_sesion.py

## Por qué existe

La revisión adversarial de esta fase midió que **los cinco criterios nuevos
aprobaban el código sin el mecanismo que existían para medir**. El caso más
claro: poner `outgoing_token = 0` —la ficha desaparece del cable— dejaba la
batería de red entera en `rc = 0` con cero fallos.

Un criterio que no distingue el código bueno del roto no es un criterio. La única
forma de saberlo es **romper el código a propósito y comprobar que el banco lo
nota**, y eso es lo que corre aquí. Cada mutante es un fallo concreto que el
código podría cometer, no una variación aleatoria.

## Las tres trampas que este arnés evita, y las tres costaron una medición

1. **El `.pth` del entorno apunta al `src` principal con ruta ABSOLUTA.** Sin
   `PYTHONPATH` al `src` de la copia, el mutante no se importa y el banco mide el
   árbol sano. Es lo que dio 0/2/4 fallos en tres corridas del mismo commit en la
   Fase 14.
2. **`git worktree add HEAD` saca el ÚLTIMO COMMIT, no el árbol de trabajo.** La
   primera corrida de esta campaña dio «no aplica» en los doce mutantes por eso.
   Se vuelca `src/`, `tests/`, `benchmarks/` y `games/` encima.
3. **El control inocuo.** Sin un mutante que NO debe morir, un arnés roto —que
   falle con todo— se lee como cobertura perfecta.

## Lo que la primera corrida encontró

Tres arreglos de esta fase —la fuga de fichas, la colisión de pruebas y la
reconexión del cliente— **sobrevivieron**: el código estaba arreglado y el test
no estaba escrito. Sin esta campaña habrían entrado en el informe como cerrados,
que es exactamente la forma de NET-2 en la Fase 13.
"""

import os
import pathlib
import re
import shutil
import subprocess
import tempfile

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PY = RAIZ / ".venv" / "Scripts" / "python.exe"

#: Los bancos que tienen que cazar a los mutantes. No es la batería entera: se
#: nombran los que declaran los criterios, para que un mutante que muera lo haga
#: por el criterio que le toca y no por un test de otra cosa.
BANCOS = [
    "tests/test_net_sesion.py",
    "tests/test_net_acuse.py",
    "tests/test_net_client.py",
    "tests/test_net_producto.py",
    "tests/test_publicabilidad.py",
]

#: `nombre -> (fichero, texto original, texto mutado)`. El original tiene que
#: aparecer **exactamente una vez**; si no, el mutante se declara NO APLICA en
#: vez de mutar algo distinto de lo que dice su nombre.
MUTANTES = {
    # El que la revisión midió en rc=0 con cero fallos: la prueba desaparece del
    # cable y nadie se entera.
    "ficha-cero": (
        "src/engine/net/client.py",
        "self.connection.outgoing_token = self.connection.incoming_proof",
        "self.connection.outgoing_token = 0",
    ),
    # La ficha existe pero es siempre la misma: fabricable tras verla una vez.
    "ficha-constante": (
        "src/engine/net/protocol.py",
        "raw = secrets.token_bytes(4 * len(chunks))",
        'raw = b"\\x07\\x00\\x00\\x00" * len(chunks)',
    ),
    # ACU-1 de la Fase 14: el acuse de cabecera vuelve a decidir la base, o sea
    # dos autoridades sobre `acked_tick` y ganando la que el cliente escribe.
    "acu-1-resucitado": (
        "src/engine/net/server.py",
        "if session.delivered_tick is None or tick > session.delivered_tick:\n"
        "                session.delivered_tick = tick",
        "if session.acked_tick is None or tick > session.acked_tick:\n"
        "                session.acked_tick = tick",
    ),
    # La prueba se toma de un fragmento suelto: vuelve el ataque de tirar trozos,
    # que a 5.000 entidades costaba el 1,4 % del tráfico.
    "prueba-por-fragmento": (
        "src/engine/net/protocol.py",
        "self.incoming_proof = self.reassembler.last_proof",
        "self.incoming_proof = int(header.token)",
    ),
    # N4: la sesión vuelve a indexarse por dirección, que es el código de antes
    # del 58 y el que la Fase 14 midió en 0 de 198 órdenes aceptadas.
    "sesion-por-direccion": (
        "src/engine/net/server.py",
        "session = self._by_id.get(header.connection_id) if header.connection_id else None",
        "session = self._sessions.get(source)",
    ),
    # El saludo vuelve a ser un generador: cada datagrama sin sesión abre una.
    "saludo-generador": (
        "src/engine/net/server.py",
        "existing = self._sessions.get(source)",
        "existing = None",
    ),
    # La poda de pruebas vuelve detrás del `return` temprano: 344 MiB/hora con 50
    # clientes, y con el disparador invertido —fuga solo si la conexión va bien—.
    "fuga-de-fichas": (
        "src/engine/net/server.py",
        "horizon = self.tick - self.ack_horizon\n"
        "        for token in [f for f, tk in session.tick_of_token.items() if tk < horizon]:\n"
        "            del session.tick_of_token[token]\n"
        "        if len(session.missing_of_tick) <= self.ack_horizon:\n"
        "            return",
        "if len(session.missing_of_tick) <= self.ack_horizon:\n            return",
    ),
    # La reconexión desaparece: tras un corte el cliente se queda mudo para
    # siempre. Es la regresión que el 58 introdujo contra su propio padre.
    "sin-reconexion": (
        "src/engine/net/client.py",
        "        if self._silence >= self.reconnect_after:\n"
        "            return self._reconnect(tick)",
        "        if False:\n            return self._reconnect(tick)",
    ),
    # La colisión de pruebas vuelve a pisar: un acuse retrasado legítimo confirma
    # un tick que no se aplicó, con 33 ticks de adelanto medidos.
    "colision-pisa": (
        "src/engine/net/server.py",
        "if proof == 0 or proof in session.tick_of_token:\n"
        "            session.tick_of_token.pop(proof, None)\n"
        "            session.token_collisions += 1\n"
        "            return\n"
        "        session.tick_of_token[proof] = self.tick",
        "session.tick_of_token[proof] = self.tick",
    ),
    # **El mutante que la revisión coló**: umbral por absoluto en milisegundos. El
    # banco imprimía «N2a: SUPERADO» aprobando por milisegundos mientras el test
    # de N1 pasaba 6 de 6 sin tocar.
    "n1-umbral-por-absoluto": (
        "benchmarks/m56_diff.py",
        "UMBRAL = 0.60\n",
        "UMBRAL = 8.0\n",
    ),
    # Y el mismo hueco por el otro lado: un banco que publica veredicto y no
    # declara contra qué compara.
    "n1-sin-declarar": (
        "benchmarks/m57_lote_con_marcado.py",
        "PUERTAS = {",
        "NO_PUERTAS = {",
    ),
    # **P8 de la Fase 16: el indulto de autoservicio.** La revision colo una
    # puerta NUEVA por absoluto declarandola en el registro con motivo y fecha, y
    # paso 25 tests con EXIT = 0. Hoy el registro solo admite las cuatro de la
    # Fase 15, asi que la quinta entrada tiene que morir.
    "p8-indulto": (
        "tests/test_publicabilidad.py",
        "SALIDAS_MINIMAS = 2",
        "SALIDAS_MINIMAS = 2\n"
        'ABSOLUTOS_HEREDADOS["UMBRAL_NUEVO"] = {\n'
        '    "fichero": "benchmarks/m56_diff.py",\n'
        '    "constante": "UMBRAL",\n'
        '    "salida": "cociente",\n'
        '    "denominador": "ninguno, pero suena bien",\n'
        '    "fase": 16,\n'
        '    "nota": "declarada con motivo y fecha, como pide el proceso",\n'
        "}",
    ),
    # Y el otro lado: **retirar** una puerta del registro. El registro es monotono
    # hacia abajo --encoger es legitimo, es lo que pasa cuando una se arregla--,
    # asi que esto NO debe morir y sirve de segundo control.
    "CONTROL-p8-encoge": (
        "tests/test_publicabilidad.py",
        "#: Lo que P8 exige resolver **en esta fase**. Declarado antes de medir.\n"
        "SALIDAS_MINIMAS = 2",
        'ABSOLUTOS_HEREDADOS.pop("TICK_MS")\nSALIDAS_MINIMAS = 2',
    ),
    # **El control.** Un cambio inocuo que NO debe hacer fallar nada: sin él, un
    # arnés roto que falle con todo se lee como cobertura perfecta.
    "CONTROL-inocuo": (
        "src/engine/net/server.py",
        "self.skipped_ticks = 0",
        "self.skipped_ticks = 0 + 0",
    ),
}


def corre(nombre: str, fichero: str, viejo: str, nuevo: str):
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="mut-"))
    destino = tmp / "arbol"
    subprocess.run(
        ["git", "worktree", "add", "--detach", str(destino), "HEAD"],
        cwd=RAIZ,
        capture_output=True,
        check=True,
    )
    try:
        # Ver la trampa 2 de la cabecera: el worktree sale de HEAD y lo que se
        # revisa puede estar sin commitear.
        for carpeta in ("src", "tests", "benchmarks", "games"):
            shutil.rmtree(destino / carpeta, ignore_errors=True)
            shutil.copytree(
                RAIZ / carpeta,
                destino / carpeta,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        objetivo = destino / fichero
        texto = objetivo.read_text(encoding="utf-8")
        if texto.count(viejo) != 1:
            return nombre, "NO APLICA", f"el patron aparece {texto.count(viejo)} veces"
        objetivo.write_text(texto.replace(viejo, nuevo), encoding="utf-8")
        r = subprocess.run(
            [str(PY), "-m", "pytest", *BANCOS, "-q", "--tb=no", "-p", "no:cacheprovider"],
            cwd=destino,
            capture_output=True,
            text=True,
            # La raiz va ademas de `src` porque `games` **no vive en `src`** y
            # el editable install lo resuelve con ruta absoluta al repositorio
            # principal. Hoy m58 no muta nada de `games/`, asi que aqui no
            # cambia ningun veredicto; en m59 costo un mutante entero.
            env={
                **os.environ,
                "PYTHONPATH": os.pathsep.join((str(destino / "src"), str(destino))),
            },
        )
        fallos = re.findall(r"^FAILED (\S+)", r.stdout + r.stderr, re.M)
        return (
            nombre,
            "MUERE" if r.returncode else "SOBREVIVE",
            f"{len(fallos)} fallos: {', '.join(f.split('::')[-1] for f in fallos[:4])}",
        )
    finally:
        subprocess.run(
            ["git", "worktree", "remove", "--force", str(destino)], cwd=RAIZ, capture_output=True
        )
        shutil.rmtree(tmp, ignore_errors=True)


def main() -> int:
    antes = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print("== campana de mutantes, worktree aislado por mutante ==\n")
    inesperados = 0
    for nombre, (fichero, viejo, nuevo) in MUTANTES.items():
        n, veredicto, detalle = corre(nombre, fichero, viejo, nuevo)
        esperado = "SOBREVIVE" if n.startswith("CONTROL") else "MUERE"
        if veredicto != esperado:
            inesperados += 1
        print(f"  {'ok ' if veredicto == esperado else '!! '}{n:24} {veredicto:10} {detalle}")
    despues = subprocess.run(["git", "status", "--short"], cwd=RAIZ, capture_output=True, text=True)
    print(f"\ngit status igual antes y despues: {antes.stdout == despues.stdout}")
    print(f"mutantes con veredicto inesperado: {inesperados} de {len(MUTANTES)}")
    return 1 if inesperados else 0


if __name__ == "__main__":
    raise SystemExit(main())
