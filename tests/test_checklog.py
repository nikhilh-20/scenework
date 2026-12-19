import json

from bookpractice import checklog, storage

SLUG = "demo"


def records(data_dir):
    return [json.loads(line) for line in storage.checks_log_path(data_dir, SLUG).read_text().splitlines()]


def test_log_check_writes_the_check_name_and_the_fields(data_dir):
    checklog.log_check(data_dir, SLUG, "some_check", attempt=2, passed=True)
    [record] = records(data_dir)
    assert record["check"] == "some_check" and record["attempt"] == 2 and record["passed"] is True
    assert "time" in record


def test_supersede_and_log_moves_files_and_logs_each_with_the_context(data_dir):
    folder = storage.book_dir(data_dir, SLUG)
    first, second = folder / "a.json", folder / "raw" / "b.json"
    for path in (first, second):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{}")
    moved = checklog.supersede_and_log(data_dir, SLUG, [first, folder / "missing.json", second],
                                       chapter=3, attempt=None)
    assert moved == 2 and not first.exists() and not second.exists()
    logged = records(data_dir)
    assert [r["check"] for r in logged] == ["file_superseded", "file_superseded"]
    assert all(r["chapter"] == 3 and r["attempt"] is None for r in logged)
    assert [r["old_path"] for r in logged] == [str(first), str(second)]
    assert all((folder / "superseded").joinpath(r["new_path"].rsplit("/", 1)[1]).is_file() for r in logged)


def test_supersede_and_log_with_nothing_to_move_logs_nothing(data_dir):
    assert checklog.supersede_and_log(data_dir, SLUG, [], attempt=1) == 0
    assert not storage.checks_log_path(data_dir, SLUG).exists()
