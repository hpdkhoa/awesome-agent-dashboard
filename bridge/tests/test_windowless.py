"""The Windows task starts the bridge with pythonw: no stdout. 2026-11-30: an import inside main() made data_dir a local
name, so that start ended with an error before the log opened, and every other start passed."""
import sys

import pytest

from agent_bridge import cli, config


def test_a_start_with_no_console_opens_its_log(tmp_path, monkeypatch):
    monkeypatch.setattr(cli, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(config, "move_old_data", lambda: [])
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    with pytest.raises(SystemExit) as e:
        cli.main(["watch", "--help"])
    sys.stdout.flush()
    log = (tmp_path / "bridge.log").read_text(encoding="utf-8")
    sys.stdout.close()
    assert e.value.code == 0 and "--every" in log


def test_main_never_hides_a_name_of_its_module():
    hidden = [n for n in cli.main.__code__.co_varnames + cli.main.__code__.co_cellvars if n in vars(cli)]
    assert hidden == []
