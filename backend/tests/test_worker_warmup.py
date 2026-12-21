from app import worker


def test_warmup_loads_the_model_without_touching_the_database(monkeypatch):
    def no_db():
        raise AssertionError("예열은 DB에 접근하면 안 된다")

    monkeypatch.setattr(worker, "transaction", no_db)
    monkeypatch.setattr(worker.jobs, "transaction", no_db, raising=False)
    worker.warm_up()
