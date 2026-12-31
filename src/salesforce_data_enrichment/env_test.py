import pytest

from salesforce_data_enrichment.env import _REQUIRED_VARS, check_required_env_vars


@pytest.fixture(autouse=True)
def all_vars_set(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _REQUIRED_VARS:
        monkeypatch.setenv(name, "value")


def test_passes_when_everything_is_set() -> None:
    check_required_env_vars()


def test_exits_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MAILCHIMP_KEY")
    with pytest.raises(SystemExit, match="MAILCHIMP_KEY"):
        check_required_env_vars()


def test_exits_when_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    """GitHub Actions sets an empty string when a secret doesn't exist."""
    monkeypatch.setenv("MAILCHIMP_KEY", "")
    with pytest.raises(SystemExit, match="MAILCHIMP_KEY"):
        check_required_env_vars()
