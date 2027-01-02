"""Conservative, opt-in cost estimates from verified host measurements.

This estimates cost; it does not set hard bounds or automatically update a
policy. Warm/cold and model/task identities are isolated; unknown receipts
must not enter the measured sample set.
"""

from collections import deque
from dataclasses import dataclass
from threading import RLock

from .budget import _identifier, _integer


@dataclass(frozen=True)
class Workload:
    model: str
    family: str
    cold: bool
    version: str

    def __post_init__(self):
        for v in (self.model, self.family, self.version):
            _identifier(v)
        if type(self.cold) is not bool:
            raise ValueError("invalid load state")


@dataclass(frozen=True)
class Cost:
    tokens: int
    latency_ms: int

    def __post_init__(self):
        _integer(self.tokens)
        _integer(self.latency_ms)


class CostHistory:
    """Bounded local observations, no cross-user mixing or automatic promotion."""

    def __init__(self, *, max_families=128, window=128, minimum_samples=20):
        for n in (max_families, window, minimum_samples):
            _integer(n, positive=True)
        if minimum_samples > window:
            raise ValueError("sample threshold exceeds window")
        self.max_families = max_families
        self.window = window
        self.minimum_samples = minimum_samples
        self._samples = {}
        self._lock = RLock()

    def record_verified(self, key: Workload, receipt: str, actual: Cost) -> bool:
        if type(key) is not Workload or type(actual) is not Cost:
            raise ValueError("invalid observation")
        _identifier(receipt)
        with self._lock:
            # A bounded history does not establish global receipt uniqueness.
            # The persistent host ledger provides that independent guarantee.
            for records in self._samples.values():
                for old_id, old_cost in records:
                    if old_id == receipt:
                        if records is not self._samples.get(key) or old_cost != actual:
                            raise ValueError("conflicting measurement")
                        return False
            if key not in self._samples:
                if len(self._samples) >= self.max_families:
                    return False
                self._samples[key] = deque(maxlen=self.window)
            self._samples[key].append((receipt, actual))
            return True

    def estimate(self, key: Workload, *, floor: Cost):
        """Report empirical nearest-rank P95 subject to a host-provided floor."""
        if type(key) is not Workload or type(floor) is not Cost:
            raise ValueError("invalid estimate")
        with self._lock:
            values = tuple(cost for _, cost in self._samples.get(key, ()))
        count = len(values)
        if count < self.minimum_samples:
            return floor, count
        index = (95 * count + 99) // 100 - 1
        tokens = sorted(c.tokens for c in values)[index]
        latency = sorted(c.latency_ms for c in values)[index]
        return Cost(max(floor.tokens, tokens), max(floor.latency_ms, latency)), count


class DurableCostHistory:
    """Cost samples bound to settled operations in the same persistent ledger.

    Input tokens are sourced from a verified budget receipt, not a model's
    estimate. Host independently supplies observed latency. Historical P95
    informs ranking only; it never lowers a hard reservation.
    """

    def __init__(self, ledger, *, window=128, minimum_samples=20, max_records=100000):
        from .budget import BudgetLedger

        if not isinstance(ledger, BudgetLedger):
            raise ValueError("durable ledger required")
        for n in (window, minimum_samples, max_records):
            _integer(n, positive=True)
        if not minimum_samples <= window <= max_records:
            raise ValueError("invalid cost history bounds")
        self.ledger = ledger
        self.window = window
        self.minimum_samples = minimum_samples
        self.max_records = max_records
        with ledger._transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS runtime_cost_receipts(
                seq INTEGER PRIMARY KEY,operation TEXT UNIQUE NOT NULL,receipt TEXT UNIQUE NOT NULL,
                model TEXT NOT NULL,family TEXT NOT NULL,cold INTEGER NOT NULL,version TEXT NOT NULL,
                tokens INTEGER NOT NULL,latency_ms INTEGER NOT NULL)""")
            db.execute("""CREATE INDEX IF NOT EXISTS runtime_cost_workload
                ON runtime_cost_receipts(model,family,cold,version,seq DESC)""")

    def record(self, key: Workload, operation, latency_ms, *, verified: bool):
        if verified is not True or type(key) is not Workload:
            raise PermissionError("host-verified latency required")
        _identifier(operation)
        _integer(latency_ms)
        with self.ledger._transaction() as db:
            lease = self.ledger._get(db, operation)
            if lease.state != "settled" or lease.actual is None or lease.receipt is None:
                raise ValueError("unsettled or unknown charge cannot train the estimate")
            payload = (
                operation,
                lease.receipt,
                key.model,
                key.family,
                int(key.cold),
                key.version,
                lease.actual,
                latency_ms,
            )
            old = db.execute(
                """SELECT operation,receipt,model,family,cold,version,tokens,latency_ms
                FROM runtime_cost_receipts WHERE operation=?""",
                (operation,),
            ).fetchone()
            if old:
                if old != payload:
                    raise ValueError("conflicting cost record")
                return False
            count = db.execute("SELECT COALESCE(MAX(seq),0) FROM runtime_cost_receipts").fetchone()[0]
            if count >= self.max_records:
                raise ValueError("cost history epoch full")
            db.execute("INSERT INTO runtime_cost_receipts VALUES(?,?,?,?,?,?,?,?,?)", (count + 1, *payload))
            return True

    def estimate_many(self, floors):
        """One transaction for a bounded route set, with exact ledger reconciliation."""
        from .budget import LeaseConflict

        if (
            not isinstance(floors, dict)
            or not 1 <= len(floors) <= 128
            or any(type(k) is not Workload or type(v) is not Cost for k, v in floors.items())
        ):
            raise ValueError("bounded workload and floor map required")
        output = {}
        with self.ledger._transaction() as db:
            for key, floor in floors.items():
                values = tuple(
                    db.execute(
                        """SELECT c.tokens,c.latency_ms,c.receipt,l.state,l.actual,l.receipt
                        FROM runtime_cost_receipts AS c
                        LEFT JOIN scheduler_leases AS l ON c.operation=l.operation
                        WHERE c.model=? AND c.family=? AND c.cold=? AND c.version=?
                        ORDER BY c.seq DESC LIMIT ?""",
                        (key.model, key.family, int(key.cold), key.version, self.window),
                    )
                )
                for tokens, latency, receipt, state, actual, ledger_receipt in values:
                    _integer(tokens)
                    _integer(latency)
                    if state != "settled" or actual != tokens or ledger_receipt != receipt:
                        raise LeaseConflict("cost receipt no longer matches the settled ledger")
                count = len(values)
                if count < self.minimum_samples:
                    output[key] = (floor, count)
                    continue
                index = (95 * count + 99) // 100 - 1
                output[key] = (
                    Cost(
                        max(floor.tokens, sorted(x[0] for x in values)[index]),
                        max(floor.latency_ms, sorted(x[1] for x in values)[index]),
                    ),
                    count,
                )
        return output

    def estimate(self, key: Workload, *, floor: Cost):
        if type(key) is not Workload or type(floor) is not Cost:
            raise ValueError("invalid estimate")
        return self.estimate_many({key: floor})[key]


def choose_cost_informed(routes, estimates, *, minimum_quality, budget, deadline_ms):
    """Select by measured expected costs while preserving the original hard route.

    Partial or unknown forecasts cannot reduce a reservation or relax safety.
    """
    from .routing import validate_routes

    rows = validate_routes(routes, minimum_quality, budget, deadline_ms)
    if set(estimates) != {r.name for r in rows} or any(type(c) is not Cost for c in estimates.values()):
        raise ValueError("complete route estimate map required")
    eligible = [
        r
        for r in rows
        if r.authorized
        and r.evidence_ok
        and r.quality >= minimum_quality
        and r.tokens <= budget
        and r.latency_ms <= deadline_ms
        and estimates[r.name].tokens <= r.tokens
        and estimates[r.name].latency_ms <= r.latency_ms
    ]
    return min(
        eligible,
        key=lambda r: (estimates[r.name].tokens, estimates[r.name].latency_ms, r.tier, -r.quality, r.name),
        default=None,
    )
