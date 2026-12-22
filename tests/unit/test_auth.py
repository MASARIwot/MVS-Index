from argon2 import PasswordHasher

from mvs_index.api.auth import LoginRateLimiter, PasswordVerifier, csrf_matches


def test_argon2_hash_verifies() -> None:
    hashed = PasswordHasher().hash("correct-horse")
    verifier = PasswordVerifier(hashed)
    assert verifier.verify("correct-horse") is True
    assert verifier.verify("wrong") is False


def test_csrf_requires_matching_tokens() -> None:
    assert csrf_matches("abc", "abc") is True
    assert csrf_matches("abc", "xyz") is False
    assert csrf_matches(None, "abc") is False


def test_rate_limiter_blocks_after_max_failures() -> None:
    limiter = LoginRateLimiter(max_failures=5, window_seconds=900)
    for _ in range(5):
        assert limiter.too_many("1.1.1.1", now=10) is False
        limiter.record_failure("1.1.1.1", now=10)
    assert limiter.too_many("1.1.1.1", now=10) is True
    limiter.reset("1.1.1.1")
    assert limiter.too_many("1.1.1.1", now=10) is False
