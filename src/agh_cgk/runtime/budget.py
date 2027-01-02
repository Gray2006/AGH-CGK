"""Host-owned durable token admission, independent of action/update authority.

One protected database per principal and budget epoch. The caller supplies a
stable operation ID and a conservative *total* token upper bound. Uncertain
provider results retain their reservation across restart. No network or model
call occurs here. Slot accounting is independent of remote billing.
"""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

_LIMIT = 2**62 - 1


class BudgetUnavailable(RuntimeError):
    """No safe capacity remains."""


class LeaseConflict(ValueError):
    """An operation ID or transition conflicts with the durable record."""


def _integer(value: int, *, positive: bool = False) -> None:
    if type(value) is not int or not int(positive) <= value <= _LIMIT:
        raise ValueError("invalid resource quantity")


def _identifier(value: str) -> None:
    if type(value) is not str or not value or value.strip() != value or len(value) > 256:
        raise ValueError("invalid operation identifier")


@dataclass(frozen=True)
class Lease:
    operation: str
    pool: str
    reserved: int
    state: str
    actual: int | None
    receipt: str | None


class BudgetLedger:
    """Durable central budget. Host sets limits, never the learning policy."""

    def __init__(self, path: Path, *, total: int, foreground: int, slots: int):
        _integer(total, positive=True)
        _integer(foreground)
        _integer(slots, positive=True)
        if foreground > total:
            raise ValueError("foreground reservation exceeds total")
        self.path = Path(path)
        self.config = (total, foreground, slots)
        with self._transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS scheduler_config(
                id INTEGER PRIMARY KEY CHECK(id=1), total INTEGER NOT NULL,
                foreground INTEGER NOT NULL, slots INTEGER NOT NULL,
                version INTEGER NOT NULL, breached INTEGER NOT NULL DEFAULT 0)""")
            db.execute("""CREATE TABLE IF NOT EXISTS scheduler_leases(
                operation TEXT PRIMARY KEY, pool TEXT NOT NULL,
                reserved INTEGER NOT NULL, state TEXT NOT NULL,
                actual INTEGER, receipt TEXT UNIQUE)""")
            db.execute("INSERT OR IGNORE INTO scheduler_config VALUES(1,?,?,?,1,0)", self.config)
            old = db.execute("SELECT total,foreground,slots,version FROM scheduler_config WHERE id=1").fetchone()
            if old != (*self.config, 1):
                raise LeaseConflict("budget epoch configuration differs")
            db.execute("""CREATE TABLE IF NOT EXISTS scheduler_totals(
                id INTEGER PRIMARY KEY CHECK(id=1), accounted TEXT NOT NULL,
                background TEXT NOT NULL, running INTEGER NOT NULL)""")
            db.execute("""CREATE INDEX IF NOT EXISTS scheduler_state_operation
                ON scheduler_leases(state,operation)""")
            scanned = self._scan_usage(db)
            row = db.execute("SELECT accounted,background,running FROM scheduler_totals WHERE id=1").fetchone()
            if row is None:
                db.execute(
                    "INSERT INTO scheduler_totals VALUES(1,?,?,?)", (str(scanned[0]), str(scanned[1]), scanned[2])
                )
            elif self._usage(db) != scanned:
                raise LeaseConflict("budget counter mismatch; retain database for reconciliation")

    @contextmanager
    def _transaction(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _get(db, operation: str) -> Lease:
        row = db.execute(
            "SELECT operation,pool,reserved,state,actual,receipt FROM scheduler_leases WHERE operation=?",
            (operation,),
        ).fetchone()
        if row is None:
            raise LeaseConflict("unknown operation")
        return Lease(*row)

    @staticmethod
    def _scan_usage(db):
        # Python integers avoid SQLite SUM overflow when provider receipts breach.
        total = background = running = 0
        for pool, reserved, state, actual in db.execute("SELECT pool,reserved,state,actual FROM scheduler_leases"):
            charge = actual if state == "settled" else reserved if state in ("reserved", "dispatched", "unknown") else 0
            total += charge
            if pool == "background":
                background += charge
            running += state in ("reserved", "dispatched")
        return total, background, running

    @staticmethod
    def _usage(db):
        row = db.execute("SELECT accounted,background,running FROM scheduler_totals WHERE id=1").fetchone()
        if row is None:
            raise LeaseConflict("missing aggregates")
        try:
            total, background, running = int(row[0]), int(row[1]), row[2]
        except (TypeError, ValueError) as exc:
            raise LeaseConflict("invalid aggregates") from exc
        if (str(total), str(background)) != row[:2] or not 0 <= background <= total or running < 0:
            raise LeaseConflict("invalid aggregates")
        return total, background, running

    @classmethod
    def _adjust(cls, db, *, pool, charge, slots):
        total, background, running = cls._usage(db)
        total += charge
        background += charge if pool == "background" else 0
        running += slots
        if not 0 <= background <= total or running < 0:
            raise LeaseConflict("invalid aggregate transition")
        db.execute(
            "UPDATE scheduler_totals SET accounted=?,background=?,running=? WHERE id=1",
            (str(total), str(background), running),
        )

    def audit(self):
        """Explicit independent full recomputation, never silently repair mismatches."""
        with self._transaction() as db:
            if self._usage(db) != self._scan_usage(db):
                raise LeaseConflict("budget counters do not reconcile")
            return self._usage(db)

    def reserve(self, operation: str, tokens: int, *, pool: str = "foreground") -> Lease:
        _identifier(operation)
        _integer(tokens)
        if pool not in ("foreground", "background"):
            raise ValueError("invalid pool")
        with self._transaction() as db:
            row = db.execute(
                "SELECT operation,pool,reserved,state,actual,receipt FROM scheduler_leases WHERE operation=?",
                (operation,),
            ).fetchone()
            if row:
                lease = Lease(*row)
                if (lease.pool, lease.reserved) != (pool, tokens):
                    raise LeaseConflict("operation reused with different terms")
                return lease  # replay never grants a new dispatch
            total, background, running = self._usage(db)
            cap, protected, slots = self.config
            breached = db.execute("SELECT breached FROM scheduler_config").fetchone()[0]
            if breached or total + tokens > cap or running >= slots:
                raise BudgetUnavailable("budget or slot unavailable")
            if pool == "background" and (background + tokens > cap - protected or running >= slots - 1):
                raise BudgetUnavailable("foreground capacity protected")
            db.execute(
                "INSERT INTO scheduler_leases VALUES(?,?,?,'reserved',NULL,NULL)",
                (operation, pool, tokens),
            )
            self._adjust(db, pool=pool, charge=tokens, slots=1)
            return self._get(db, operation)

    def dispatch(self, operation: str) -> Lease:
        """One successful transition permits dispatch; duplicates must not call the provider."""
        _identifier(operation)
        with self._transaction() as db:
            old = self._get(db, operation)
            if old.state != "reserved":
                raise LeaseConflict("dispatch already attempted or released")
            if db.execute("SELECT breached FROM scheduler_config").fetchone()[0]:
                raise BudgetUnavailable("provider budget breach")
            db.execute("UPDATE scheduler_leases SET state='dispatched' WHERE operation=?", (operation,))
            return self._get(db, operation)

    def cancel(self, operation: str) -> Lease:
        """Only definitely pre-dispatch cancellation releases the reservation."""
        _identifier(operation)
        with self._transaction() as db:
            old = self._get(db, operation)
            if old.state == "cancelled":
                return old
            if old.state != "reserved":
                raise LeaseConflict("provider outcome must be reconciled")
            db.execute("UPDATE scheduler_leases SET state='cancelled' WHERE operation=?", (operation,))
            self._adjust(db, pool=old.pool, charge=-old.reserved, slots=-1)
            return self._get(db, operation)

    def mark_unknown(self, operation: str) -> Lease:
        """Free the local execution slot, keep the remote token reservation."""
        _identifier(operation)
        with self._transaction() as db:
            old = self._get(db, operation)
            if old.state == "unknown":
                return old
            if old.state != "dispatched":
                raise LeaseConflict("not dispatched")
            db.execute("UPDATE scheduler_leases SET state='unknown' WHERE operation=?", (operation,))
            self._adjust(db, pool=old.pool, charge=0, slots=-1)
            return self._get(db, operation)

    def settle(self, operation: str, actual: int, *, receipt: str) -> Lease:
        """Host-verified provider receipt only; duplicate receipt is idempotent."""
        _identifier(operation)
        _identifier(receipt)
        _integer(actual)
        with self._transaction() as db:
            old = self._get(db, operation)
            if old.state == "settled":
                if (old.actual, old.receipt) != (actual, receipt):
                    raise LeaseConflict("conflicting settlement")
                return old
            if old.state not in ("dispatched", "unknown"):
                raise LeaseConflict("cannot settle before dispatch")
            if db.execute("SELECT 1 FROM scheduler_leases WHERE receipt=?", (receipt,)).fetchone():
                raise LeaseConflict("receipt already bound to another operation")
            db.execute(
                "UPDATE scheduler_leases SET state='settled',actual=?,receipt=? WHERE operation=?",
                (actual, receipt, operation),
            )
            self._adjust(db, pool=old.pool, charge=actual - old.reserved, slots=-int(old.state == "dispatched"))
            if actual > old.reserved:
                # A provider overrun cannot be undone; record it and stop admission.
                db.execute("UPDATE scheduler_config SET breached=1 WHERE id=1")
            return self._get(db, operation)

    def has_lease(self, operation: str) -> bool:
        """Check durable operation identity before a strictly local retry."""
        _identifier(operation)
        with self._transaction() as db:
            return db.execute("SELECT 1 FROM scheduler_leases WHERE operation=?", (operation,)).fetchone() is not None

    def read_lease(self, operation: str) -> Lease:
        _identifier(operation)
        with self._transaction() as db:
            return self._get(db, operation)

    def recover_interrupted(self, operation: str) -> Lease:
        """Host confirms a former worker is stopped before recovering its own slot."""
        return self.mark_unknown(operation)

    def snapshot(self) -> dict:
        with self._transaction() as db:
            total, background, running = self._usage(db)
            return {
                "accounted_tokens": total,
                "background_tokens": background,
                "remaining_tokens": max(0, self.config[0] - total),
                "occupied_slots": running,
                "breached": bool(db.execute("SELECT breached FROM scheduler_config").fetchone()[0]),
                "unreconciled": tuple(
                    row[0]
                    for row in db.execute(
                        "SELECT operation FROM scheduler_leases "
                        "WHERE state IN ('dispatched','unknown') ORDER BY operation"
                    )
                ),
            }
