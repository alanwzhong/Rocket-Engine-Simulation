"""
Educational flight model for the Flight Missions: a launcher's ascent to orbit, coasts, and orbit changes.

It returns timestamped flight states, the events along the way and the orbital elements the mission
objectives check, so the scoring, the checklist and the Launch Replay all read ONE result.

ASSUMPTIONS
-----------
* Planar point mass in the orbital plane (2-D, inertial frame centred on a spherical Earth); the launch
  site's latitude only sets the starting inclination (a due-east launch has inclination = latitude) and the
  eastward boost from Earth's rotation. Inclination changes are tracked as a number, not flown in 3-D.
* Inverse-square gravity (no J2), no Moon or Sun.
* Drag: exponential atmosphere rho = 1.225 exp(-h / 8.5 km) with a fixed drag area, relative to an
  atmosphere that turns with the Earth.
* Engines: constant mass flow; the first stage's Isp falls linearly with outside pressure between its vacuum
  and sea-level values (U.S. Standard Atmosphere 1976 below 86 km, vacuum above).
* Guidance is SCRIPTED, not optimised: vertical rise, a pitch-over by the chosen angle, a gravity turn
  (thrust along the air-relative velocity) on stage 1; stage 2 steers to hold the target altitude (its radial
  thrust balances gravity minus the centrifugal term, plus a correction towards the target height with zero
  climb rate) towards a low parking orbit (at most 200 km) and cuts off once the horizontal speed reaches
  orbital speed; a coast to apoapsis and a circularisation burn follow, then a Hohmann raise (two burns) to the
  target altitude with whatever propellant stage 2 has left.
* Coasts follow exact Kepler orbits. Circularisation, transfer and plane-change burns are IMPULSIVE
  (instantaneous); their propellant comes from the rocket equation, so a stage can run short. A transfer
  apogee is taken to lie on the line of nodes, so an inclination change at apogee requires
  sqrt(va^2 + vc^2 - 2*va*vc*cos(di)) and leaves the post-burn velocity in the new plane.
* After a payload release, dv_left is the remaining delta-v of the last active stage at its post-release mass.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .atmosphere import pressure as atm_pressure
from .gas import G0

MU = 3.986004418e14            # m^3/s^2, Earth's gravitational parameter
R_EARTH = 6.378137e6           # m, equatorial radius
OMEGA_EARTH = 7.2921159e-5     # rad/s, sidereal rotation rate
SIDEREAL_DAY = 2 * math.pi / OMEGA_EARTH     # 86164.1 s: a geostationary orbit has exactly this period
GEO_RADIUS = (MU * (SIDEREAL_DAY / (2 * math.pi)) ** 2) ** (1 / 3)     # 42 164 km
P0 = 101325.0
INSERTION_KM = 200.0           # the ascent inserts into a low parking orbit; stage 2 then raises it (Hohmann)


@dataclass(frozen=True)
class Stage:
    name: str
    m_prop: float              # kg
    m_dry: float               # kg
    thrust_vac: float = 0.0    # N (0 for a kick stage that only does impulsive burns)
    isp_vac: float = 340.0     # s
    isp_sl: float = 340.0      # s

    @property
    def mdot(self):
        return self.thrust_vac / (self.isp_vac * G0) if self.thrust_vac else 0.0


@dataclass(frozen=True)
class Vehicle:
    stages: tuple              # (stage 1, stage 2)
    payload: float             # kg
    kick: Stage | None = None  # optional upper stage for orbit changes (impulsive burns only)
    cd_area: float = 3.0       # m^2, drag coefficient x frontal area


@dataclass(frozen=True)
class FlightPlan:
    pitch_kick_deg: float = 3.0           # pitch-over from vertical at the end of the vertical rise
    target_apoapsis_km: float = 300.0     # target circular orbit altitude (parking orbit, then a Hohmann raise)
    circularize: bool = True              # impulsive burn at apoapsis with stage 2's remaining propellant
    latitude_deg: float = 28.5            # launch site (due-east launch: starting inclination)
    release: str = "none"                 # "none", "cutoff" (at stage-2 cutoff) or "orbit" (after circularising)
    transfer_apogee_km: float | None = None   # kick stage: Hohmann transfer from the parking orbit
    plane_change_deg: float = 0.0         # kick stage: inclination removed at the transfer apogee


@dataclass
class FlightResult:
    t: np.ndarray
    x: np.ndarray
    y: np.ndarray
    altitude: np.ndarray
    downrange: np.ndarray
    speed: np.ndarray
    thrust: np.ndarray
    mass: np.ndarray
    events: list                          # [(name, t)]
    orbit: dict                           # final elements: see orbit_elements(), plus inclination_deg
    released: bool = False
    release_orbit: dict | None = None     # elements of the payload's orbit at release
    release_t: float | None = None
    target_radius: float | None = None
    crashed: bool = False
    dv_left: float = 0.0                  # m/s the last active stage could still give (post-release mass)
    note: str = ""
    log: list = field(default_factory=list)
    R_earth: float = R_EARTH


# ---------------------------------------------------------------- orbital mechanics helpers
def orbit_elements(r, v):
    """Planar elements of a state: a, e, perigee and apogee altitudes, period, argument of periapsis, true anomaly."""
    r, v = np.asarray(r, float), np.asarray(v, float)
    rn, vn = float(np.hypot(*r)), float(np.hypot(*v))
    h = float(r[0] * v[1] - r[1] * v[0])
    eps = vn * vn / 2 - MU / rn
    e_vec = ((vn * vn - MU / rn) * r - float(r @ v) * v) / MU
    e = float(np.hypot(*e_vec))
    a = -MU / (2 * eps) if abs(eps) > 1e-12 else math.inf
    p = h * h / MU
    rp = p / (1 + e)
    ra = p / (1 - e) if e < 1 else math.inf
    w = math.atan2(e_vec[1], e_vec[0]) if e > 1e-9 else math.atan2(r[1], r[0])
    nu = math.atan2(r[1], r[0]) - w
    period = 2 * math.pi * math.sqrt(a ** 3 / MU) if e < 1 and a > 0 else math.inf
    return dict(a=a, e=e, h=h, p=p, rp=rp, ra=ra, perigee_km=(rp - R_EARTH) / 1e3,
                apogee_km=(ra - R_EARTH) / 1e3 if math.isfinite(ra) else math.inf, period=period, w=w,
                nu=(nu + math.pi) % (2 * math.pi) - math.pi, bound=e < 1 and math.isfinite(a) and a > 0)


def _mean_anomaly(nu, e):
    E = 2 * math.atan2(math.sqrt(1 - e) * math.sin(nu / 2), math.sqrt(1 + e) * math.cos(nu / 2))
    return E - e * math.sin(E)


def _state_at(el, nu):
    p, e, w, h = el["p"], el["e"], el["w"], el["h"]
    r = p / (1 + e * math.cos(nu))
    ang = nu + w
    pos = np.array([r * math.cos(ang), r * math.sin(ang)])
    vr, vt = MU / h * e * math.sin(nu), MU / h * (1 + e * math.cos(nu))
    vel = np.array([vr * math.cos(ang) - vt * math.sin(ang), vr * math.sin(ang) + vt * math.cos(ang)])
    return pos, vel


def _mean_unwrapped(nu, e):
    """Mean anomaly that keeps growing past +-pi (so coast times are monotonic)."""
    k = math.floor((nu + math.pi) / (2 * math.pi))
    return _mean_anomaly(nu - 2 * math.pi * k, e) + 2 * math.pi * k


def coast(r, v, nu_end=None, dt_max=None, n=120):
    """Kepler coast from (r, v): to the true anomaly nu_end (e.g. pi = apoapsis), or for dt_max seconds.
    Returns [(time since start, r, v)] samples, the first one being the start."""
    el = orbit_elements(r, v)
    e, nu0 = el["e"], el["nu"]
    if not el["bound"]:
        raise ValueError("hyperbolic coast not supported")
    if el["h"] == 0.0:
        raise ValueError("radial coast not supported")
    if nu_end is None and dt_max is None:
        raise ValueError("specify nu_end or dt_max")
    if dt_max is not None and dt_max < 0.0:
        raise ValueError("dt_max must be non-negative")
    n_mean = math.sqrt(MU / el["a"] ** 3)
    M0 = _mean_unwrapped(nu0, e)
    out = []
    if nu_end is not None:
        end = nu_end
        while end <= nu0 + 1e-9:
            end += 2 * math.pi
        for nu in np.linspace(nu0, end, n):
            pos, vel = _state_at(el, nu)
            out.append(((_mean_unwrapped(nu, e) - M0) / n_mean, pos, vel))
    else:
        for dt_ in np.linspace(0.0, dt_max, n):
            M = math.fmod(M0 + n_mean * dt_, 2.0 * math.pi)
            if M < 0.0:
                M += 2.0 * math.pi
            # Bracketed Newton-Raphson on [0, 2*pi] guarantees convergence even for e -> 1.
            lo, hi = 0.0, 2.0 * math.pi
            E = math.pi if e > 0.8 else M
            for _ in range(40):
                f_val = E - e * math.sin(E) - M
                if abs(f_val) <= 1e-13:
                    break
                if f_val < 0.0:
                    lo = max(lo, E)
                else:
                    hi = min(hi, E)
                df = 1.0 - e * math.cos(E)
                cand = E - f_val / df if df > 1e-12 else 0.5 * (lo + hi)
                E = cand if lo < cand < hi else 0.5 * (lo + hi)
            nu = 2 * math.atan2(math.sqrt(1 + e) * math.sin(E / 2), math.sqrt(1 - e) * math.cos(E / 2))
            pos, vel = _state_at(el, nu)
            out.append((dt_, pos, vel))
    return out


def rocket_dv(stage: Stage, m_total: float, m_prop: float) -> float:
    return stage.isp_vac * G0 * math.log(m_total / max(m_total - m_prop, 1e-9)) if m_prop > 0 else 0.0


def prop_for_dv(stage: Stage, m_total: float, dv: float) -> float:
    return m_total * (1 - math.exp(-dv / (stage.isp_vac * G0)))


# ---------------------------------------------------------------- the flight
def simulate_flight(vehicle: Vehicle, plan: FlightPlan, dt: float = 0.5) -> FlightResult:
    """Fly the plan: ascent (integrated), then Kepler coasts and impulsive burns. Never raises for a bad plan."""
    s1, s2 = vehicle.stages
    lat = math.radians(plan.latitude_deg)
    final_r = R_EARTH + plan.target_apoapsis_km * 1e3
    target_r = R_EARTH + min(plan.target_apoapsis_km, INSERTION_KM) * 1e3     # ascent: a low parking orbit
    T, X, Y, A, V, F, M = [], [], [], [], [], [], []
    events, log = [("Lift-off", 0.0)], []

    def record(t, r, v, thrust, m):
        T.append(t); X.append(r[0]); Y.append(r[1]); A.append(float(np.hypot(*r)) - R_EARTH)
        V.append(float(np.hypot(*v))); F.append(thrust); M.append(m)

    # ---- powered ascent (RK4)
    r = np.array([R_EARTH, 0.0])
    w_air = OMEGA_EARTH * math.cos(lat)          # the air (and the pad) turn with the ground at this latitude
    v = np.array([0.0, w_air * R_EARTH])         # Earth's rotation: eastward = +y here
    m = s1.m_prop + s1.m_dry + s2.m_prop + s2.m_dry + vehicle.payload + (
        vehicle.kick.m_prop + vehicle.kick.m_dry if vehicle.kick else 0.0)
    prop1, prop2 = s1.m_prop, s2.m_prop
    t, stage, t_vert, t_kick = 0.0, 1, 10.0, 6.0
    TAU = 60.0
    thrust_now, m_now = [s1.thrust_vac], [1.0]        # read by direction() (current thrust and mass)
    crashed, cutoff = False, False
    kick = math.radians(plan.pitch_kick_deg)

    def accel(r, v, m, thrust_dir, thrust):
        rn = float(np.hypot(*r))
        g = -MU * r / rn ** 3
        h = rn - R_EARTH
        v_rel = v - w_air * np.array([-r[1], r[0]])
        rho = 1.225 * math.exp(-max(h, 0.0) / 8500.0) if h < 150e3 else 0.0
        drag = -0.5 * rho * vehicle.cd_area * float(np.hypot(*v_rel)) * v_rel / m
        return g + drag + thrust / m * thrust_dir

    def direction(r, v, t):
        up = r / np.hypot(*r)
        east = np.array([-up[1], up[0]])
        if stage == 1:
            if t < t_vert:
                return up
            if t < t_vert + t_kick:
                a = kick * (t - t_vert) / t_kick
                return math.cos(a) * up + math.sin(a) * east
            v_rel = v - w_air * np.array([-r[1], r[0]])
            vrn = float(np.hypot(*v_rel))
            d = v_rel / vrn if vrn > 1e-9 else up
            return d if float(d @ up) > -0.2 else math.cos(kick) * up + math.sin(kick) * east
        # stage 2: altitude-hold steering. The radial part of the thrust supplies gravity minus the centrifugal
        # term, plus a correction that brings the vehicle to the target radius with zero climb rate (time
        # constant TAU); the rest of the thrust builds horizontal speed.
        rn = float(np.hypot(*r))
        v_r, v_t = float(v @ up), float(v @ east)
        need = MU / rn ** 2 - v_t ** 2 / rn + (target_r - rn) / TAU ** 2 - 2 * v_r / TAU
        s_ = max(-0.6, min(0.95, need / max(thrust_now[0] / m_now[0], 1e-9)))
        return s_ * up + math.sqrt(1 - s_ * s_) * east

    record(t, r, v, s1.thrust_vac, m)
    while t < 1500:
        h = float(np.hypot(*r)) - R_EARTH
        if stage == 1:
            frac_p = min(atm_pressure(max(h, 0.0)) if h < 86e3 else 0.0, P0) / P0
            isp = s1.isp_vac - (s1.isp_vac - s1.isp_sl) * frac_p
            thrust, mdot = s1.mdot * isp * G0, s1.mdot
        elif stage == 2:
            thrust, mdot = s2.thrust_vac, s2.mdot
        else:
            thrust, mdot = 0.0, 0.0
        thrust_now[0], m_now[0] = thrust, m
        d = direction(r, v, t) if thrust > 0 else np.zeros(2)
        step = dt
        if stage == 1 and mdot * step > prop1:
            step = prop1 / mdot
        if stage == 2 and mdot * step > prop2:
            step = prop2 / mdot
        k1v = accel(r, v, m, d, thrust); k1r = v
        k2v = accel(r + k1r * step / 2, v + k1v * step / 2, m - mdot * step / 2, d, thrust); k2r = v + k1v * step / 2
        k3v = accel(r + k2r * step / 2, v + k2v * step / 2, m - mdot * step / 2, d, thrust); k3r = v + k2v * step / 2
        k4v = accel(r + k3r * step, v + k3v * step, m - mdot * step, d, thrust); k4r = v + k3v * step
        r = r + step / 6 * (k1r + 2 * k2r + 2 * k3r + k4r)
        v = v + step / 6 * (k1v + 2 * k2v + 2 * k3v + k4v)
        m -= mdot * step
        t += step
        if stage == 1:
            prop1 -= mdot * step
        elif stage == 2:
            prop2 -= mdot * step
        record(t, r, v, thrust, m)
        if float(np.hypot(*r)) < R_EARTH:
            crashed = True
            events.append(("Impact", t))
            break
        if stage == 1 and abs(t - (t_vert + t_kick)) < dt / 2:
            events.append((f"Pitch-over ({plan.pitch_kick_deg:g}°)", t))
        if stage == 1 and prop1 <= 1e-6:
            events.append(("Stage 1 burnout and separation", t))
            m -= s1.m_dry
            stage = 2
            events.append(("Stage 2 ignition", t))
            continue
        if stage == 2:
            el = orbit_elements(r, v)
            rn = float(np.hypot(*r))
            up_ = r / rn
            v_t = float(v @ np.array([-up_[1], up_[0]]))
            if el["bound"] and (v_t >= math.sqrt(MU / rn) or el["rp"] >= target_r - 5e3) and rn > R_EARTH + 80e3:
                cutoff = True                              # horizontal speed reached orbital speed
                events.append((f"Stage 2 cutoff: orbit {el['perigee_km']:.0f} × {el['apogee_km']:.0f} km", t))
                break
            if prop2 <= 1e-6:
                events.append(("Stage 2 propellant depleted", t))
                break
    el = orbit_elements(r, v)
    res = dict(stage2_prop_left=max(prop2, 0.0), m=m)
    released, release_orbit, release_t = False, None, None
    inclination = abs(plan.latitude_deg)

    def release_now(tag):
        nonlocal released, release_orbit, release_t, m
        if released or plan.release == "none":
            return
        released, release_orbit, release_t = True, dict(orbit_elements(r, v), inclination_deg=inclination), t
        m -= vehicle.payload
        events.append((f"Payload released ({tag})", t))

    def coast_to(nu_end=None, dt_max=None):
        nonlocal r, v, t
        for dt_, p_, v_ in coast(r, v, nu_end=nu_end, dt_max=dt_max)[1:]:
            record(t + dt_, p_, v_, 0.0, m)
        t = T[-1]
        r, v = np.array([X[-1], Y[-1]]), v_

    if not crashed and cutoff and plan.release == "cutoff":
        release_now("at stage-2 cutoff")
    # ---- coast to apoapsis and circularise with what is left in stage 2
    if not crashed and el["bound"]:
        if plan.circularize and cutoff:
            coast_to(nu_end=math.pi)
            events.append(("Coast to apoapsis", t))
            v_circ = math.sqrt(MU / float(np.hypot(*r)))
            vn = float(np.hypot(*v))
            need = max(v_circ - vn, 0.0)
            have = rocket_dv(s2, m, res["stage2_prop_left"])
            dv = min(need, have)
            used = min(prop_for_dv(s2, m, dv), res["stage2_prop_left"])
            m -= used
            res["stage2_prop_left"] -= used
            v = v / vn * (vn + dv)
            record(t, r, v, 0.0, m)
            events.append((f"Circularisation burn Δv {dv:.0f} m/s" + ("" if dv >= need - 0.5 else " (ran short)"), t))
            el = orbit_elements(r, v)
            if el["rp"] > R_EARTH + 80e3:
                events.append((f"Orbit insertion ({(el['ra'] - R_EARTH) / 1e3:.0f} km parking orbit)", t))
            # ---- raise to the target altitude with what is left in stage 2 (Hohmann: two impulsive burns)
            if el["rp"] > R_EARTH + 80e3 and final_r > el["ra"] + 5e3:
                r1 = float(np.hypot(*r)); vn = float(np.hypot(*v))
                v_need = math.sqrt(max(MU * (2 / r1 - 2 / (r1 + final_r)), 0.0)) if r1 + final_r > 0 else 0.0
                need1 = v_need - vn
                dv1 = min(max(need1, 0.0), rocket_dv(s2, m, res["stage2_prop_left"]))
                used = min(prop_for_dv(s2, m, dv1), res["stage2_prop_left"])
                m -= used; res["stage2_prop_left"] -= used
                v = v / vn * (vn + dv1)
                record(t, r, v, 0.0, m)
                events.append((f"Raise burn Δv {dv1:.0f} m/s" + (" (ran short)" if dv1 < need1 - 0.5 else ""), t))
                if orbit_elements(r, v)["bound"]:
                    coast_to(nu_end=math.pi)
                    ra_ = float(np.hypot(*r)); va = float(np.hypot(*v))
                    need2 = math.sqrt(MU / ra_) - va
                    dv2 = min(max(need2, 0.0), rocket_dv(s2, m, res["stage2_prop_left"]))
                    used = min(prop_for_dv(s2, m, dv2), res["stage2_prop_left"])
                    m -= used; res["stage2_prop_left"] -= used
                    v = v / va * (va + dv2)
                    record(t, r, v, 0.0, m)
                    events.append((f"Circularise at {(ra_ - R_EARTH) / 1e3:.0f} km, Δv {dv2:.0f} m/s"
                                   + (" (ran short)" if dv2 < need2 - 0.5 else ""), t))
                el = orbit_elements(r, v)
            if (not (vehicle.kick and plan.transfer_apogee_km is not None)
                    and el["bound"] and el["rp"] > R_EARTH + 80e3):
                release_now("in the target orbit")
        # ---- kick stage: Hohmann transfer and apogee burn (with a plane change)
        if vehicle.kick and plan.transfer_apogee_km is not None and el["rp"] > R_EARTH + 80e3:
            ks = vehicle.kick
            m -= s2.m_dry + res["stage2_prop_left"]       # stage 2 separates
            res["stage2_prop_left"] = 0.0
            kick_prop = ks.m_prop
            r1 = float(np.hypot(*r)); r2 = R_EARTH + plan.transfer_apogee_km * 1e3
            vn = float(np.hypot(*v))
            v_need = math.sqrt(max(MU * (2 / r1 - 2 / (r1 + r2)), 0.0)) if r1 + r2 > 0 else 0.0
            dv1 = min(max(v_need - vn, 0.0), rocket_dv(ks, m, kick_prop))
            used = min(prop_for_dv(ks, m, dv1), kick_prop); m -= used; kick_prop -= used
            v = v / vn * (vn + dv1)
            record(t, r, v, 0.0, m)
            events.append((f"Transfer burn Δv {dv1:.0f} m/s", t))
            el = orbit_elements(r, v)
            if el["bound"]:
                coast_to(nu_end=math.pi)
                events.append(("Transfer apogee", t))
                ra_ = float(np.hypot(*r)); va = float(np.hypot(*v))
                vc = math.sqrt(MU / ra_)
                di = math.radians(min(max(plan.plane_change_deg, 0.0), inclination))
                target = np.array([vc * math.cos(di), vc * math.sin(di)])      # (along track, out of plane)
                dvec = target - np.array([va, 0.0])
                have = rocket_dv(ks, m, kick_prop)
                need = float(np.hypot(*dvec))
                dv2 = min(need, have)
                new = np.array([va, 0.0]) + (dvec / need * dv2 if need > 0 else 0.0)
                used = min(prop_for_dv(ks, m, dv2), kick_prop); m -= used; kick_prop -= used
                inclination = max(0.0, inclination - math.degrees(math.atan2(new[1], new[0])))
                v = v / va * float(np.hypot(*new))           # the orbit's new plane holds the whole velocity
                record(t, r, v, 0.0, m)
                events.append((f"Apogee burn Δv {dv2:.0f} m/s" + (" (ran short)" if dv2 < need - 0.5 else ""), t))
                el = orbit_elements(r, v)
            if plan.release == "orbit" and plan.circularize and cutoff and el["bound"] and el["rp"] > R_EARTH + 80e3:
                release_now("in the target orbit")
            res["kick_left"] = rocket_dv(ks, m, kick_prop)
        # ---- one more look at the final orbit (one revolution, or a ballistic arc down to the ground)
        if not el["bound"]:
            events.append(("Escape trajectory (hyperbolic)", t))
        elif el["rp"] > R_EARTH:
            coast_to(dt_max=min(el["period"], 2.2e5))
            events.append(("Final orbit", t))
        else:
            arc = coast(r, v, dt_max=el["period"], n=400)
            for dt_, p_, v_ in arc[1:]:
                record(t + dt_, p_, v_, 0.0, m)
                if float(np.hypot(*p_)) < R_EARTH:
                    crashed = True
                    events.append(("Re-entry and impact (sub-orbital)", T[-1]))
                    break
    x, y = np.array(X), np.array(Y)
    ang = np.unwrap(np.arctan2(y, x))
    note = ("Flight model: planar point-mass ascent with drag and scripted guidance, Kepler coasts and "
            "instantaneous (impulsive) orbit burns. The launch latitude sets the starting inclination.")
    dv_left = 0.0 if crashed else res.get("kick_left", rocket_dv(s2, m, res["stage2_prop_left"]))
    return FlightResult(t=np.array(T), x=x, y=y, altitude=np.array(A), downrange=(ang - ang[0]) * R_EARTH,
                        speed=np.array(V), thrust=np.array(F), mass=np.array(M), events=events,
                        orbit=dict(el, inclination_deg=inclination), released=released, release_orbit=release_orbit,
                        release_t=release_t, target_radius=(R_EARTH + plan.transfer_apogee_km * 1e3
                                                            if plan.transfer_apogee_km is not None else final_r),
                        crashed=crashed, dv_left=dv_left, note=note, log=log)
