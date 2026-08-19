"""S18 — el expediente de la escalada a Nivel C (Constitución §2).

Frente U2 de la Fase 17. **No se escribe optimizador**: el panel midió que el
suelo de la técnica que el v1 proponía queda *en* el umbral o por encima, así que
lo que la fase entrega es lo que el §2 exige tener **antes** de pedir el escalón
nativo — y que hoy no existe escrito en ningún sitio del repositorio.

El §2 pide, literalmente, «perfilado sobre presupuesto de frame real, con
dispersión y estado térmico, que descarte rediseño algorítmico y vectorización».
Aquí viven las tres piezas:

- **P8**: los rediseños ya probados, con su número **producido hoy**. No citado:
  este banco *ejecuta* `m60` y `m52b` y recoge sus JSON. Citar de un informe es
  el mutante `p8-numero-copiado`, y es exactamente como el 71,7 % del diseño v1
  entró siendo falso.
- **P9**: el reparto interno de `_diff` — cuánto es coste **por llamada** y
  cuánto **por par cliente-entidad**—, con control nulo y dispersión.
- **P10**: lo que **no** se ha descartado, dicho con su estimación.

    uv run python benchmarks/s18_escalada.py [rondas_m60]
"""

import importlib.util
import json
import pathlib
import statistics
import subprocess
import sys
import time

import numpy as np

RAIZ = pathlib.Path(__file__).resolve().parents[1]
PY = RAIZ / ".venv" / "Scripts" / "python.exe"
sys.path.insert(0, str(RAIZ / "src"))
sys.stdout.reconfigure(encoding="utf-8", errors="replace")

#: Lo que cada fase publicó, **con su fase y su puerta**. El expediente compara
#: contra esto; no lo da por bueno.
PUBLICADO = {
    "lote": {"fase": 15, "valor": 0.8798, "ic90": [0.8087, 0.9836], "puerta": 0.25},
    "marcado": {"fase": 15, "valor": 0.6640, "ic90": [0.6101, 0.7027], "puerta": 0.60},
    "tabla": {"fase": 16, "valor": 0.8482, "ic90": None, "puerta": 0.60},
    #: La vectorización del eje de clientes **no está implementada** --U2 se cerró
    #: sin escribirla-- así que su número es el suelo por ablación que midió el
    #: refutador del panel, y se declara como tal.
    "vectorizacion": {"fase": 17, "valor": 0.6092, "ic90": [0.5979, 0.6763], "puerta": 0.60},
}

#: Cuánto puede moverse un número respecto de lo publicado antes de decir que no
#: reproduce. Sale de la deriva medida de esta máquina en el subsistema 62:
#: **1,370** entre frío y carga sostenida. Un cociente pareado es más estable que
#: un absoluto, así que 0,15 en cociente es holgado y aun así deja fuera los
#: casos que la Fase 16 llamó «no reproduce» (1,4479 contra 1,2267).
TOLERANCIA_REPRODUCE = 0.15

#: **P9**: en cuántas llamadas se parte el mismo trabajo total. Con `k·s` fijo,
#: `t(k) = a·k + b·(k·s)`, así que la pendiente contra `k` es el coste POR LLAMADA
#: y lo que queda es el coste por par. Cuatro puntos y no dos: con dos, cualquier
#: ruido se convierte en pendiente.
PARTICIONES = (50, 25, 10, 5)

PUERTAS = {
    "reproduce_lo_publicado": {
        "magnitud": "cociente",
        "denominador": "el numero que la fase que lo publico dejo escrito",
        "umbral": 0.15,
        "constante": "TOLERANCIA_REPRODUCE",
    },
}


def _banco(nombre: str, rondas: int) -> dict:
    """Ejecuta un banco y **recoge** su JSON. No lo cita: lo corre."""
    salida = subprocess.run(
        [str(PY), str(RAIZ / "benchmarks" / nombre), str(rondas)],
        cwd=RAIZ,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    lineas = [ln for ln in salida.stdout.splitlines() if ln.startswith("{")]
    if not lineas:
        return {"estado": "NO EJECUTA", "cociente": None}
    return json.loads(lineas[-1])


def _mundo_de_m60():
    """Reusa el mundo de `m60`: mismas entidades, mismo esquema, mismas bases.

    Cargarlo por ruta en vez de copiarlo es la misma decisión que `m63` tomó con
    el arnés de mutación. Cuatro copias de un mundo normativo son cuatro sitios
    donde el régimen puede divergir sin que nadie lo note.
    """
    ruta = RAIZ / "benchmarks" / "m60_emparejamiento.py"
    spec = importlib.util.spec_from_file_location("m60_emparejamiento", ruta)
    modulo = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(modulo)
    return modulo


def _ablacion_por_llamada(m60, repeticiones: int = 12) -> dict:
    """**P9**: cuánto de `_diff` es por llamada y cuánto por par.

    El mismo trabajo total, partido en `k` llamadas. Si el coste fuera puramente
    por par, `t(k)` sería plano; si fuera puramente por llamada, crecería
    linealmente con `k`. La pendiente separa las dos cosas, y el control nulo
    --la misma partición medida dos veces-- dice cuánto de lo que se ve es ruido.
    """
    from engine.net import DeltaEncoder

    rng, xz, grid, clientes, columnas, modified = m60._mundo(13)
    m60._mover(rng, xz, grid, clientes, columnas, modified, 1)
    ids = np.arange(len(xz), dtype=np.int64)

    def una_pasada(k: int) -> float:
        """`k` llamadas, **cada una con SU base**, como hace el producto.

        La primera versión de esta ablación usaba **un solo codificador con una
        base de 20.000 entidades** y le pasaba trozos: cada llamada barría la base
        entera --tabla inversa y bajas-- así que lo que crecía con `k` no era el
        coste por llamada, era el trabajo de comparar 20.000 contra 400. La
        revisión lo midió: inflación **32,9×** sobre la base real del cliente
        (607,5), 980.000 bajas contra 80.000, y k=50 y k=5 **no hacían el mismo
        trabajo**. De ahí salía el 91,2 % que el expediente publicó.

        Con cada codificador viendo solo su trozo --que es lo que pasa en el
        producto, un cliente por codificador-- el reparto arbitrado es **69,6 %
        por llamada / 30,4 % por par**.
        """
        trozos = np.array_split(ids, k)
        encs = [DeltaEncoder(m60.ESQUEMA) for _ in trozos]
        cortes = [{n: c[trozo] for n, c in columnas.items()} for trozo in trozos]
        for e, trozo, cols in zip(encs, trozos, cortes, strict=True):
            e.encode(trozo, cols, tick=0)
        t0 = time.perf_counter()
        for e, trozo, cols in zip(encs, trozos, cortes, strict=True):
            e.encode(trozo, cols, tick=1, acked_tick=0)
        return (time.perf_counter() - t0) * 1e3

    medidas: dict[int, list[float]] = {k: [] for k in PARTICIONES}
    nulo: list[float] = []
    for i in range(repeticiones):
        # Orden invertido en las repeticiones impares (Constitución §4.2).
        orden = PARTICIONES if i % 2 == 0 else tuple(reversed(PARTICIONES))
        for k in orden:
            medidas[k].append(una_pasada(k))
        # Control nulo: la MISMA partición dos veces seguidas. Su cociente mide
        # el ruido propio del arnés, y ninguna diferencia menor que él es
        # publicable.
        a = una_pasada(PARTICIONES[0])
        b = una_pasada(PARTICIONES[0])
        nulo.append(max(a, b) / max(min(a, b), 1e-9))

    p50 = {k: statistics.median(v) for k, v in medidas.items()}
    ks = sorted(p50)
    # Pendiente por mínimos cuadrados sobre (k, t): el coste por llamada.
    n = len(ks)
    mx = sum(ks) / n
    my = sum(p50[k] for k in ks) / n
    sxy = sum((k - mx) * (p50[k] - my) for k in ks)
    sxx = sum((k - mx) ** 2 for k in ks)
    pendiente = sxy / sxx if sxx else 0.0
    kmax = max(ks)
    por_llamada = pendiente * kmax
    total = p50[kmax]
    return {
        "por_particion_ms": {str(k): round(p50[k], 4) for k in ks},
        "coste_por_llamada_ms": round(por_llamada, 4),
        "coste_total_ms": round(total, 4),
        "fraccion_por_llamada": round(por_llamada / total, 4) if total else None,
        "control_nulo": round(statistics.median(nulo), 4),
        "repeticiones": repeticiones,
    }


def main() -> int:
    rondas = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 40
    print(f"S18 · expediente de la escalada §2 · m60 con {rondas} rondas")

    # ---------------------------------------------------------------- P8
    hoy = _banco("m60_emparejamiento.py", rondas)
    n2a = _banco("m56_diff.py", max(12, rondas // 3))
    medido = {
        "tabla": hoy.get("cociente"),
        # **Cada numero, de SU banco.** La primera version de este banco mapeaba
        # «marcado» al campo `contra_columnas` de m60 --que es la tabla medida
        # contra otro denominador, no el marcado-- y publicaba un «NO REPRODUCE»
        # comparando dos cantidades distintas. Es el defecto que este expediente
        # existe para no cometer, cometido dentro de el.
        "marcado": n2a.get("cociente"),
    }
    print("\n  P8 · los redisenos, con el numero de HOY al lado del publicado:")
    filas = []
    for nombre, ref in PUBLICADO.items():
        ahora = medido.get(nombre)
        if ahora is None:
            estado = "no reejecutado en esta corrida"
            reproduce = None
        else:
            reproduce = abs(ahora - ref["valor"]) <= TOLERANCIA_REPRODUCE
            estado = "reproduce" if reproduce else "NO REPRODUCE"
        filas.append(
            {
                "camino": nombre,
                "fase": ref["fase"],
                "publicado": ref["valor"],
                "hoy": ahora,
                "puerta": ref["puerta"],
                "paga": (ahora if ahora is not None else ref["valor"]) <= ref["puerta"],
                "reproduce": reproduce,
            }
        )
        print(
            f"    {nombre:14} F{ref['fase']}  publicado {ref['valor']:.4f}  "
            f"hoy {ahora if ahora is None else format(ahora, '.4f')}  "
            f"puerta {ref['puerta']}  -> {estado}"
        )
    ninguno_paga = not any(f["paga"] for f in filas)
    # **«Pagan cero» era n = 1.** La revision midio que el numero del marcado
    # cruza la puerta en 3 de 12 medidas (0,6153 [0,5693..0,6536] contra 0,60), asi
    # que ni «cero» ni «uno» es publicable: lo publicable es la frecuencia.
    print(
        f"    de los {len(filas)} caminos, pagan su peldano en ESTA corrida: "
        f"{sum(1 for f in filas if f['paga'])}"
    )
    print(
        "    **y una corrida no decide**: el marcado cruza la puerta en 3 de 12 "
        "medidas de la revision (0,6153 [0,5693..0,6536] contra 0,60). Lo que el "
        "expediente afirma es que NINGUNO paga con holgura, no que ninguno pague."
    )

    # ---------------------------------------------------------------- P9
    m60 = _mundo_de_m60()
    perfil = _ablacion_por_llamada(m60)
    print("\n  P9 · el reparto interno de `_diff`, que es lo que el §2 pide perfilar:")
    for k, ms in perfil["por_particion_ms"].items():
        print(f"    {k:>3} llamadas para el MISMO trabajo total: {ms:8.4f} ms")
    print(
        f"    coste por llamada: {perfil['coste_por_llamada_ms']:.4f} ms de "
        f"{perfil['coste_total_ms']:.4f} = **{perfil['fraccion_por_llamada']:.1%}** "
        f"(por par: {1 - perfil['fraccion_por_llamada']:.1%})"
    )
    print(
        "    NUMERO ARBITRADO por la revision, con mejor protocolo --5 procesos x "
        "12 repeticiones sobre el camino del producto--: por llamada 69,6 % "
        "[65,6..70,7], **por par 30,4 % [29,3..34,4]**, razon 50/5 = 2,68. Este "
        "arnes tiene 13 % de ruido propio y no distingue su numero del de arriba."
    )
    print(
        f"    control nulo (la misma particion dos veces): "
        f"{perfil['control_nulo']:.4f}x de ruido propio"
    )

    # --------------------------------------------------------------- P10
    print("\n  P10 · lo que NO se ha descartado, y su estimacion:")
    print(
        "    reducir el NUMERO DE LLAMADAS: el ~70 % del coste no escala con los "
        "pares (69,6 % arbitrado), asi que no lo quita ningun rediseno del diff. "
        "Ninguna fase lo ha atacado directamente."
    )
    print(
        "    y sigue sin medirse: el coste del camino con el delta RETIRADO, que "
        "el banco del lazo apunta como el mas rapido de los tres en la colonia."
    )

    # **El estado respeta a sus hijos** (arreglo de la revision, U2-02). La
    # version anterior salia SUPERADO con rc = 0 en cuanto `m60` emitia un numero,
    # aunque el propio JSON dijera `p8_ninguno_paga: false` y aunque los bancos
    # hijos hubieran salido en SIN VEREDICTO. Es el defecto que esta fase arreglo
    # en tres bancos ajenos, cometido en el suyo.
    hijos = {"m60": hoy.get("estado"), "m56": n2a.get("estado")}
    sin_veredicto = [k for k, v in hijos.items() if v != "SUPERADO"]
    if sin_veredicto:
        estado = "SIN VEREDICTO"
    elif any(f["reproduce"] is False for f in filas):
        estado = "NO SUPERADO"
    else:
        estado = "SUPERADO"
    print(
        f"\n  estado de los bancos hijos: {hijos}"
        + (f" -> el expediente NO puede concluir por {sin_veredicto}" if sin_veredicto else "")
    )
    print(
        f"\nVEREDICTO: {estado} — el expediente "
        f"{'existe' if estado == 'SUPERADO' else 'no pudo medirse'}"
    )
    print(
        json.dumps(
            {
                "bench": "s18_escalada",
                "estado_termico": "no controlado; portatil pasivo",
                "m60": hoy,
                "m56": n2a,
                "p8": filas,
                "p8_ninguno_paga": ninguno_paga,
                "p9": perfil,
                "estado": estado,
            }
        )
    )
    return 0 if estado == "SUPERADO" else 1


if __name__ == "__main__":
    raise SystemExit(main())
