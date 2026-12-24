"""Cálculo de los indicadores derivados de un intento de salto de altura.

Función pura, sin acceso a BD y sin lanzar errores por datos incompletos: cada indicador se calcula solo si existen
todos los datos que necesita; si no, queda en None. Las magnitudes medidas (ángulo de despegue, alturas del CoM,
velocidades de la pierna de balanceo, etc.) se guardan tal cual en el intento y no pasan por aquí.

Fórmulas (el documento de indicadores no las incluye; son las relaciones directas entre las magnitudes medidas):
  V_res = √(V_H² + V_V²)                        (contacto inicial y contacto final)
  α_calc = atan2(V_V_final, V_H_final)          (ángulo del vector velocidad al final del contacto, en grados)
  Pérdida horizontal (%) = (V_H_i − V_H_f) / V_H_i × 100
  Ganancia vertical = V_V_f − V_V_i
  Extensión de rodilla = ángulo final − ángulo en contacto inicial
  CoM sobre la barra (calc.) = altura máx. del CoM − altura del listón
"""

import math


def _f(x) -> float | None:
    return None if x is None else float(x)


def _resultant(h: float | None, v: float | None) -> float | None:
    if h is None or v is None:
        return None
    return math.hypot(h, v)


def compute_attempt_metrics(
    *,
    bar_height_cm: int,
    vi_horizontal_ms=None,
    vi_vertical_ms=None,
    vf_horizontal_ms=None,
    vf_vertical_ms=None,
    knee_angle_initial_deg=None,
    knee_angle_final_deg=None,
    com_peak_height_m=None,
) -> dict:
    """Devuelve los indicadores derivados (valores float o None) para un intento."""
    vi_h, vi_v = _f(vi_horizontal_ms), _f(vi_vertical_ms)
    vf_h, vf_v = _f(vf_horizontal_ms), _f(vf_vertical_ms)
    k_i, k_f = _f(knee_angle_initial_deg), _f(knee_angle_final_deg)
    com = _f(com_peak_height_m)

    angle = None
    if vf_h is not None and vf_v is not None and (vf_h != 0 or vf_v != 0):
        angle = math.degrees(math.atan2(vf_v, vf_h))

    loss = None
    if vi_h is not None and vf_h is not None and vi_h > 0:
        loss = (vi_h - vf_h) / vi_h * 100

    return {
        "v_res_initial_ms": _resultant(vi_h, vi_v),
        "v_res_final_ms": _resultant(vf_h, vf_v),
        "takeoff_angle_calc_deg": angle,
        "horizontal_loss_pct": loss,
        "vertical_gain_ms": (vf_v - vi_v) if vf_v is not None and vi_v is not None else None,
        "knee_extension_deg": (k_f - k_i) if k_f is not None and k_i is not None else None,
        "com_over_bar_calc_m": (com - bar_height_cm / 100) if com is not None else None,
    }


def has_any(metrics: dict) -> bool:
    return any(v is not None for v in metrics.values())


__all__ = ["compute_attempt_metrics", "has_any"]
