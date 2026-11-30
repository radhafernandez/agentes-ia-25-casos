from agentkit.storage import LocalStore


def test_local_delete(tmp_path):
    s = LocalStore(tmp_path)
    s.put("a/b.txt", b"x")
    s.delete("a/b.txt")
    s.delete("a/b.txt")  # idempotente
    assert s.list("a/") == []
