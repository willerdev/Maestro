from app.core.security import hash_password, verify_password


def test_verify_password_accepts_a_matching_hash():
    digest = hash_password("Sup3rSecret12")
    assert verify_password("Sup3rSecret12", digest) is True
    assert verify_password("WrongPassword1", digest) is False


def test_verify_password_never_raises_on_corrupt_hashes():
    assert verify_password("anything", "") is False
    assert verify_password("anything", "not-a-hash") is False
    assert verify_password("anything", "$argon2id$v=19$m=65536,t=3,p=4$aaaa$bbbb") is False
