"""Comprobación opcional del cambio de ventana en una partida real del valle."""

import json
import time
from pathlib import Path

from engine.platform import Key


def foto(sesion):
    """Tomar valores, nunca vistas mutables, para cotejar la partida suspendida."""
    p = sesion.partida
    return (
        p.pasos,
        p.pos,
        p.vel,
        p.vida,
        p.hitos,
        p.transporte,
        p.apoyo,
        p.mundo.source_origin(1),
        tuple(p.camara.eye),
        tuple(p.camara.target),
        tuple(p.camara.forward),
        tuple(p.camara.up),
        sesion.reloj.sim_frame,
        sesion.reloj.dropped_steps,
    )


class InformeManual:
    """Cuenta recorridos completos de ida y vuelta sin conservar eventos de teclado."""

    def __init__(self):
        self.ciclos = self.dibujos = self.ocultos = self.dibujos_ocultos = 0
        self.pasos = self.reinicios = self.interrupciones = 0
        self.con_referencia = self.reanudaciones = self.completadas = 0
        self.oculta = self.progreso_visible = self.por_ver = False
        self.inicio_inactivo = False
        self.congelada = None
        self.fallo = False

    def registrar_ventana(self, sesion, estado):
        """Observar también el bombeo de cierre, sin contarlo como ciclo de juego."""
        oculta = not estado.focused or estado.iconified
        self.transicion = self.oculta or oculta or estado.interrupted
        if not self.oculta and (oculta or estado.interrupted):
            self.interrupciones += 1
            if self.ciclos == 0:
                self.inicio_inactivo = True
            self.candidata = self.progreso_visible
            self.con_referencia += self.candidata
            self.congelada = foto(sesion)
            self.pausa_visible = self.por_ver = False
            self.progreso_visible = False
        self.oculta = oculta

    def antes(self, sesion, estado):
        """Se observa la intención antes de que el juego pueda consumirla."""
        self.registrar_ventana(sesion, estado)
        self.ciclos += 1
        self.anterior = sesion.partida
        self.inicio = self.anterior.pasos
        self.ocultos += self.oculta
        self.orden = estado.just_pressed(Key.P) and not self.transicion

    def comprobar_dibujo(self, sesion, pintor):
        """El último dibujo puede seguir en memoria aunque no haya uno nuevo."""
        nuevos = pintor.frames_dibujados - self.dibujos
        datos = pintor.ultimo_frame
        if nuevos not in (0, 1) or (
            nuevos and (datos is None or datos.draws <= 0 or datos.instances <= 0)
        ):
            self.fallo = True
        self.despues(sesion, nuevos == 1)

    def despues(self, sesion, dibujado):
        p = sesion.partida
        reinicio = p is not self.anterior
        self.reinicios += reinicio
        self.pasos += p.pasos if reinicio else p.pasos - self.inicio
        self.dibujos += dibujado
        if reinicio:
            self.progreso_visible = self.por_ver = False
        if self.oculta and dibujado:
            self.dibujos_ocultos += 1
            self.fallo = True

        if self.congelada is not None:
            if reinicio or sesion.salto_pendiente or foto(sesion) != self.congelada:
                self.fallo = True
            if sesion.reloj.paused:
                if dibujado and not self.oculta:
                    self.pausa_visible = True
                return
            if not self.orden:
                self.fallo = True
            self.reanudaciones += 1
            self.congelada = None
            self.por_ver = self.pausa_visible and self.candidata
            return

        if dibujado and p.pasos > self.inicio and not sesion.reloj.paused:
            self.progreso_visible = True
            if self.por_ver:
                self.completadas += 1
                self.por_ver = False

    @property
    def resultado(self):
        if self.fallo:
            return "fallo"
        if (
            self.congelada is None
            and self.completadas
            == self.con_referencia
            == self.interrupciones - self.inicio_inactivo
            > 0
            and self.reanudaciones == self.interrupciones
        ):
            return "comprobado"
        return "incompleto"

    def resumen(self, sesion, adaptador, salida):
        return {
            "prueba": "fase26_interrupciones",
            "resultado": self.resultado,
            "salida": salida,
            "adaptador": adaptador.name,
            "tipo": adaptador.adapter_type,
            "backend": adaptador.backend,
            "ciclos": self.ciclos,
            "dibujos": self.dibujos,
            "ciclos_en_segundo_plano": self.ocultos,
            "dibujos_en_segundo_plano": self.dibujos_ocultos,
            "pasos_totales": self.pasos,
            "pasos_descartados": sesion.reloj.dropped_steps,
            "reinicios": self.reinicios,
            "interrupciones": self.interrupciones,
            "inicio_inactivo": self.inicio_inactivo,
            "con_progreso_previo": self.con_referencia,
            "reanudaciones": self.reanudaciones,
            "comprobaciones_completas": self.completadas,
        }

    def guardar(self, sesion, adaptador, salida):
        datos = self.resumen(sesion, adaptador, salida)
        destino = Path("build") / f"fase26-manual-{time.time_ns()}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("x", encoding="utf-8") as archivo:
            json.dump(datos, archivo, indent=2, ensure_ascii=False)
        print(f"Cambio de ventana {datos['resultado']}. Informe en {destino.resolve()}")
