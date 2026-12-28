import json
import subprocess
import time

import cshogi
import pytest

from shogi_trainer import batch, config, kifu, make
from test_pipeline import FakeEngine

CFG = {**config.load(config.ROOT / "config.toml"), "player": {"names": ["わたし"]}}
MOVES = ["7g7f", "3c3d", "2g2f", "8c8d", "2f2e", "8d8e", "6i7h", "4a3b", "8h2b+", "3a2b", "B*5e"]


class Engine(FakeEngine):
    name = "fake"
    gote_view = [0, 0] + [-800] * 10

    def __enter__(self):
        return self

    def __exit__(self, *_):
        pass


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def maker(tmp_path):
    root, folder = tmp_path / "repo", tmp_path / "kifu"
    (root / "site").mkdir(parents=True), folder.mkdir()
    git(tmp_path, "init", "-q", "--bare", "-b", "main", "up.git")
    git(root, "init", "-q", "-b", "main")
    git(root, "config", "user.name", "t"), git(root, "config", "user.email", "t@example.com")
    (root / make.SITE).write_text('{"problems": []}')
    git(root, "add", "."), git(root, "commit", "-qm", "x"), git(root, "remote", "add", "origin", "../up.git"), git(root, "push", "-qu", "origin", "main")

    def build():
        ps = [p for f in (root / "out").glob("game-*.json") for p in json.loads(f.read_text("utf-8"))["problems"]]
        (root / make.SITE).write_text(json.dumps({"problems": ps}, ensure_ascii=False), "utf-8")

    m = make.Maker(folder, root / "out", CFG, Engine, 600, "M", root=root, build=build)
    yield m
    m.close()


def finish(m):
    end = time.monotonic() + 20
    while m.status()["busy"]:
        assert time.monotonic() < end
        time.sleep(0.05)
    return m.status()


@pytest.mark.parametrize("side,winner", [(cshogi.BLACK, cshogi.WHITE), (cshogi.WHITE, cshogi.WHITE), (cshogi.BLACK, None)])
def test_saved_kifu_reads_back(tmp_path, side, winner):
    f = tmp_path / "a.kif"
    f.write_bytes(make.to_kif(MOVES, side, winner, "わたし", "2026/12/29 04:05").encode("cp932"))
    g = kifu.load(f, ["わたし"])
    assert (g.moves, g.my_side, g.winner) == (MOVES, side, winner) and "相手" in g.names


def test_makes_problems_then_publishes_only_on_request(maker):
    maker.add(MOVES, cshogi.WHITE, cshogi.BLACK, "2026/12/9 4:05")
    s = finish(maker)
    assert s["jobs"][0]["state"] == "done" and s["jobs"][0]["label"] == "2026/12/09 04:05　11手" and s["unpublished"] == 1
    (f,) = maker.folder.iterdir()
    assert f.name.startswith("study_20261209_0405-")
    assert json.loads(git(maker.root, "show", "origin/main:" + make.SITE)) == {"problems": []}     # まだ公開しない
    (maker.root / "other.txt").write_text("作業中")
    git(maker.root, "add", "other.txt")
    assert maker.publish() == 1 and maker.status()["unpublished"] == 0
    assert git(maker.root, "ls-tree", "-r", "--name-only", "origin/main").split() == [make.SITE]   # ほかの変更は送らない
    with pytest.raises(ValueError, match="もう作って"):
        maker.add(MOVES, cshogi.WHITE)


def test_refuses_to_publish_names_or_unrelated_commits(maker):
    (maker.root / "a.txt").write_text("x")
    git(maker.root, "add", "a.txt"), git(maker.root, "commit", "-qm", "別の変更")
    with pytest.raises(ValueError, match="ほかの変更"):
        maker.publish()
    (maker.root / make.SITE).write_text('{"problems": [{"id": "わたし"}]}', "utf-8")
    with pytest.raises(ValueError, match="対局者名"):
        maker.publish()


def test_waits_while_the_board_is_analyzing(maker):
    on = [True]
    maker.busy = lambda: on[0]
    maker.add(MOVES, cshogi.WHITE)
    time.sleep(0.7)
    assert "待って" in maker.status()["jobs"][0]["message"]
    with pytest.raises(ValueError, match="いま作って"):
        maker.add(MOVES, cshogi.WHITE)
    on[0] = False
    assert finish(maker)["jobs"][0]["state"] == "done"


def test_resumes_only_kifu_saved_here(maker):
    for name, moves in (("study_20261229-123456.kif", MOVES), ("other.kif", MOVES[:10])):
        (maker.folder / name).write_bytes(make.to_kif(moves, cshogi.WHITE, None, "わたし").encode("cp932"))
    maker.resume()
    assert [j["label"] for j in finish(maker)["jobs"]] == ["2026/12/29　11手"]
    assert len(list(maker.out.glob("game-*.json"))) == 1


@pytest.mark.parametrize("moves,side", [(MOVES[:5], cshogi.BLACK), (MOVES, None)])
def test_rejects_unusable_input(maker, moves, side):
    with pytest.raises(ValueError):
        maker.add(moves, side)
    assert not list(maker.folder.iterdir())
