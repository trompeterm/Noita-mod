from noita_rl.debug.why import run


def test_debug_why_skills_csv(tmp_path, capsys):
    run_dir = tmp_path / "skills-run"
    run_dir.mkdir()
    (run_dir / "episodes.csv").write_text(
        "episode,step,room,is_success,return,reason,skill,difficulty,room_try,room_done,damage_taken,replay\n"
        "1,10,1,True,5,success,jump,0.3,1,True,0.0,False\n"
        "2,20,1,False,-1,died,hazard,0.7,3,True,2.5,False\n",
        encoding="utf-8",
    )
    assert run(run_dir, last=10) == 0
    out = capsys.readouterr().out
    assert "jump" in out and "hazard" in out and "0.3" in out