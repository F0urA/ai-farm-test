import unittest

from app.records import read_record


class RecordAccessTest(unittest.TestCase):
    def test_owner_can_read(self) -> None:
        record = {"owner_id": "alice", "body": "ok"}
        self.assertEqual(read_record("alice", record)["body"], "ok")

    def test_other_user_cannot_read(self) -> None:
        record = {"owner_id": "alice", "body": "secret"}
        with self.assertRaises(PermissionError):
            read_record("bob", record)


if __name__ == "__main__":
    unittest.main()
