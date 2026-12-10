from nimbusdesk.infrastructure.models import Base


def test_required_tables_exist():
    expected_tables = {
        "organizations",
        "users",
        "conversations",
        "messages",
        "tickets",
        "memories",
    }

    assert expected_tables.issubset(Base.metadata.tables.keys())


def test_memory_has_version_and_deletion_flag():
    columns = Base.metadata.tables["memories"].columns

    assert "version" in columns
    assert "is_deleted" in columns


def test_ticket_has_idempotency_key():
    columns = Base.metadata.tables["tickets"].columns

    assert "idempotency_key" in columns