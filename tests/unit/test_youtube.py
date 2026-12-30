"""Google login for the YouTube Data API."""
import json
from types import SimpleNamespace

import pytest

from tests.support.modules import load

auth, errors, save = load("youtube_auth"), load("errors"), load("logins").save_login


class Credentials:
    def __init__(self, valid=True, expired=False, refresh_token=None, refresh_works=True):
        self.valid, self.expired, self.refresh_token, self.refresh_works = valid, expired, refresh_token, refresh_works

    def refresh(self, request):
        if not self.refresh_works:
            raise RuntimeError("revoked")
        self.valid = True

    def to_json(self):
        return json.dumps(vars(self))

    @classmethod
    def from_authorized_user_file(cls, path, scopes):
        with open(path, encoding="utf-8") as file:
            return cls(**json.load(file))


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setattr(auth, "Credentials", Credentials)
    monkeypatch.setattr(auth, "build", lambda name, version, credentials: (name, version, credentials))
    logins = []

    class Flow:
        @staticmethod
        def from_client_config(config, scopes):
            logins.append(config)
            return Flow()

        def run_local_server(self, port, authorization_prompt_message):
            assert authorization_prompt_message is None, "the library never prints"
            return Credentials()

    monkeypatch.setattr(auth, "InstalledAppFlow", Flow)
    return SimpleNamespace(token=auth.YOUTUBE_LOGIN, logins=logins)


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
    save(google.token, creds.to_json())
    assert auth.connect_youtube()[2].valid
    assert len(google.logins) == logins


def test_unrefreshable_token(google):
    save(google.token, Credentials(valid=False).to_json())
    assert auth.connect_youtube()[2].valid
    assert len(google.logins) == 1


def test_login_in_another_place(google, tmp_path):
    save(google.token, "the usual one")
    other = tmp_path / "other" / "youtube.json"
    for _ in range(2):
        assert auth.connect_youtube(other)[2].valid
    assert len(google.logins) == 1 and other.exists() and google.token.read_text() == "the usual one"


def test_corrupt_token_means_new_login(google):
    save(google.token, "garbage")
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
    monkeypatch.setattr(auth.InstalledAppFlow, "run_local_server", lambda self, **options: 1 / 0)
    with pytest.raises(errors.LoginError):
        auth.connect_youtube()


def test_unsaved_token_is_not_fatal(google, monkeypatch):
    monkeypatch.setattr(auth, "save_login", lambda *a: 1 / 0)
    assert auth.connect_youtube()


def test_real_credentials_survive_saving():
    """With Google's own class, which the other tests replace"""
    creds = auth.Credentials("token", refresh_token="r", token_uri="https://t", client_id="c", client_secret="s", scopes=auth.SCOPES)
    auth._save_token(creds, auth.YOUTUBE_LOGIN)
    assert (auth._load_token(auth.YOUTUBE_LOGIN).refresh_token, auth._load_token(auth.YOUTUBE_LOGIN).token) == ("r", "token")


def test_login_file_of_an_earlier_version_is_never_opened(google, tmp_path):
    """Loading a pickle can run any code"""
    (tmp_path / "token.pickle").write_bytes(b"cos\nsystem\n(S'touch hacked'\ntR.")
    auth.connect_youtube()
    assert len(google.logins) == 1 and not (tmp_path / "hacked").exists()
