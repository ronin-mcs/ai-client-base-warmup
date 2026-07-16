import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from app.database import Base
from app.db_adapters.clients import OfferClientDbAdapter
from app.models import Client, Warmup


class ConcurrentClientImportTest(unittest.TestCase):
    def test_two_sessions_create_one_client_and_one_warmup(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = Path(temp_dir) / "concurrent-import.db"
            engine = create_engine(
                f"sqlite:///{database_path}",
                connect_args={"timeout": 30},
            )
            Base.metadata.create_all(engine)
            session_factory = sessionmaker(bind=engine)
            barrier = Barrier(2)

            def import_same_client() -> tuple[int, bool, int, bool]:
                with session_factory() as db:
                    adapter = OfferClientDbAdapter(db)
                    barrier.wait()
                    client, client_created = adapter.get_or_create_client(
                        phone_encrypted="encrypted-phone",
                        phone_hash="same-phone-hash",
                        phone_region="KZ",
                        phone_timezone="Asia/Almaty",
                    )
                    warmup, warmup_created = adapter.get_or_create_warmup(
                        client_id=client.id,
                        offer_id=1,
                        campaign_id=1,
                        agent_id=None,
                        first_touch=None,
                    )
                    adapter.commit()
                    return client.id, client_created, warmup.id, warmup_created

            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(lambda _: import_same_client(), range(2)))

            with session_factory() as db:
                self.assertEqual(db.scalar(select(func.count(Client.id))), 1)
                self.assertEqual(db.scalar(select(func.count(Warmup.id))), 1)

            self.assertEqual({result[0] for result in results}, {1})
            self.assertEqual({result[2] for result in results}, {1})
            self.assertEqual(sum(result[1] for result in results), 1)
            self.assertEqual(sum(result[3] for result in results), 1)
            engine.dispose()


if __name__ == "__main__":
    unittest.main()
