"""EXP session state: validates readings, handles level-ups/deaths, and computes rolling stats.

Pure logic (no I/O) so it can be unit tested.

Required-EXP-for-level ("req") is tracked as an interval. Each reading (exp, pct shown with 2
decimals) implies req in [exp*100/(pct+0.01), exp*100/(pct-0.01)]. Intersecting the intervals of
all readings at the current level pins req down exactly, and a misread shows up as an interval
that doesn't overlap.
"""
from bisect import bisect_right
from dataclasses import dataclass

PCT_STEP = 0.01          # HUD shows 2 decimals
IDLE_AFTER = 60.0        # seconds without gain -> session timer pauses
MAX_GAIN_FRAC = 0.10     # max plausible gain per 2s sample, as a fraction of req
WINDOWS = [("1m", 60), ("5m", 300), ("10m", 600), ("30m", 1800), ("1h", 3600)]
BUCKET = 30.0            # graph bucket seconds
GRAPH_SPAN = 3600.0


def req_interval(exp, pct):
    if pct <= 0:
        return None
    lo = exp * 100.0 / (pct + PCT_STEP)
    hi = exp * 100.0 / max(pct - PCT_STEP, 1e-9) if pct > PCT_STEP else float("inf")
    return lo, hi


@dataclass
class Status:
    kind: str           # 'baseline' | 'ok' | 'levelup' | 'loss' | 'rejected' | 'resync'
    gained: int = 0
    reason: str = ""


class ExpState:
    def __init__(self):
        self.reset()

    def reset(self):
        self.exp = None
        self.pct = None
        self.req_lo = 0.0
        self.req_hi = float("inf")
        self.last_t = None
        self.start_t = None
        self.last_gain_t = None
        self.total = 0               # net EXP gained this session
        self.levelups = 0
        self.losses = 0
        self.active = 0.0            # seconds counted as "farming" (excludes idle)
        self.pct_total = 0.0         # same as total, in % of a level (a level-up counts 98% -> 3% as 5%)
        self.samples = []            # (t, total), whole session
        self.pct_samples = []        # (t, pct_total), same times
        self.sample_t = []           # sample times, for bisect
        self.first = None            # (exp, pct) at session start
        self.pending = None          # rejected reading waiting for confirmation
        self.last_status = None

    # ---- required EXP ----------------------------------------------------------
    @property
    def req(self):
        """Best estimate of EXP required for this level, or None if not yet known well."""
        if self.req_hi == float("inf") or self.req_lo <= 0:
            return None
        if (self.req_hi - self.req_lo) / self.req_hi > 0.02:
            return None
        return (self.req_lo + self.req_hi) / 2

    def _fits(self, exp, pct, slack=0.0005):
        iv = req_interval(exp, pct)
        if iv is None:
            return True
        lo, hi = iv
        return lo <= self.req_hi * (1 + slack) and hi >= self.req_lo * (1 - slack)

    def _narrow(self, exp, pct):
        iv = req_interval(exp, pct)
        if iv is None:
            return
        lo, hi = iv
        nlo, nhi = max(self.req_lo, lo), min(self.req_hi, hi)
        if nlo <= nhi * 1.0005:
            self.req_lo, self.req_hi = nlo, max(nlo, nhi)
        else:  # inconsistent (shouldn't happen after _fits) -> restart from this reading
            self.req_lo, self.req_hi = lo, hi

    def _req_guess(self):
        if self.req is not None:
            return self.req
        if self.req_hi != float("inf"):
            return (self.req_lo + self.req_hi) / 2
        if self.pct and self.pct > 0:
            return self.exp * 100.0 / self.pct
        return None

    # ---- updates ---------------------------------------------------------------
    def update(self, t, exp, pct):
        st = self._classify(t, exp, pct)
        self.last_status = st
        return st

    def _record(self, t, gained, pct_gained):
        if self.last_t is not None:
            dt = t - self.last_t
            if gained > 0 or (self.last_gain_t is not None and t - self.last_gain_t <= IDLE_AFTER):
                self.active += dt
        if gained > 0:
            self.last_gain_t = t
        self.total += gained
        self.pct_total += pct_gained
        self.last_t = t
        self.samples.append((t, self.total))
        self.pct_samples.append((t, self.pct_total))
        self.sample_t.append(t)

    def _accept(self, t, exp, pct, gained, kind, new_level=False):
        pct_gained = pct - self.pct if self.pct is not None else 0.0
        if new_level:
            self.req_lo, self.req_hi = 0.0, float("inf")
            pct_gained += 100
        elif kind == "resync":
            pct_gained = max(0.0, pct_gained) if gained else 0.0
        self.exp, self.pct = exp, pct
        self._narrow(exp, pct)
        self.pending = None
        self._record(t, gained, pct_gained)
        return Status(kind, gained)

    def _classify(self, t, exp, pct):
        if self.exp is None:
            self.start_t = t
            self.last_gain_t = t
            self.first = (exp, pct)
            return self._accept(t, exp, pct, 0, "baseline")

        req = self._req_guess()
        delta = exp - self.exp

        # Level-up: % falls a lot and EXP restarts near 0.
        if pct < self.pct - 50 and req and exp < 0.25 * req:
            gained = max(0, int(round(req - self.exp))) + exp
            self.levelups += 1
            return self._accept(t, exp, pct, gained, "levelup", new_level=True)

        consistent = self._fits(exp, pct)
        dt = max(1.0, t - self.last_t)
        cap = (req or max(self.exp, 10000)) * MAX_GAIN_FRAC * max(1.0, dt / 2.0)
        plausible = -0.5 * (req or self.exp or 1) <= delta <= cap

        if consistent and plausible:
            if delta < 0:
                self.losses += 1
                return self._accept(t, exp, pct, delta, "loss")
            return self._accept(t, exp, pct, delta, "ok")

        # Not trusted yet: confirm with the next reading.
        if self.pending is not None:
            pe, pp = self.pending
            if abs(exp - pe) <= max(2000, 0.02 * (req or exp)) and abs(pct - pp) <= 1.0 and exp >= pe:
                # Two consecutive readings agree: resync to them.
                self.req_lo, self.req_hi = 0.0, float("inf")
                gained = delta if delta > 0 else 0
                return self._accept(t, exp, pct, gained, "resync")
        self.pending = (exp, pct)
        reason = "inconsistent with level" if not consistent else f"jump {delta:+,}"
        return Status("rejected", 0, reason)

    def begin_at(self, t0):
        """Move the start of the session to t0, just before the gain that was read last. Used when
        nothing was earned before it, so the time spent waiting doesn't count."""
        self.start_t = t0
        self.samples = [(t0, 0), (self.last_t, self.total)]
        self.pct_samples = [(t0, 0.0), (self.last_t, self.pct_total)]
        self.sample_t = [t0, self.last_t]
        self.active = self.last_t - t0

    # ---- stats -----------------------------------------------------------------
    def _total_at(self, t, percent=False):
        """Cumulative total at time t (last sample at or before t)."""
        i = bisect_right(self.sample_t, t)
        return (self.pct_samples if percent else self.samples)[i - 1][1] if i else None

    def window_stats(self, now, percent=False):
        """List of (label, gained, per_min) for rolling windows + session, in EXP or in % of a level."""
        out = []
        total = self.pct_total if percent else self.total
        if self.start_t is None:
            return [(lab, 0, 0.0) for lab, _ in WINDOWS] + [("Session", 0, 0.0)]
        for label, w in WINDOWS:
            since = now - w
            if since <= self.start_t:
                base, span = 0, max(1.0, now - self.start_t)
            else:
                base = self._total_at(since, percent) or 0
                span = w
            gained = total - base
            out.append((label, gained, gained / span * 60.0))
        out.append(("Session", total, total / max(1.0, self.active) * 60.0))
        return out

    def rate_per_min(self, now, window=300):
        for label, gained, pm in self.window_stats(now):
            if label == {60: "1m", 300: "5m", 600: "10m", 1800: "30m", 3600: "1h"}[window]:
                return pm
        return 0.0

    def time_to_level(self, now):
        """Seconds to level at the 5-minute rate, or None."""
        req = self.req
        rate = self.rate_per_min(now, 300)
        if req is None or self.exp is None or rate <= 0:
            return None
        return max(0.0, req - self.exp) / rate * 60.0

    def graph(self, now, span=GRAPH_SPAN, bucket=BUCKET, percent=False):
        """EXP/min (or %/min) per bucket, oldest first, covering min(span, session length)."""
        if self.start_t is None:
            return []
        start = max(self.start_t, now - span)
        n = max(1, int((now - start) // bucket) + 1)
        edges = [now - (n - i) * bucket for i in range(n + 1)]
        vals = []
        prev = self._total_at(edges[0], percent)
        prev = 0 if prev is None else prev
        for e in edges[1:]:
            cur = self._total_at(e, percent)
            cur = prev if cur is None else cur
            vals.append(max(0, cur - prev) / bucket * 60.0)
            prev = cur
        return vals

    @property
    def idle(self):
        return self.last_gain_t is not None and self.last_t is not None and self.last_t - self.last_gain_t > IDLE_AFTER

    def best_rate(self, window=300):
        """Highest EXP/min over any `window`-second stretch of the session."""
        best = 0.0
        if not self.samples or self.last_t - self.start_t < window:
            return None
        for t, tot in self.samples:
            if t - window < self.start_t:
                continue
            base = self._total_at(t - window)
            best = max(best, (tot - (base or 0)) / window * 60.0)
        return best

    def summary(self, end_t):
        """Dict describing the whole session, for saving when it ends."""
        per_min = self.total / max(1.0, self.active) * 60.0
        best5 = self.best_rate(300)
        return {
            "start": self.start_t,
            "end": end_t,
            "duration_s": round(end_t - self.start_t, 1) if self.start_t else 0,
            "active_s": round(self.active, 1),
            "exp_gained": self.total,
            "exp_per_min": round(per_min, 1),
            "exp_per_hr": round(per_min * 60),
            "best_5min_exp_per_min": round(best5, 1) if best5 is not None else None,
            "levelups": self.levelups,
            "deaths": self.losses,
            "start_exp": self.first[0] if self.first else None,
            "start_pct": self.first[1] if self.first else None,
            "end_exp": self.exp,
            "end_pct": self.pct,
            "pct_gained": round(self.pct_total, 2),
            "pct_per_hr": round(self.pct_total / max(1.0, self.active) * 3600.0, 2),
        }
