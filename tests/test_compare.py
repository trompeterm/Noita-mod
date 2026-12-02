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
