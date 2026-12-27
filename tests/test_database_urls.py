import pytest

from backend.database import normalize_database_url


@pytest.mark.parametrize(
    "scheme",
    ["postgres", "postgresql", "postgresql+psycopg", "postgresql+psycopg2"],
)
def test_postgres_urls_use_psycopg2_without_changing_parameters(scheme):
    # Reserved example domain and synthetic credentials only.
    remainder = "example_user:example%40pass@db.example.invalid/app?sslmode=require&channel_binding=require"
    assert normalize_database_url(f"{scheme}://{remainder}") == f"postgresql+psycopg2://{remainder}"


@pytest.mark.parametrize("url", ["sqlite:///:memory:", "sqlite:///local.db"])
def test_non_postgres_urls_are_unchanged(url):
    assert normalize_database_url(url) == url
