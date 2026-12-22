from pathlib import Path

from scripts import reset_demo


def test_restore_demo_replaces_destination_from_pristine_copy(tmp_path):
    pristine = tmp_path / "pristine" / "shop_app"
    destination = tmp_path / "demo" / "shop_app"
    (pristine / "shop").mkdir(parents=True)
    (pristine / "tests").mkdir()
    (pristine / "shop" / "cart.py").write_text("def last_item(items):\n    return items[-1]\n")
    (pristine / "shop" / "orders.py").write_text("def order_total(items, tax_rate):\n    return 0\n")
    (pristine / "shop" / "settings.py").write_text("TAX_RATE = 0.18\n")
    (pristine / "tests" / "test_orders.py").write_text("def test_order_total():\n    assert True\n")
    (pristine / "main.py").write_text("print('pristine')\n")
    destination.mkdir(parents=True)
    (destination / "local-change.py").write_text("changed\n")

    reset_demo._restore_demo(pristine, destination)

    assert (destination / "main.py").read_text() == "print('pristine')\n"
    assert (destination / "shop" / "cart.py").exists()
    assert not (destination / "local-change.py").exists()


def test_dry_run_does_not_change_demo_or_database(tmp_path, monkeypatch, capsys):
    pristine = tmp_path / "pristine" / "shop_app"
    destination = tmp_path / "demo" / "shop_app"
    database = tmp_path / "server" / "securefix.db"
    (pristine / "shop").mkdir(parents=True)
    (pristine / "tests").mkdir()
    (pristine / "shop" / "cart.py").write_text("def last_item(items):\n    return items[-1]\n")
    (pristine / "shop" / "orders.py").write_text("def order_total(items, tax_rate):\n    return 0\n")
    (pristine / "shop" / "settings.py").write_text("TAX_RATE = 0.18\n")
    (pristine / "tests" / "test_orders.py").write_text("def test_order_total():\n    assert True\n")
    (pristine / "main.py").write_text("pristine\n")
    destination.mkdir(parents=True)
    (destination / "local.txt").write_text("keep\n")
    database.parent.mkdir()
    database.write_text("keep\n")
    monkeypatch.setattr(reset_demo, "PRISTINE_DEMO", pristine)
    monkeypatch.setattr(reset_demo, "DEMO_APP", destination)
    monkeypatch.setattr(reset_demo, "DATABASE", database)

    result = reset_demo.main(["--dry-run"])

    assert result == 0
    assert "Dry run only" in capsys.readouterr().out
    assert (destination / "local.txt").read_text() == "keep\n"
    assert database.read_text() == "keep\n"


def test_remove_database_deletes_only_the_requested_file(tmp_path):
    database = tmp_path / "server" / "securefix.db"
    neighboring_file = database.with_name("keep.db")
    database.parent.mkdir()
    database.write_text("reset\n")
    neighboring_file.write_text("keep\n")

    reset_demo._remove_database(database)

    assert not database.exists()
    assert neighboring_file.read_text() == "keep\n"
