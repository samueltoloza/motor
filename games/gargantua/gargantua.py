"""Gargantua — lente gravitatoria de Schwarzschild (el demo, no el motor).

Solo usa API pública de `engine`. Las dos piezas reutilizables —el pase de
pantalla completa y el upscale— viven en `engine.render.fullscreen`; aquí está
la física.

**La configuración es un PAR, no un número de pasos.** El panel de diseño midió
que con φ_max fijo el número de pasos no mueve la geometría entre 64 y 4096
(tres cifras), mientras que con dφ congelado φ_max la mueve **cuatro órdenes de
magnitud**, y que a presupuesto fijo el error **no es monótono** en φ_max: el
óptimo depende de N. Por eso `PASOS` y `PHI_MAX` se declaran juntos y todo
informe que publique uno publica el otro.

La causa de que φ_max mande es física: los rayos casi críticos se enrollan del
orden de 10 rad cerca de la esfera de fotones antes de decidirse, y un
presupuesto de φ corto los declara «vivos» y los manda al fondo estelar.
"""

import math

import numpy as np

from engine.ecs import World
from engine.render import FullscreenPass, OffscreenTarget, RenderFeature, Upscale
from engine.rhi import (
    Binding,
    BindingType,
    BufferUsage,
    CompareFunction,
    DepthState,
    Frame,
    RenderPass,
    ShaderStage,
    TextureFormat,
)

# --- configuración normativa (el PAR, §4.1b del diseño) ----------------------

RS = 1.0
PASOS = 128
PHI_MAX = 4.8 * math.pi
R_IN = 3.0 * RS  # ISCO de Schwarzschild
R_OUT = 14.0 * RS
R_FAR = 200.0 * RS  # más allá, se considera escapado
DISTANCIA_CAMARA = 30.0 * RS  # criterio A: fijada, ver §5.2 del diseño
FOV_ESCALA = 0.30

# Sombra teórica: b_crit = (3√3/2)·r_s. Es el número contra el que mide el
# criterio A, y no es un ajuste: es geometría cerrada.
SOMBRA_TEORICA_RS = 3.0 * math.sqrt(3.0) / 2.0  # 2.598076211...

# --- modos de sabotaje (criterio G) ------------------------------------------
#
# Viven en el shader como uniforms y no en una copia del shader, porque un
# sabotaje que se siembra editando el código bajo prueba acaba probando el
# código editado. Son tres, y las tres son obligatorias:
SANO = 0
SIN_CURVATURA = 1  # (i)  quita el término (3/2)·r_s·u²: la sombra colapsa a 1,0 r_s
DOPPLER_INVERTIDO = 2  # (ii) voltea el sentido de rotación del disco
SOMBRA_PINTADA = 3  # (iii) sustituye el raymarch por un test de radio en pantalla

WGSL_FS = """
struct P {
  cam:   vec4f,   // xyz = posicion de camara, w = r_s
  right: vec4f,   // xyz = eje derecho de imagen, w = aspecto
  up:    vec4f,   // xyz = eje arriba de imagen
  fwd:   vec4f,   // xyz = direccion de vista
  cfg:   vec4f,   // x = N, y = phi_max, z = r_in, w = r_out
  disco: vec4f,   // x = sentido, y = curvatura, z = exposicion, w = r_far
  extra: vec4f,   // x = pintada, y = radio pintado, zw = libres
};
@group(0) @binding(0) var<uniform> p: P;

const PI: f32 = 3.141592653589793;

// Fondo estelar procedural. Determinista y sin assets.
//
// NOTA para el criterio H2: este hash usa `sin` de argumento grande, cuya
// precisión la especificación de WGSL no fija — es propiedad del compilador del
// driver. Por eso H2 se enuncia sobre el estadistico del criterio A y con
// tolerancia de 1 LSB, y NO bit a bit.
fn estrellas(d: vec3f) -> vec3f {
  let a = floor(d * 220.0);
  let hsh = fract(sin(dot(a, vec3f(12.9898, 78.233, 37.719))) * 43758.5453);
  let brillo = select(0.0, pow(hsh, 40.0) * 3.0, hsh > 0.972);
  return vec3f(brillo) * vec3f(0.85, 0.9, 1.0) + vec3f(0.008, 0.009, 0.016);
}

// Rampa de color por temperatura. NO es un Planck espectral: §6 del diseño
// renuncia al renderer espectral, y el criterio B2 se define sobre g^4
// bolometrico, que es lo que el sabotaje necesita. Lo que esta rampa conserva
// es el orden: mas caliente, mas azul.
fn cuerpo_negro(t: f32) -> vec3f {
  let x = clamp(t, 0.0, 1.6);
  return vec3f(
    clamp(1.35 * x, 0.0, 1.0),
    clamp(1.05 * x * x, 0.0, 1.0),
    clamp(0.75 * x * x * x, 0.0, 1.0)
  );
}

// Brillo observado del disco en el punto de cruce.
//
// Emisividad de Shakura-Sunyaev CON la condicion de borde de par nulo:
//     I_em ∝ (1 − √(r_in/r)) / r³
// El maximo cae en (49/36)·r_in ≈ 4,08 r_s, NO pegado al borde interior. Usar
// (r_in/r)^0,75 como brillo —que es el perfil de TEMPERATURA elevado como si
// fuera flujo— sube el disco exterior 3,8x a r=14 r_s, y un disco exterior
// sobrebrillante recorta la region negra justo donde mide el criterio A.
//
// Corrimiento total, con beaming:
//     g = √(1 − 3M/r) / (1 − Ω·b)     Ω = ±√(M/r³)     I_obs = g⁴·I_em
// `b` es el momento angular del foton por unidad de energia PROYECTADO SOBRE EL
// EJE DEL DISCO, con signo. Sin el signo no hay beaming: el factor √(1−r_s/r)
// que parece un `g` incompleto es en realidad el `g` de un emisor EN REPOSO, y
// da contraste 1,00x donde la fisica da 81x en la ISCO.
fn disco_color(r: f32, rs: f32, b_eje: f32, sentido: f32, expo: f32, r_in: f32) -> vec3f {
  let M = 0.5 * rs;
  let em = max(1.0 - sqrt(r_in / r), 0.0) / (r * r * r);
  let rp = (49.0 / 36.0) * r_in;
  let em_max = (1.0 / 7.0) / (rp * rp * rp);
  let i_em = em / em_max;

  let omega = sentido * sqrt(M / (r * r * r));
  let g_num = sqrt(max(1.0 - 3.0 * M / r, 1e-6));
  let g = g_num / max(1.0 - omega * b_eje, 1e-3);
  let g2 = g * g;
  let i_obs = g2 * g2 * i_em;
  let t_obs = g * pow(max(i_em, 1e-8), 0.25);
  return cuerpo_negro(t_obs) * i_obs * expo;
}

@fragment
fn fs(in: VSOut) -> @location(0) vec4f {
  let rs = p.cam.w;
  let aspecto = p.right.w;
  let uv = vec2f(in.uv.x * aspecto, in.uv.y);

  // SABOTAJE (iii): sombra pintada. Ni raymarch ni curvatura: un test de radio.
  // El criterio A NO PUEDE cazarla por construccion —mide el radio de un disco
  // negro y aqui hay un disco negro del tamano correcto— y por eso existe B1.
  if (p.extra.x > 0.5) {
    if (length(uv) < p.extra.y) { return vec4f(0.0, 0.0, 0.0, 1.0); }
    let d = normalize(p.fwd.xyz + p.right.xyz * uv.x + p.up.xyz * uv.y);
    return vec4f(pow(estrellas(d), vec3f(1.0 / 2.2)), 1.0);
  }

  let dir = normalize(p.fwd.xyz + p.right.xyz * uv.x + p.up.xyz * uv.y);
  let C = p.cam.xyz;
  let r0 = length(C);

  // El rayo vive en el plano que contienen C y dir: Schwarzschild es
  // esfericamente simetrico, asi que se integra una ODE de 2 variables en vez
  // de las cuatro coordenadas.
  let nv = cross(C, dir);
  let nl = length(nv);
  if (nl < 1e-7) {
    // Rayo radial: o cae recto o escapa recto. No hay plano que definir.
    let cae = dot(dir, C) < 0.0;
    if (cae) { return vec4f(0.0, 0.0, 0.0, 1.0); }
    return vec4f(pow(estrellas(dir), vec3f(1.0 / 2.2)), 1.0);
  }
  let nhat = nv / nl;
  let b1 = C / r0;
  let b2 = normalize(cross(nhat, b1));

  let cr = dot(dir, b1);
  let ct = dot(dir, b2);
  var u = 1.0 / r0;
  var du = -cr / (r0 * ct);

  // Invariante de la ODE: b² = 1/(du² + u² − r_s·u³). Es constante a lo largo
  // del rayo, asi que se calcula UNA vez.
  let inv = du * du + u * u - rs * u * u * u;
  let b = inverseSqrt(max(inv, 1e-12));
  // Proyeccion sobre el eje del disco (+y): es lo que entra en el Doppler.
  let b_eje = b * nhat.y;

  let N = i32(p.cfg.x);
  let h = p.cfg.y / f32(N);
  let r_in = p.cfg.z;
  let r_out = p.cfg.w;
  let u_far = 1.0 / p.disco.w;
  let curv = p.disco.y;
  let sentido = p.disco.x;

  // CRUCE DEL DISCO EN FORMA CERRADA. El plano del disco es y=0 y en el plano
  // del rayo y(φ) = (cos φ·b1y + sin φ·b2y)/u con u>0 siempre, luego el cruce
  // es exactamente la raiz del numerador: φ_c = atan2(−b1y, b2y) + nπ.
  //
  // Un `atan2` por RAYO, fuera del bucle. Evaluar el radio en el extremo del
  // paso —lo natural— clasifica mal el 4,28 % de los pixeles a N=64 con |dr|/r
  // p90 = 140 %; interpolado, 4 pixeles de 57.600 con p90 = 0,001 %. El cruce
  // interpolado a 64 pasos bate al extremo de paso a 1.024.
  let denom = abs(b1.y) + abs(b2.y);
  let phi_c0 = atan2(-b1.y, b2.y);

  var phi = 0.0;
  var color = vec3f(0.0);
  var resuelto = false;

  for (var i = 0; i < N; i = i + 1) {
    // RK4 sobre u'' = curv·1.5·rs·u² − u. El factor `curv` ES la relatividad
    // general: a cero sale la linea recta de Newton, y ese es el sabotaje (i).
    let k1u = du;
    let k1d = curv * 1.5 * rs * u * u - u;
    let u2 = u + 0.5 * h * k1u;
    let k2u = du + 0.5 * h * k1d;
    let k2d = curv * 1.5 * rs * u2 * u2 - u2;
    let u3 = u + 0.5 * h * k2u;
    let k3u = du + 0.5 * h * k2d;
    let k3d = curv * 1.5 * rs * u3 * u3 - u3;
    let u4 = u + h * k3u;
    let k4u = du + h * k3d;
    let k4d = curv * 1.5 * rs * u4 * u4 - u4;

    let un = u + (h / 6.0) * (k1u + 2.0 * k2u + 2.0 * k3u + k4u);
    let dun = du + (h / 6.0) * (k1d + 2.0 * k2d + 2.0 * k3d + k4d);
    let phin = phi + h;

    // El disco PRIMERO: su cruce es exacto y el de captura no. Con dφ = 0,118
    // rad la ambiguedad es despreciable, y si el rayo se esta cayendo el propio
    // r_in descarta el cruce.
    if (denom > 1e-7) {
      let k = floor((phi - phi_c0) / PI) + 1.0;
      let phic = phi_c0 + k * PI;
      if (phic > phi && phic <= phin) {
        let t = (phic - phi) / h;
        let t2 = t * t;
        let t3 = t2 * t;
        // Hermite cubico de u, con u y du ya disponibles en los dos extremos.
        let uc = (2.0 * t3 - 3.0 * t2 + 1.0) * u
               + (t3 - 2.0 * t2 + t) * h * du
               + (-2.0 * t3 + 3.0 * t2) * un
               + (t3 - t2) * h * dun;
        if (uc > 0.0) {
          let rc = 1.0 / uc;
          if (rc > r_in && rc < r_out) {
            color = disco_color(rc, rs, b_eje, sentido, p.disco.z, r_in);
            resuelto = true;
            break;
          }
        }
      }
    }

    if (un >= 1.0 / rs) {
      color = vec3f(0.0, 0.0, 0.0);   // capturado: la sombra
      resuelto = true;
      break;
    }
    if (un <= u_far || un <= 0.0) {
      // Escapa. La direccion asintotica de un rayo que se va al infinito es la
      // RADIAL, no la diferencia finita entre dos pasos: a paso grueso esa
      // diferencia es ruido.
      let uu = select(un, u, un <= 0.0);
      let pos = (cos(phin) * b1 + sin(phin) * b2) / max(uu, 1e-9);
      color = estrellas(normalize(pos));
      resuelto = true;
      break;
    }

    u = un;
    du = dun;
    phi = phin;
  }

  if (!resuelto) {
    // Se agoto el presupuesto de φ cerca de la esfera de fotones. El signo de
    // du decide: u creciendo es r decreciendo, o sea cayendo.
    if (du > 0.0) {
      color = vec3f(0.0, 0.0, 0.0);
    } else {
      let pos = (cos(phi) * b1 + sin(phi) * b2) / max(u, 1e-9);
      color = estrellas(normalize(pos));
    }
  }
  // Gamma. No es cosmetica: el criterio A deriva su umbral de negro del suelo
  // del cielo CODIFICADO, y sin gamma ese suelo baja a 2-4/255 y la inundacion
  // del estimador se come la imagen entera (+419 % medido).
  return vec4f(pow(max(color, vec3f(0.0)), vec3f(1.0 / 2.2)), 1.0);
}
"""


class GargantuaFeature(RenderFeature):
    """Raymarch offscreen en `extract()`, upscale en el pase de escena.

    El raymarch abre **su propio pase** por dos razones medidas: el escalado de
    resolución lo exige (`RenderPass` no expone `set_viewport`) y así lleva
    timestamp propio, que es lo que el criterio C necesita para publicar el
    tiempo de GPU **por pase**.
    """

    __slots__ = (
        "_alto",
        "_ancho",
        "_color_format",
        "_datos",
        "_gfx",
        "_pase",
        "_target",
        "_ub",
        "_upscale",
        "exposicion",
        "fraccion",
        "modo",
        "pasos",
        "phi_max",
        "sentido",
    )

    def __init__(
        self,
        gfx,
        *,
        ancho: int,
        alto: int,
        fraccion: float = 1.0,
        pasos: int = PASOS,
        phi_max: float = PHI_MAX,
        exposicion: float = 1.0,
        modo: int = SANO,
        sentido: float = 1.0,
    ) -> None:
        self._gfx = gfx
        self._ancho = ancho
        self._alto = alto
        self.fraccion = fraccion
        self.pasos = pasos
        self.phi_max = phi_max
        self.exposicion = exposicion
        self.modo = modo
        self.sentido = sentido
        self._datos = np.zeros(28, dtype=np.float32)  # 7 vec4
        self._target: OffscreenTarget | None = None
        self._pase: FullscreenPass | None = None
        self._upscale: Upscale | None = None
        self._ub = None
        self._color_format = None

    # -- construcción --------------------------------------------------------

    def build(self, world: World, color_format: TextureFormat) -> None:
        gfx = self._gfx
        self._color_format = color_format
        self._ub = gfx.create_buffer(
            size=self._datos.nbytes,
            usage=BufferUsage.UNIFORM | BufferUsage.COPY_DST,
            label="gargantua-ub",
        )
        self._target = OffscreenTarget(
            gfx,
            ancho=max(int(self._ancho * self.fraccion), 1),
            alto=max(int(self._alto * self.fraccion), 1),
            formato=TextureFormat.RGBA8_UNORM,
            label="gargantua",
        )
        self._pase = FullscreenPass(
            gfx,
            fragment_wgsl=WGSL_FS,
            bindings=(
                Binding(slot=0, type=BindingType.UNIFORM_BUFFER, visibility=ShaderStage.FRAGMENT),
            ),
            entries=(self._ub,),
            color_format=TextureFormat.RGBA8_UNORM,
            label="gargantua",
        )
        self._upscale = Upscale(
            gfx,
            self._target,
            color_format=color_format,
            # El pase de escena trae DepthAttachment y el upscale lo comparte,
            # así que el pipeline tiene que declarar profundidad aunque no la
            # use. ALWAYS + write=False: pasa siempre y no escribe.
            depth=DepthState(compare=CompareFunction.ALWAYS, write=False),
            label="gargantua-upscale",
        )

    @property
    def target(self) -> OffscreenTarget:
        """El fotograma nativo, ANTES del upscale. Es donde mide el criterio A."""
        return self._target

    def set_camara(self, distancia: float = DISTANCIA_CAMARA, inclinacion: float = 0.055) -> None:
        """Cámara mirando al centro desde `distancia`, con una inclinación
        pequeña sobre el plano del disco (si fuera exactamente 0 el disco se
        vería de canto y no habría imagen secundaria que juzgar)."""
        aspecto = self._target.ancho / max(self._target.alto, 1)
        y = distancia * math.sin(inclinacion)
        z = -distancia * math.cos(inclinacion)
        d = self._datos
        d[0:3] = (0.0, y, z)
        d[3] = RS
        d[4:7] = (FOV_ESCALA, 0.0, 0.0)
        d[7] = aspecto
        # up = fwd × right̂, que con fwd = (0, −sin i, cos i) y right̂ = (1,0,0)
        # da (0, cos i, sin i). Con el signo de z cambiado la cámara queda
        # zurda y el disco se inclina al revés que la vista.
        d[8:11] = (0.0, FOV_ESCALA * math.cos(inclinacion), FOV_ESCALA * math.sin(inclinacion))
        fwd = np.array([0.0, -y, -z], dtype=np.float64)
        fwd /= np.linalg.norm(fwd)
        d[12:15] = fwd
        d[16] = float(self.pasos)
        d[17] = float(self.phi_max)
        d[18] = R_IN
        d[19] = R_OUT
        sentido = self.sentido * (-1.0 if self.modo == DOPPLER_INVERTIDO else 1.0)
        d[20] = sentido
        d[21] = 0.0 if self.modo == SIN_CURVATURA else 1.0
        d[22] = self.exposicion
        d[23] = R_FAR
        d[24] = 1.0 if self.modo == SOMBRA_PINTADA else 0.0
        # El radio pintado se elige para que el saboteador (iii) sea CREÍBLE:
        # exactamente el tamaño angular de la sombra teórica en coordenadas de
        # imagen. Un saboteador con el radio equivocado lo cazaría el criterio A
        # por accidente, y entonces no demostraría nada.
        d[25] = SOMBRA_TEORICA_RS * RS / (distancia * FOV_ESCALA)

    # -- frame ---------------------------------------------------------------

    def extract(self, frame: Frame) -> int:
        """Sube el uniform y **abre su propio pase** para el raymarch offscreen.

        El contrato documentado de `extract()` decía «sube al GPU lo que este
        frame necesita»; con el pase propio hace más que eso, y se declara aquí
        en vez de dejar el docstring del ABC mintiendo.
        """
        self.set_camara()
        gfx = self._gfx
        gfx.write_buffer(self._ub, self._datos)
        rp = frame.render_pass(colors=(self._target.attachment(),), label="gargantua")
        self._pase.draw(rp)
        rp.end()
        return self._datos.nbytes

    def render(self, render_pass: RenderPass) -> None:
        self._upscale.draw(render_pass)
