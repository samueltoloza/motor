"""Comprobación opcional del cambio de ventana en una partida real del valle."""

import json
import time
from pathlib import Path

from engine.platform import GamepadButton, Key


def foto(sesion):
    """Tomar valores, nunca vistas mutables, para cotejar la partida suspendida."""
    return (*foto_fisica(sesion.partida), sesion.reloj.sim_frame, sesion.reloj.dropped_steps)


def foto_fisica(p):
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
    )


class InformeManual:
    """Cuenta recorridos completos de ida y vuelta sin conservar eventos de teclado."""

    def __init__(self):
        self.ciclos = self.dibujos = self.ocultos = self.dibujos_ocultos = 0
        self.pasos = self.reinicios = self.interrupciones = 0
        self.pasos_lentos = self.pasos_sueltos = self.cambios_velocidad = 0
        self.con_referencia = self.reanudaciones = self.completadas = 0
        self.oculta = self.progreso_visible = self.por_ver = False
        self.inicio_inactivo = False
        self.congelada = None
        self.fallo = False
        self.con_mando = self.foco_pendiente = self.vuelta_start = False
        self.muestras_conectado = self.desconexiones = self.completadas_start = 0

    def registrar_ventana(self, sesion, estado):
        """Observar también el bombeo de cierre, sin contarlo como ciclo de juego."""
        oculta = not estado.focused or estado.iconified
        self.transicion = self.oculta or oculta or estado.interrupted
        if not self.oculta and (oculta or estado.interrupted):
            self.foco_pendiente = True
            self.interrupciones += 1
            if self.ciclos == 0:
                self.inicio_inactivo = True
            self.candidata = self.progreso_visible
            self.con_referencia += self.candidata
            if self.congelada is None:
                self.congelada = foto(sesion)
                self.escala_congelada = sesion.reloj.scale
            self.pausa_visible = self.por_ver = False
            self.progreso_visible = False
        self.oculta = oculta

    def antes(self, sesion, estado, mando=None):
        """Se observa la intención antes de que el juego pueda consumirla."""
        self.registrar_ventana(sesion, estado)
        self.ciclos += 1
        self.anterior = sesion.partida
        self.inicio = self.anterior.pasos
        self.ciclo_previo = sesion.reloj.wall_frame
        self.ocultos += self.oculta
        tecla = estado.just_pressed(Key.P)
        paso = estado.just_pressed(Key.X)
        cambio = estado.just_pressed(Key.B)
        self.start = False
        if mando is not None:
            self.con_mando = True
            conectado = not self.oculta and mando.dispositivo.connected
            self.muestras_conectado += conectado
            # Cotejar las órdenes observadas con el dispositivo. Confiar en
            # las acciones ya filtradas ocultaría un fallo de asignación.
            if conectado and mando.listo:
                paso = paso or mando.flancos[GamepadButton.X]
                cambio = cambio or mando.flancos[GamepadButton.B]
            if mando.pausa:
                self.start = (
                    conectado and mando.listo and mando.flancos[GamepadButton.START] and not tecla
                )
            if mando.desconexion:
                # Una desconexión también suspende. Nunca acredita un cambio de ventana.
                self.desconexiones += 1
                self.transicion = True
                self.por_ver = self.progreso_visible = False
                if self.congelada is None:
                    self.congelada = foto(sesion)
                    self.escala_congelada = sesion.reloj.scale
        self.orden = (tecla or self.start) and not self.transicion
        self.escala = sesion.reloj.scale
        self.pausada = sesion.reloj.paused
        self.descartes = sesion.reloj.dropped_steps
        habilitado = (
            self.congelada is None
            and not self.orden
            and not self.anterior.perdido
            and not estado.just_pressed(Key.R)
            and not (mando is not None and mando.reinicio)
        )
        self.espera_paso = habilitado and self.pausada and paso
        self.espera_cambio = habilitado and not self.pausada and cambio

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
        pasos = p.pasos if reinicio else p.pasos - self.inicio
        self.pasos += pasos
        self.dibujos += dibujado
        if reinicio:
            self.progreso_visible = self.por_ver = False
            if sesion.reloj.scale != 1.0 or self.espera_paso or self.espera_cambio:
                self.fallo = True
        else:
            if self.pausada:
                if pasos != int(self.espera_paso) or sesion.reloj.dropped_steps != self.descartes:
                    self.fallo = True
                if pasos:
                    self.pasos_sueltos += pasos
                    self.progreso_visible = False
                    if not sesion.reloj.paused or sesion.salto_pendiente:
                        self.fallo = True
            elif self.escala == 0.25:
                # B modifica el intervalo siguiente, nunca el que se acaba de medir.
                self.pasos_lentos += pasos
            cambio = sesion.reloj.scale != self.escala
            self.cambios_velocidad += cambio
            if cambio != self.espera_cambio or sesion.reloj.scale not in (0.25, 1.0):
                self.fallo = True
        if p.pasos != sesion.reloj.sim_frame or sesion.reloj.wall_frame != self.ciclo_previo + 1:
            self.fallo = True
        if self.oculta and dibujado:
            self.dibujos_ocultos += 1
            self.fallo = True

        if self.congelada is not None:
            if (
                reinicio
                or sesion.salto_pendiente
                or foto(sesion) != self.congelada
                or sesion.reloj.scale != self.escala_congelada
            ):
                self.fallo = True
            if sesion.reloj.paused:
                if dibujado and not self.oculta:
                    self.pausa_visible = True
                return
            if not self.orden:
                self.fallo = True
            if self.foco_pendiente:
                self.reanudaciones += 1
                self.por_ver = self.pausa_visible and self.candidata
                self.vuelta_start = self.start
                self.foco_pendiente = False
            self.congelada = None
            return

        if sesion.reloj.paused:
            # Una segunda pausa antes de dibujar el progreso rompe la vuelta.
            self.por_ver = False
        elif dibujado and p.pasos > self.inicio:
            self.progreso_visible = True
            if self.por_ver:
                self.completadas += 1
                self.completadas_start += self.vuelta_start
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
            and (not self.con_mando or self.completadas_start > 0)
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
            "pasos_en_camara_lenta": self.pasos_lentos,
            "pasos_en_pausa": self.pasos_sueltos,
            "cambios_de_velocidad": self.cambios_velocidad,
            "escala_final": sesion.reloj.scale,
            "pasos_descartados": sesion.reloj.dropped_steps,
            "reinicios": self.reinicios,
            "interrupciones": self.interrupciones,
            "inicio_inactivo": self.inicio_inactivo,
            "con_progreso_previo": self.con_referencia,
            "reanudaciones": self.reanudaciones,
            "comprobaciones_completas": self.completadas,
            "mando_habilitado": self.con_mando,
            "muestras_con_mando_conectado": self.muestras_conectado,
            "desconexiones_de_mando": self.desconexiones,
            "vueltas_con_start": self.completadas_start,
        }

    def guardar(self, sesion, adaptador, salida):
        datos = self.resumen(sesion, adaptador, salida)
        destino = Path("build") / f"fase26-manual-{time.time_ns()}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        with destino.open("x", encoding="utf-8") as archivo:
            json.dump(datos, archivo, indent=2, ensure_ascii=False)
        print(f"Cambio de ventana {datos['resultado']}. Informe en {destino.resolve()}")
        if self.con_mando:
            print(
                f"Mando conectado en {self.muestras_conectado} muestras, "
                f"{self.desconexiones} desconexiones, "
                f"{self.completadas_start} vueltas reanudadas con Start"
            )
