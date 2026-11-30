"""
Risk Agent — UNDRR disaster-risk composite.

Replaces the Phase-1 constant-time stub with the standard formulation used by
the UN Office for Disaster Risk Reduction:

        Risk = Hazard  x  Exposure  x  Vulnerability

Each term is normalised to [0, 1] so the product is comparable across
districts, then combined under a WEIGHTING PROFILE that is supplied at call
time (not hardcoded). The profile is a policy choice, not an engineering
constant — exposing it as a parameter is what makes the RO4 equity experiment
a one-line re-run rather than a rewrite.

  HAZARD        Probability the district floods now. In the deployed system this
                is the slot for a live sensor / calibrated model reading. It is
                held at a UNIFORM PRIOR here because the Phase-2 finding showed
                the news-derived flood labels do not localise floods
                (Spearman rho with HAND = 0.028): there is currently no
                trustworthy per-district hazard signal. The agent is written so
                that the day IoT river-gauge data exists, it drops into this
                slot and nothing else changes.

  EXPOSURE      People potentially affected. Min-max normalised DOSM-2020
                district population.

  VULNERABILITY Susceptibility of the ground once water arrives. Derived from
                terrain: low HAND (close to drainage) + high imperviousness
                (fast runoff) => high vulnerability. This term is fully
                measured from open remote sensing.

The agent MAY score and rank. It MAY NOT dispatch — final authority rests with
the human commander via the orchestrator (NSC Directive No. 20).
"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional


# ---- weighting profiles (policy parameter, see RO4) -------------------------
# Each profile weights EXPOSURE vs VULNERABILITY. Hazard multiplies both.
# The weights are the object of the equity-sensitivity experiment.
PROFILES: Dict[str, Dict[str, float]] = {
    "utilitarian":  {"w_exposure": 0.75, "w_vulnerability": 0.25},  # maximise lives-per-unit
    "prioritarian": {"w_exposure": 0.30, "w_vulnerability": 0.70},  # help worst-off ground first
    "egalitarian":  {"w_exposure": 0.20, "w_vulnerability": 0.80},  # need-only / impartiality
}

_HAND_CAP_M = 10.0   # HAND at/above this is treated as "safe high ground"


@dataclass
class RiskScore:
    district: str
    risk: float            # composite, [0, 1]-ish (product of normalised terms)
    hazard: float
    exposure: float
    vulnerability: float
    rank: int = 0          # 1 = highest risk
    priority: int = 0      # 1 = P1 (top), 2 = P2, 3 = P3


@dataclass
class RiskAgent:
    """
    Scores districts under the UNDRR composite.

    Parameters
    ----------
    districts : mapping name -> {hand_m, imperv, population}
    profile   : key into PROFILES, or a custom {"w_exposure","w_vulnerability"}
    hazard    : optional mapping name -> [0,1] hazard reading. When None, a
                uniform prior is used (see module docstring). This is the slot
                for future sensor data.
    """
    districts: Dict[str, dict]
    profile: str | Dict[str, float] = "utilitarian"
    hazard: Optional[Dict[str, float]] = None

    _weights: Dict[str, float] = field(init=False)

    def __post_init__(self):
        self._weights = (self.profile if isinstance(self.profile, dict)
                         else PROFILES[self.profile])

    # -- normalised UNDRR terms ---------------------------------------------
    def _vulnerability(self, d: dict) -> float:
        """Low HAND + high imperviousness -> high vulnerability, in [0,1]."""
        hand_term = 1.0 - min(d["hand_m"], _HAND_CAP_M) / _HAND_CAP_M
        return round(0.6 * hand_term + 0.4 * d["imperv"], 4)

    def _exposure_table(self) -> Dict[str, float]:
        """Min-max normalise population across the active district set."""
        pops = {k: v["population"] for k, v in self.districts.items()}
        lo, hi = min(pops.values()), max(pops.values())
        span = (hi - lo) or 1.0
        return {k: round((p - lo) / span, 4) for k, p in pops.items()}

    def _hazard(self, name: str) -> float:
        if self.hazard is not None and name in self.hazard:
            return float(self.hazard[name])
        return 1.0   # uniform prior: hazard is currently non-localisable

    # -- main entry point ----------------------------------------------------
    def score(self) -> List[RiskScore]:
        """Return RiskScores sorted highest-risk first, with ranks/priorities."""
        expo = self._exposure_table()
        we, wv = self._weights["w_exposure"], self._weights["w_vulnerability"]
        out: List[RiskScore] = []
        for name, d in self.districts.items():
            h = self._hazard(name)
            e = expo[name]
            v = self._vulnerability(d)
            risk = round(h * (we * e + wv * v), 4)
            out.append(RiskScore(name, risk, h, e, v))

        out.sort(key=lambda s: s.risk, reverse=True)
        n = len(out)
        for i, s in enumerate(out):
            s.rank = i + 1
            # top ~2/9 -> P1, next ~2/9 -> P2, remainder -> P3 (tunable)
            s.priority = 1 if i < max(1, n * 2 // 9) else 2 if i < max(2, n * 4 // 9) else 3
        return out

    def explain(self, name: str) -> str:
        """Human-readable rationale for one district (for the audit trail / COP)."""
        d = self.districts[name]
        expo = self._exposure_table()[name]
        v = self._vulnerability(d)
        h = self._hazard(name)
        we, wv = self._weights["w_exposure"], self._weights["w_vulnerability"]
        return (f"{name}: risk = H{h:.2f} x (E{expo:.2f}*{we} + V{v:.2f}*{wv}) "
                f"= {h*(we*expo+wv*v):.3f}  [HAND {d['hand_m']} m, "
                f"{d['imperv']*100:.0f}% built, pop {d['population']:,}]")
