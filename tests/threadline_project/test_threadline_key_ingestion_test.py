from app.features.threadline_project.utils.hash_ingestion_key import (
    generate_hash_ingestion_key,
    generate_raw_ingestion_key,
)


def test_generate_raw_ingestion_key_has_threadline_prefix():
    raw_key = generate_raw_ingestion_key()

    assert raw_key.startswith("tl_live_")


def test_raw_key_length():
    token = generate_raw_ingestion_key()
    assert len(token) >= 48


def test_multiple_unique_key_generation():
    key_1 = generate_raw_ingestion_key()
    key_2 = generate_raw_ingestion_key()
    assert key_1 != key_2


def test_hash_consistency():

    raw_secret = generate_raw_ingestion_key()
    hash_1 = generate_hash_ingestion_key(raw_secret)
    hash_2 = generate_hash_ingestion_key(raw_secret)

    assert hash_1 == hash_2


def test_hash_consistency_for_different_values():

    raw_secret = generate_raw_ingestion_key()
    raw_secret_2 = generate_raw_ingestion_key()
    hash_1 = generate_hash_ingestion_key(raw_secret)
    hash_2 = generate_hash_ingestion_key(raw_secret_2)

    assert hash_1 != hash_2


def test_hash_ingestion_key_does_not_return_raw_key():
    raw_secret = generate_raw_ingestion_key()

    key_hash = generate_hash_ingestion_key(raw_secret)

    assert key_hash != raw_secret


def test_hash_valid_characters():
    raw_secret = generate_raw_ingestion_key()
    key_hash = generate_hash_ingestion_key(raw_secret)
    assert len(key_hash) == 64
    assert all(char in "0123456789abcdef" for char in key_hash)
