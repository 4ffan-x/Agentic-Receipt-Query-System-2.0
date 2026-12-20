from unittest.mock import Mock

import pytest

import scripts.setup_collection as setup_script


def test_existing_collection_is_not_deleted_without_recreate(monkeypatch):
    client = Mock()
    client.collection_exists.return_value = True
    monkeypatch.setattr(setup_script, "client", client)

    with pytest.raises(RuntimeError, match="Use --recreate"):
        setup_script.setup_collection()

    client.delete_collection.assert_not_called()
    client.create_collection.assert_not_called()
