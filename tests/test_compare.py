import json

from noita_rl.cli import build_parser


def test_compare_shows_curriculum_and_benchmark_scores(tmp_path, capsys):
    run = tmp_path / "fixed-0.5-s0"
    (run / "benchmarks").mkdir(parents=True)
    (run / "config.json").write_text(json.dumps({"agent": "ppo", "curriculum": {"rule": "fixed", "difficulty": 0.5,
                                                                                "spread": 0.5}}))
    (run / "episodes.csv").write_text("episode,step,room,is_success,return\n1,10,1,True,5\n2,20,1,False,-1\n")
    (run / "benchmarks" / "movement_v1-1.json").write_text(json.dumps(
        {"policies": {"sampled": {"score": 0.5}, "greedy": {"score": 0.25}}}))
    course = tmp_path / "course-s0"
    course.mkdir()
    (course / "config.json").write_text(json.dumps({"agent": "ppo", "env_params": {"course": "flat,step"}}))
    args = build_parser().parse_args(["compare", str(run), str(course)])
    assert args.func(args) == 0
    out = capsys.readouterr().out
    assert "fixed 0.5+-0.5" in out and "50% / 25%" in out and "flat,step" in out


def test_damaged_episode_logs_still_read(tmp_path):
    from noita_rl.training.logger import read_rows

    path = tmp_path / "episodes.csv"
    path.write_bytes(b"episode,step,room,is_success,return\n1,10,1,True,5\n2,2" + b"\x00" * 500
                     + b",-1\n3,30,1,False,-1\n")  # the hole overwrote "0,1,False"
    rows = read_rows(path)
    assert [r["episode"] for r in rows] == ["1", "3"]  # the row the hole cut is dropped


def test_success_by_difficulty():
    from noita_rl.compare import by_difficulty

    rows = [{"difficulty": d, "is_success": s} for d, s in
            [("0.05", "True"), ("0.08", "False"), ("0.5", "True"), ("1.0", "True"), ("", "True")]]
    assert by_difficulty(rows) == {0.0: (1, 2), 0.5: (1, 1), 0.9: (1, 1)}
