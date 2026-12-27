"""Cadencia entre dibujos terminados del valle, observada desde la CPU."""

import json
import operator
import time
from array import array
from pathlib import Path

import numpy as np

from engine.core import MAX_STEPS

CAPACIDAD = 8192


class Cadencia:
    """Acumular todos los intervalos y acotar la muestra de percentiles."""

    def __init__(self):
        self.tiempos = array("d", [0.0]) * CAPACIDAD
        self.intervalos = self.total_ns = self.pasos = self.max_pasos = 0
        self.sin_paso = self.un_paso = self.varios_pasos = 0

    def agregar(self, ns, pasos):
        self.tiempos[self.intervalos % CAPACIDAD] = ns / 1e6
        self.intervalos += 1
        self.total_ns += ns
        self.pasos += pasos
        self.max_pasos = max(pasos, self.max_pasos)
        if pasos == 0:
            self.sin_paso += 1
        elif pasos == 1:
            self.un_paso += 1
        else:
            self.varios_pasos += 1

    def resumen(self):
        usados = min(self.intervalos, CAPACIDAD)
        p50 = p99 = tasa = None
        if usados and self.total_ns > 0:
            muestra = np.frombuffer(self.tiempos, dtype=np.float64, count=usados)
            if np.isfinite(muestra).all() and np.all(muestra > 0):
                p50, p99 = np.percentile(muestra, [50, 99]).tolist()
                tasa = self.intervalos * 1e9 / self.total_ns
        return {
            "intervalos": self.intervalos,
            "sin_paso": self.sin_paso,
            "un_paso": self.un_paso,
            "varios_pasos": self.varios_pasos,
            "pasos_entre_dibujos": self.pasos,
            "max_pasos": self.max_pasos,
            "segundos": self.total_ns / 1e9,
            "dibujos_por_segundo": tasa,
            "intervalos_percentiles": usados,
            "fuera_de_percentiles": self.intervalos - usados,
            "p50_ms": p50,
            "p99_ms": p99,
        }


class InformeCadencia:
    """Una observación por ciclo, también cuando la ventana no dibujó."""

    def __init__(self, reloj_ns=time.perf_counter_ns):
        self.reloj_ns = reloj_ns
        self.costs = array("d", [0.0]) * (2 * CAPACIDAD)
        self.cost_count = 0
        self.normal = Cadencia()
        self.lenta = Cadencia()
        self.ciclos = self.dibujos = self.pasos = self.en_pausa = 0
        self.referencia_ns = self.ultimo_ns = self.ultimo_paso_dibujado = None
        self.paso_previo = 0
        self.escala_esperada = None
        self.first_size = self.last_size = None
        self.size_changes = 0
        self.first_render_size = self.last_render_size = None
        self.render_changes = 0
        self.render_scale = None
        self.fallo = False

    def record_cost(self, cpu_ms, wait_ms):
        slot = self.cost_count % CAPACIDAD
        self.costs[slot * 2] = cpu_ms
        self.costs[slot * 2 + 1] = wait_ms
        self.cost_count += 1

    def costs_summary(self):
        count = min(self.cost_count, CAPACIDAD)
        if not count:
            return None
        sample = np.frombuffer(self.costs, dtype=np.float64, count=2 * count).reshape(-1, 2)
        low, high = np.percentile(sample, [50, 99], axis=0)
        return {
            "muestras": count,
            "cpu_activa_ms": {"p50": low[0], "p99": high[0]},
            "submit_wait_ms": {"p50": low[1], "p99": high[1]},
        }

    def registrar(self, sesion, pintor, pasos, escala_previa, sustituida, oculta=False):
        nuevos = pintor.frames_dibujados - self.dibujos
        fin = self.reloj_ns() if nuevos == 1 else None
        if nuevos == 1:
            # Solo cuentan las dimensiones de imágenes terminadas. Un
            # tamaño transitorio durante el sondeo puede no llegar a verse.
            surface = getattr(pintor, "surface", None)
            if surface is not None and surface.size != self.last_size:
                if self.first_size is None:
                    self.first_size = surface.size
                else:
                    self.size_changes += 1
                self.last_size = surface.size
                if self.first_render_size is None:
                    self.first_render_size = surface.render_size
                    self.render_scale = surface.render_scale
                elif self.last_render_size != surface.render_size:
                    self.render_changes += 1
                self.last_render_size = surface.render_size
            try:
                fin = operator.index(fin)
            except TypeError:
                # Un reloj averiado no debe producir NaN en el JSON ni
                # convertir un dibujo confirmado en un hueco normal.
                self.fallo = True
                self.referencia_ns = fin = None
        reloj = sesion.reloj
        paso = sesion.partida.pasos
        self.ciclos += 1
        datos = pintor.ultimo_frame
        esperado = self.paso_previo + pasos
        if sustituida:
            # R y las caídas vuelven a cero. Z activa otra partida en pausa.
            esperado = sesion.marca.paso if reloj.paused and sesion.marca is not None else 0
        if (
            nuevos not in (0, 1)
            or (nuevos and (oculta or datos is None or datos.draws <= 0 or datos.instances <= 0))
            or (not nuevos and not oculta and datos is not None)
            or escala_previa not in (1.0, 0.25)
            or reloj.scale not in (1.0, 0.25)
            or (self.escala_esperada is not None and escala_previa != self.escala_esperada)
            or not 0 <= pasos <= MAX_STEPS
            or reloj.wall_frame != self.ciclos
            or reloj.sim_frame != paso
            or (sustituida and pasos != 0)
            or paso != esperado
        ):
            self.fallo = True
        self.paso_previo = paso
        self.escala_esperada = reloj.scale
        self.pasos += pasos
        self.dibujos = pintor.frames_dibujados

        if reloj.paused or oculta or sustituida:
            self.referencia_ns = None
        if fin is None:
            # Un hueco ordinario acumula tiempo y pasos hasta el próximo dibujo.
            # Sin imagen de frontera no se pueden separar las dos escalas.
            if escala_previa != reloj.scale:
                self.referencia_ns = None
            return
        if self.ultimo_ns is not None and fin <= self.ultimo_ns:
            self.fallo = True
        self.ultimo_ns = fin
        if reloj.paused or oculta:
            self.en_pausa += 1
        else:
            if self.referencia_ns is not None:
                ns = fin - self.referencia_ns
                avance = paso - self.ultimo_paso_dibujado
                if ns <= 0 or avance < 0:
                    self.fallo = True
                else:
                    tramo = self.normal if escala_previa == 1.0 else self.lenta
                    cuenta = tramo.intervalos + 1
                    tiempo = tramo.total_ns + ns
                    esperados = tramo.pasos + avance
                    tramo.agregar(ns, avance)
                    if (
                        tramo.intervalos != cuenta
                        or tramo.total_ns != tiempo
                        or tramo.pasos != esperados
                    ):
                        self.fallo = True
            self.referencia_ns = fin
        self.ultimo_paso_dibujado = paso

    def resumen(self, sesion, adaptador, salida):
        if (
            self.ciclos != sesion.reloj.wall_frame
            or self.paso_previo != sesion.partida.pasos
            or self.paso_previo != sesion.reloj.sim_frame
            or self.normal.pasos + self.lenta.pasos > self.pasos
            or self.normal.intervalos + self.lenta.intervalos
            > max(0, self.dibujos - self.en_pausa - 1)
        ):
            self.fallo = True
        normal, lenta = self.normal.resumen(), self.lenta.resumen()
        for tramo, datos in ((self.normal, normal), (self.lenta, lenta)):
            multiples = tramo.pasos - tramo.un_paso
            if (
                tramo.sin_paso + tramo.un_paso + tramo.varios_pasos != tramo.intervalos
                or (tramo.intervalos and datos["p99_ms"] is None)
                or min(tramo.sin_paso, tramo.un_paso, tramo.varios_pasos) < 0
                or (
                    not tramo.varios_pasos
                    and (multiples or tramo.max_pasos != int(tramo.un_paso > 0))
                )
                or (
                    tramo.varios_pasos
                    and (
                        tramo.max_pasos < 2
                        or not tramo.max_pasos + 2 * (tramo.varios_pasos - 1)
                        <= multiples
                        <= tramo.max_pasos * tramo.varios_pasos
                    )
                )
            ):
                self.fallo = True
        hay_intervalos = self.normal.intervalos or self.lenta.intervalos
        return {
            "prueba": "fase26_cadencia",
            "costes": self.costs_summary(),
            "resultado": "fallo" if self.fallo else "medido" if hay_intervalos else "sin_datos",
            "salida": salida,
            "modo": "manual" if sesion.manual else "automatico",
            "interpolado": sesion.view is not None,
            "tamano_inicial_px": self.first_size,
            "tamano_final_px": self.last_size,
            "cambios_de_tamano": self.size_changes,
            "escala_render_pct": self.render_scale,
            "escena_inicial_px": self.first_render_size,
            "escena_final_px": self.last_render_size,
            "cambios_de_escena_px": self.render_changes,
            "adaptador": adaptador.name,
            "tipo": adaptador.adapter_type,
            "backend": adaptador.backend,
            "ciclos": self.ciclos,
            "dibujos": self.dibujos,
            "ciclos_sin_dibujo": self.ciclos - self.dibujos,
            "dibujos_en_pausa": self.en_pausa,
            "pasos_totales": self.pasos,
            "pasos_descartados": sesion.reloj.dropped_steps,
            "ultimo_paso_dibujado": self.ultimo_paso_dibujado,
            "paso_final": sesion.partida.pasos,
            "normal": normal,
            "lenta": lenta,
        }

    def guardar(self, sesion, adaptador, salida):
        datos = self.resumen(sesion, adaptador, salida)
        destino = Path("build") / f"fase26-cadencia-{time.time_ns()}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("x", encoding="utf-8") as archivo:
            json.dump(datos, archivo, indent=2, ensure_ascii=False, allow_nan=False)
        print(f"Cadencia de dibujo en CPU ({datos['resultado']}). Informe en {destino.resolve()}")
        for nombre in ("normal", "lenta"):
            tramo = datos[nombre]
            if tramo["dibujos_por_segundo"] is not None:
                print(
                    f"Velocidad {nombre}, {tramo['dibujos_por_segundo']:.2f} dibujos/s, "
                    f"p99 de los últimos {tramo['intervalos_percentiles']} intervalos "
                    f"{tramo['p99_ms']:.3f} ms, "
                    f"{tramo['sin_paso']}/{tramo['intervalos']} sin paso físico"
                )
