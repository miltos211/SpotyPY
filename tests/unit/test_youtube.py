"""Google login for the YouTube Data API."""
import pickle
from types import SimpleNamespace

import pytest

from tests.support.modules import ROOT, load

auth, errors = load("youtube_auth"), load("errors")


class Credentials:
    def __init__(self, valid=True, expired=False, refresh_token=None, refresh_works=True):
        self.valid, self.expired, self.refresh_token, self.refresh_works = valid, expired, refresh_token, refresh_works

    def refresh(self, request):
        if not self.refresh_works:
            raise RuntimeError("revoked")
        self.valid = True


@pytest.fixture
def google(monkeypatch, tmp_path):
    monkeypatch.setattr(auth, "TOKEN_PATH", tmp_path / "token.pickle")
    monkeypatch.setattr(auth, "build", lambda name, version, credentials: (name, version, credentials))
    logins = []

    class Flow:
        @staticmethod
        def from_client_config(config, scopes):
            logins.append(config)
            return Flow()

        def run_local_server(self, port):
            return Credentials()

    monkeypatch.setattr(auth, "InstalledAppFlow", Flow)
    return SimpleNamespace(token=tmp_path / "token.pickle", logins=logins)


def test_token_is_kept_in_the_project_folder():
    assert auth.TOKEN_PATH == ROOT / "token.pickle"


def test_first_login_saves_the_token(google):
    assert auth.connect_youtube()[:2] == ("youtube", "v3")
    assert len(google.logins) == 1 and google.token.exists()
    auth.connect_youtube()
    assert len(google.logins) == 1, "second run must reuse the token"


@pytest.mark.parametrize("creds, logins", [
    (Credentials(), 0),
    (Credentials(valid=False, expired=True, refresh_token="r"), 0),
    (Credentials(valid=False, expired=True, refresh_token="r", refresh_works=False), 1),
], ids=["valid", "refreshed", "revoked"])
def test_saved_token(google, creds, logins):
    google.token.write_bytes(pickle.dumps(creds))
    assert auth.connect_youtube()[2].valid
    assert len(google.logins) == logins


def test_unrefreshable_token(google):
    google.token.write_bytes(pickle.dumps(Credentials(valid=False)))
    assert auth.connect_youtube()[2].valid
    assert len(google.logins) == 1


def test_corrupt_token_means_new_login(google):
    google.token.write_bytes(b"garbage")
    auth.connect_youtube()
    assert len(google.logins) == 1


def test_missing_settings_are_named(google, monkeypatch):
    monkeypatch.delenv("YT_CLIENT_SECRET")
    with pytest.raises(errors.LoginError, match="YT_CLIENT_SECRET"):
        auth.connect_youtube()


def test_login_and_client_failures_are_raised(google, monkeypatch):
    monkeypatch.setattr(auth, "build", lambda *a, **k: 1 / 0)
    with pytest.raises(errors.YouTubeError):
        auth.connect_youtube()
    google.token.unlink()
    monkeypatch.setattr(auth.InstalledAppFlow, "run_local_server", lambda self, port: 1 / 0)
    with pytest.raises(errors.LoginError):
        auth.connect_youtube()


def test_unsaved_token_is_not_fatal(google, monkeypatch):
    monkeypatch.setattr(auth.pickle, "dump", lambda *a: 1 / 0)
    assert auth.connect_youtube()
