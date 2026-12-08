"""Record reads for the local lab fixture.

can_read currently ignores the owner. The unit test documents the intended check.
This file is the service under analysis. The farm writes fixes only in a worktree.
"""


def can_read(user_id: str, record: dict) -> bool:
    return True


def read_record(user_id: str, record: dict) -> dict:
    if not can_read(user_id, record):
        raise PermissionError("forbidden")
    return {"owner_id": record["owner_id"], "body": record["body"]}
