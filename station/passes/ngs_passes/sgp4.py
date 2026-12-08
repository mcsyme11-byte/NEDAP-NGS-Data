# NEDAP Ground Station (NGS) · station/passes/ngs_passes/sgp4.py · © 2026 Malcolm Syme · mcsyme11@gmail.com
"""SGP4, the orbit model that goes with published mean elements, written for NGS from the model as published in
"Revisiting Spacetrack Report #3" (Vallado, Crawford, Hujsak and Kelso, AIAA 2006-6753), with WGS-72 constants as
that paper specifies.

Only the near-Earth part is written: orbits with a period under 225 minutes. Every satellite the station tracks
(Meteor-M, the ISS, SatNOGS's small satellites) is one; GOES is geostationary and needs no prediction. A deep-space
orbit raises DeepSpaceError rather than giving a wrong answer.

Positions and velocities are in the TEME frame (true equator, mean equinox), in km and km/s, as SGP4 defines them;
frames.py turns them into directions from the station.
"""
import math

TWO_PI = 2.0 * math.pi
X2O3 = 2.0 / 3.0

# WGS-72 constants (the paper's default)
MU = 398600.8                       # km^3/s^2
RE = 6378.135                       # km, equatorial radius
XKE = 60.0 / math.sqrt(RE ** 3 / MU)  # sqrt(mu) in earth radii^1.5 per minute
J2 = 0.001082616
J3 = -0.00000253881
J4 = -0.00000165597
J3OJ2 = J3 / J2
VKMPERSEC = RE * XKE / 60.0


class DeepSpaceError(ValueError):
    """The orbit's period is 225 minutes or more; the deep-space part of SGP4 is not written."""


class PropagationError(ValueError):
    """SGP4 cannot give a position at this time (the paper's error codes 1 to 6), e.g. the satellite has decayed."""

    def __init__(self, code, message):
        super().__init__(f'SGP4 error {code}: {message}')
        self.code = code


class Satellite:
    """One satellite's SGP4 state, initialised from mean elements (elements.Elements)."""

    def __init__(self, el):
        self.elements = el
        self.epoch = el.epoch
        self.bstar = el.bstar
        self.ecco = el.eccentricity
        self.inclo = math.radians(el.inclination)
        self.nodeo = math.radians(el.raan)
        self.argpo = math.radians(el.arg_perigee)
        self.mo = math.radians(el.mean_anomaly)
        self._init(el.no_kozai)

    def _init(self, no_kozai):
        ecco, inclo, argpo, bstar = self.ecco, self.inclo, self.argpo, self.bstar

        # --- recover the original (Brouwer) mean motion and semi-major axis from the published Kozai mean motion
        eccsq = ecco * ecco
        omeosq = 1.0 - eccsq
        rteosq = math.sqrt(omeosq)
        cosio = math.cos(inclo)
        cosio2 = cosio * cosio
        ak = (XKE / no_kozai) ** X2O3
        d1 = 0.75 * J2 * (3.0 * cosio2 - 1.0) / (rteosq * omeosq)
        dl = d1 / (ak * ak)
        adel = ak * (1.0 - dl * dl - dl * (1.0 / 3.0 + 134.0 * dl * dl / 81.0))
        dl = d1 / (adel * adel)
        no = no_kozai / (1.0 + dl)
        ao = (XKE / no) ** X2O3
        sinio = math.sin(inclo)
        po = ao * omeosq
        con42 = 1.0 - 5.0 * cosio2
        con41 = -con42 - cosio2 - cosio2          # = 3 cos^2(i) - 1
        posq = po * po
        rp = ao * (1.0 - ecco)

        if TWO_PI / no >= 225.0:
            raise DeepSpaceError(f'period {TWO_PI / no:.1f} min: deep-space orbit (not supported)')

        # --- the atmosphere (drag) terms; low perigees use a different reference height
        ss = 78.0 / RE + 1.0
        qzms2t = ((120.0 - 78.0) / RE) ** 4
        isimp = rp < (220.0 / RE + 1.0)           # perigee under 220 km: simplified drag
        sfour = ss
        qzms24 = qzms2t
        perige = (rp - 1.0) * RE
        if perige < 156.0:
            sfour = perige - 78.0
            if perige < 98.0:
                sfour = 20.0
            qzms24 = ((120.0 - sfour) / RE) ** 4
            sfour = sfour / RE + 1.0
        pinvsq = 1.0 / posq
        tsi = 1.0 / (ao - sfour)
        eta = ao * ecco * tsi
        etasq = eta * eta
        eeta = ecco * eta
        psisq = abs(1.0 - etasq)
        coef = qzms24 * tsi ** 4
        coef1 = coef / psisq ** 3.5
        cc2 = coef1 * no * (ao * (1.0 + 1.5 * etasq + eeta * (4.0 + etasq))
                            + 0.375 * J2 * tsi / psisq * con41 * (8.0 + 3.0 * etasq * (8.0 + etasq)))
        cc1 = bstar * cc2
        cc3 = -2.0 * coef * tsi * J3OJ2 * no * sinio / ecco if ecco > 1.0e-4 else 0.0
        x1mth2 = 1.0 - cosio2
        cc4 = 2.0 * no * coef1 * ao * omeosq * (
            eta * (2.0 + 0.5 * etasq) + ecco * (0.5 + 2.0 * etasq)
            - J2 * tsi / (ao * psisq) * (
                -3.0 * con41 * (1.0 - 2.0 * eeta + etasq * (1.5 - 0.5 * eeta))
                + 0.75 * x1mth2 * (2.0 * etasq - eeta * (1.0 + etasq)) * math.cos(2.0 * argpo)))
        cc5 = 2.0 * coef1 * ao * omeosq * (1.0 + 2.75 * (etasq + eeta) + eeta * etasq)

        # --- secular rates from the Earth's oblateness (J2, J4)
        cosio4 = cosio2 * cosio2
        temp1 = 1.5 * J2 * pinvsq * no
        temp2 = 0.5 * temp1 * J2 * pinvsq
        temp3 = -0.46875 * J4 * pinvsq * pinvsq * no
        self.mdot = (no + 0.5 * temp1 * rteosq * con41
                     + 0.0625 * temp2 * rteosq * (13.0 - 78.0 * cosio2 + 137.0 * cosio4))
        self.argpdot = (-0.5 * temp1 * con42 + 0.0625 * temp2 * (7.0 - 114.0 * cosio2 + 395.0 * cosio4)
                        + temp3 * (3.0 - 36.0 * cosio2 + 49.0 * cosio4))
        xhdot1 = -temp1 * cosio
        self.nodedot = xhdot1 + (0.5 * temp2 * (4.0 - 19.0 * cosio2) + 2.0 * temp3 * (3.0 - 7.0 * cosio2)) * cosio
        self.omgcof = bstar * cc3 * math.cos(argpo)
        self.xmcof = -X2O3 * coef * bstar / eeta if ecco > 1.0e-4 else 0.0
        self.nodecf = 3.5 * omeosq * xhdot1 * cc1
        self.t2cof = 1.5 * cc1
        # J3 (long-period) terms; the guard avoids dividing by zero for an inclination of exactly 180 degrees
        if abs(cosio + 1.0) > 1.5e-12:
            self.xlcof = -0.25 * J3OJ2 * sinio * (3.0 + 5.0 * cosio) / (1.0 + cosio)
        else:
            self.xlcof = -0.25 * J3OJ2 * sinio * (3.0 + 5.0 * cosio) / 1.5e-12
        self.aycof = -0.5 * J3OJ2 * sinio
        self.delmo = (1.0 + eta * math.cos(self.mo)) ** 3
        self.sinmao = math.sin(self.mo)
        self.x7thm1 = 7.0 * cosio2 - 1.0

        self.isimp = isimp
        if not isimp:
            cc1sq = cc1 * cc1
            self.d2 = 4.0 * ao * tsi * cc1sq
            temp = self.d2 * tsi * cc1 / 3.0
            self.d3 = (17.0 * ao + sfour) * temp
            self.d4 = 0.5 * temp * ao * tsi * (221.0 * ao + 31.0 * sfour) * cc1
            self.t3cof = self.d2 + 2.0 * cc1sq
            self.t4cof = 0.25 * (3.0 * self.d3 + cc1 * (12.0 * self.d2 + 10.0 * cc1sq))
            self.t5cof = 0.2 * (3.0 * self.d4 + 12.0 * cc1 * self.d3 + 6.0 * self.d2 * self.d2
                                + 15.0 * cc1sq * (2.0 * self.d2 + cc1sq))

        self.no = no
        self.ao = ao
        self.eta = eta
        self.cc1, self.cc4, self.cc5 = cc1, cc4, cc5
        self.con41, self.x1mth2 = con41, x1mth2

    def propagate(self, tsince):
        """Position (km) and velocity (km/s) in TEME, tsince minutes after the epoch."""
        t = tsince
        # --- secular gravity and drag
        xmdf = self.mo + self.mdot * t
        argpdf = self.argpo + self.argpdot * t
        nodedf = self.nodeo + self.nodedot * t
        argpm = argpdf
        mm = xmdf
        t2 = t * t
        nodem = nodedf + self.nodecf * t2
        tempa = 1.0 - self.cc1 * t
        tempe = self.bstar * self.cc4 * t
        templ = self.t2cof * t2
        if not self.isimp:
            delomg = self.omgcof * t
            delm = self.xmcof * ((1.0 + self.eta * math.cos(xmdf)) ** 3 - self.delmo)
            temp = delomg + delm
            mm = xmdf + temp
            argpm = argpdf - temp
            t3 = t2 * t
            t4 = t3 * t
            tempa = tempa - self.d2 * t2 - self.d3 * t3 - self.d4 * t4
            tempe = tempe + self.bstar * self.cc5 * (math.sin(mm) - self.sinmao)
            templ = templ + self.t3cof * t3 + t4 * (self.t4cof + t * self.t5cof)

        nm = self.no
        em = self.ecco
        inclm = self.inclo
        if nm <= 0.0:
            raise PropagationError(2, 'mean motion is not positive')
        am = (XKE / nm) ** X2O3 * tempa * tempa
        nm = XKE / am ** 1.5
        em = em - tempe
        if em >= 1.0 or em < -0.001:
            raise PropagationError(1, f'mean eccentricity {em:.6f} out of range')
        if em < 1.0e-6:
            em = 1.0e-6
        mm = mm + self.no * templ
        xlm = mm + argpm + nodem
        nodem = math.fmod(nodem, TWO_PI)
        argpm = math.fmod(argpm, TWO_PI)
        xlm = math.fmod(xlm, TWO_PI)
        mm = math.fmod(xlm - argpm - nodem, TWO_PI)

        sinip = math.sin(inclm)
        cosip = math.cos(inclm)
        ep, argpp, nodep, mp, xincp = em, argpm, nodem, mm, inclm

        # --- long-period periodics (J3)
        axnl = ep * math.cos(argpp)
        temp = 1.0 / (am * (1.0 - ep * ep))
        aynl = ep * math.sin(argpp) + temp * self.aycof
        xl = mp + argpp + nodep + temp * self.xlcof * axnl

        # --- Kepler's equation, in the modified form SGP4 uses
        u = math.fmod(xl - nodep, TWO_PI)
        eo1 = u
        tem5 = 9999.9
        ktr = 1
        sineo1 = coseo1 = 0.0
        while abs(tem5) >= 1.0e-12 and ktr <= 10:
            sineo1 = math.sin(eo1)
            coseo1 = math.cos(eo1)
            tem5 = 1.0 - coseo1 * axnl - sineo1 * aynl
            tem5 = (u - aynl * coseo1 + axnl * sineo1 - eo1) / tem5
            if abs(tem5) >= 0.95:
                tem5 = 0.95 if tem5 > 0.0 else -0.95
            eo1 = eo1 + tem5
            ktr += 1

        # --- short-period periodics
        ecose = axnl * coseo1 + aynl * sineo1
        esine = axnl * sineo1 - aynl * coseo1
        el2 = axnl * axnl + aynl * aynl
        pl = am * (1.0 - el2)
        if pl < 0.0:
            raise PropagationError(4, 'semi-latus rectum is negative')
        rl = am * (1.0 - ecose)
        rdotl = math.sqrt(am) * esine / rl
        rvdotl = math.sqrt(pl) / rl
        betal = math.sqrt(1.0 - el2)
        temp = esine / (1.0 + betal)
        sinu = am / rl * (sineo1 - aynl - axnl * temp)
        cosu = am / rl * (coseo1 - axnl + aynl * temp)
        su = math.atan2(sinu, cosu)
        sin2u = (cosu + cosu) * sinu
        cos2u = 1.0 - 2.0 * sinu * sinu
        temp = 1.0 / pl
        temp1 = 0.5 * J2 * temp
        temp2 = temp1 * temp

        mrt = rl * (1.0 - 1.5 * temp2 * betal * self.con41) + 0.5 * temp1 * self.x1mth2 * cos2u
        su = su - 0.25 * temp2 * self.x7thm1 * sin2u
        xnode = nodep + 1.5 * temp2 * cosip * sin2u
        xinc = xincp + 1.5 * temp2 * cosip * sinip * cos2u
        mvt = rdotl - nm * temp1 * self.x1mth2 * sin2u / XKE
        rvdot = rvdotl + nm * temp1 * (self.x1mth2 * cos2u + 1.5 * self.con41) / XKE

        # --- orientation vectors, then position and velocity
        sinsu, cossu = math.sin(su), math.cos(su)
        snod, cnod = math.sin(xnode), math.cos(xnode)
        sini, cosi = math.sin(xinc), math.cos(xinc)
        xmx = -snod * cosi
        xmy = cnod * cosi
        ux = xmx * sinsu + cnod * cossu
        uy = xmy * sinsu + snod * cossu
        uz = sini * sinsu
        vx = xmx * cossu - cnod * sinsu
        vy = xmy * cossu - snod * sinsu
        vz = sini * cossu
        r = (mrt * ux * RE, mrt * uy * RE, mrt * uz * RE)
        v = ((mvt * ux + rvdot * vx) * VKMPERSEC,
             (mvt * uy + rvdot * vy) * VKMPERSEC,
             (mvt * uz + rvdot * vz) * VKMPERSEC)
        if mrt < 1.0:
            raise PropagationError(6, 'the satellite has decayed (below the Earth\'s surface)')
        return r, v

    def at(self, when):
        """Position and velocity (TEME) at a UTC datetime."""
        return self.propagate((when - self.epoch).total_seconds() / 60.0)
