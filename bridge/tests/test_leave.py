"""bridge/remove-box.sh's bridge part (the owner, 2026-12-09: "remove tunnel, credentials, plug out everything when I
leave"; answer "Delete the entry"): the sign-in leaves the key store and the token file; leave --dry-run changes nothing."""

from agent_bridge import auth


class FakeKeyring:
    def __init__(self, kept):
        self.kept = dict(kept)

    def get_password(self, service, user):
        return self.kept.get((service, user))

    def delete_password(self, service, user):
        del self.kept[(service, user)]


def test_forget_token_takes_it_from_both_places(tmp_path, monkeypatch):
    monkeypatch.setenv("AAD_DATA_DIR", str(tmp_path))
    kr = FakeKeyring({(auth.SERVICE, auth.USER): "t", ("other", "x"): "keep"})
    monkeypatch.setattr(auth, "_keyring", lambda: kr)
    (tmp_path / "token").write_text("t")
    said = auth.forget_token()
    assert "the OS key store" in said and "token" in said
    assert kr.kept == {("other", "x"): "keep"}   # only the bridge's own key
    assert not (tmp_path / "token").exists()


def test_forget_token_with_nothing_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("AAD_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(auth, "_keyring", lambda: None)
    assert auth.forget_token() == "no sign-in was kept"


def test_leave_dry_run_says_and_changes_nothing(tmp_path, monkeypatch, capsys):
    from agent_bridge import cli

    monkeypatch.setenv("AAD_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setenv("MACHINE_NAME", "kai-wsl")
    (tmp_path / "token").write_text("t")
    called = []
    monkeypatch.setattr(cli, "Firestore", lambda *a, **k: called.append(a))
    cli.main(["leave", "--dry-run"])
    out = capsys.readouterr().out
    assert f"data={tmp_path}" in out and "name=" in out and "db=" in out
    assert not called and (tmp_path / "token").exists()
