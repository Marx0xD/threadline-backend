from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.features.source_intelligence.schemas import SourceSnapshotBatchUploadRequest


def test_batch_requires_at_least_one_snapshot() -> None:
    with pytest.raises(ValidationError):
        SourceSnapshotBatchUploadRequest(snapshots=[])


def test_batch_validates_nested_payload_before_service_execution() -> None:
    with pytest.raises(ValidationError):
        SourceSnapshotBatchUploadRequest(
            snapshots=[
                {
                    "source_version_key": str(uuid4()),
                    "snapshot_hash": "a" * 64,
                    "head_commit": None,
                    "is_dirty": False,
                    "files": [
                        {
                            "relative_path": "/not/relative.py",
                            "file_hash": "b" * 64,
                            "language": "python",
                            "parse_status": "success",
                        }
                    ],
                }
            ]
        )
