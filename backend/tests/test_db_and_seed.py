from sqlalchemy.orm import Session

from app.db.database import create_sqlite_engine
from app.db.migrations import run_migrations
from app.db.models import PurchaseOrder, ToleranceSetting, Vendor
from app.db.seed import seed_database


def test_migrations_and_seed_idempotency(tmp_path):
    db_path = tmp_path / "test.db"
    engine = create_sqlite_engine(f"sqlite:///{db_path}")
    run_migrations(engine)

    with Session(engine) as db:
        seed_database(db)
        # Running seed a second time must be idempotent
        seed_database(db)

        assert db.query(Vendor).count() == 4
        assert db.query(PurchaseOrder).count() == 4
        assert db.query(ToleranceSetting).count() == 1

        po = db.query(PurchaseOrder).filter_by(po_number="PO-2026-1002").one()
        assert po.total_amount_cents == 250000
        assert po.invoiced_amount_cents == 100000
        assert po.remaining_balance_cents == 150000
