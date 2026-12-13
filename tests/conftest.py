from __future__ import annotations

from pathlib import Path

import pytest
from ledgercore import StorageBinding, initialize_external_store, write_storage_binding

PROJECT_UUID = "081c7c05-2d10-42b7-9b37-3d814c2f400a"


@pytest.fixture
def store(tmp_path: Path) -> Path:
    root = tmp_path / "ledger"
    initialize_external_store(root)
    data = root / "taskledger" / PROJECT_UUID / "data"
    data.mkdir(parents=True)
    write_storage_binding(
        data,
        StorageBinding(
            schema_version=1,
            layout_version=3,
            project_uuid=PROJECT_UUID,
            project_name="example",
            tool="taskledger",
            mount="data",
            storage="external",
        ),
    )
    (data / "task.md").write_text("canonical\n", encoding="utf-8")
    return root
