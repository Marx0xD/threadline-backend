from unittest.mock import Mock, call

import pytest

import app.features.indexing_retrieval.embeddings as embeddings_module
from app.features.indexing_retrieval.embeddings import EmbeddingService
from app.features.indexing_retrieval.exceptions import EmbeddingInputTooLargeError


class ArrayResult:
    def __init__(self, value):
        self.value = value

    def tolist(self):
        return self.value


def _service(monkeypatch, *, cuda_available=False):
    model = Mock()
    model.tokenizer.return_value = {"input_ids": [1]}
    sentence_transformer = Mock(return_value=model)
    monkeypatch.setattr(
        embeddings_module.torch.cuda,
        "is_available",
        lambda: cuda_available,
    )
    monkeypatch.setattr(
        embeddings_module,
        "SentenceTransformer",
        sentence_transformer,
    )
    return EmbeddingService(), model, sentence_transformer


def test_embed_returns_1024_dimension_float_list(monkeypatch):
    service, model, _ = _service(monkeypatch)
    model.encode_document.return_value = ArrayResult([0.25] * 1024)

    result = service.embed("payment handler")

    model.encode_document.assert_called_once_with("payment handler")
    assert isinstance(result, list)
    assert len(result) == 1024
    assert all(isinstance(value, float) for value in result)


def test_embed_rejects_wrong_dimension(monkeypatch):
    service, model, _ = _service(monkeypatch)
    model.encode_document.return_value = ArrayResult([0.25] * 1023)

    with pytest.raises(ValueError, match="Expected embedding dimension 1024, got 1023"):
        service.embed("payment handler")


def test_embed_many_batches_documents_and_returns_vector_per_input(monkeypatch):
    service, model, _ = _service(monkeypatch)
    texts = ["payment handler", "refund handler"]
    model.encode_document.return_value = ArrayResult(
        [[0.25] * 1024, [0.5] * 1024]
    )

    result = service.embed_many(texts)

    model.encode_document.assert_called_once_with(texts, batch_size=32)
    assert len(result) == len(texts)
    assert all(len(embedding) == 1024 for embedding in result)


def test_embed_many_rejects_any_wrong_dimension(monkeypatch):
    service, model, _ = _service(monkeypatch)
    model.encode_document.return_value = ArrayResult(
        [[0.25] * 1024, [0.5] * 1023]
    )

    with pytest.raises(ValueError, match="Expected dimension 1024, got 1023"):
        service.embed_many(["payment handler", "refund handler"])


def test_embed_query_uses_query_encoder(monkeypatch):
    service, model, _ = _service(monkeypatch)
    model.encode_query.return_value = ArrayResult([0.75] * 1024)

    result = service.embed_query("why did payment fail?")

    model.encode_query.assert_called_once_with("why did payment fail?")
    model.encode_document.assert_not_called()
    assert len(result) == 1024


def test_embed_query_rejects_wrong_dimension(monkeypatch):
    service, model, _ = _service(monkeypatch)
    model.encode_query.return_value = ArrayResult([0.75] * 1025)

    with pytest.raises(ValueError, match="Expected embedding dimension 1024, got 1025"):
        service.embed_query("why did payment fail?")


def test_oversized_embed_input_raises_before_document_encoding(monkeypatch):
    service, model, _ = _service(monkeypatch)
    oversized_count = EmbeddingService.MAX_INPUT_TOKENS + 1
    model.tokenizer.return_value = {"input_ids": range(oversized_count)}

    with pytest.raises(EmbeddingInputTooLargeError) as caught:
        service.embed("oversized document")

    assert str(caught.value) == (
        f"Embedding input has {oversized_count} tokens; "
        f"maximum allowed is {EmbeddingService.MAX_INPUT_TOKENS}."
    )
    model.encode_document.assert_not_called()


def test_oversized_query_raises_before_query_encoding(monkeypatch):
    service, model, _ = _service(monkeypatch)
    oversized_count = EmbeddingService.MAX_INPUT_TOKENS + 1
    model.tokenizer.return_value = {"input_ids": range(oversized_count)}

    with pytest.raises(EmbeddingInputTooLargeError):
        service.embed_query("oversized query")

    model.encode_query.assert_not_called()


def test_embed_many_validates_every_input_before_batch_encoding(monkeypatch):
    service, model, _ = _service(monkeypatch)
    texts = ["first document", "second document", "third document"]
    model.tokenizer.side_effect = [
        {"input_ids": range(3)},
        {"input_ids": range(4)},
        {"input_ids": range(5)},
    ]
    model.encode_document.return_value = ArrayResult(
        [[0.25] * 1024 for _ in texts]
    )

    service.embed_many(texts)

    assert model.tokenizer.call_args_list == [
        call(text, truncation=False, add_special_tokens=True)
        for text in texts
    ]
    model.encode_document.assert_called_once_with(texts, batch_size=32)


def test_embed_many_rejects_entire_batch_when_one_input_is_oversized(monkeypatch):
    service, model, _ = _service(monkeypatch)
    texts = ["first document", "oversized document", "third document"]
    oversized_count = EmbeddingService.MAX_INPUT_TOKENS + 1
    model.tokenizer.side_effect = [
        {"input_ids": range(3)},
        {"input_ids": range(oversized_count)},
        {"input_ids": range(5)},
    ]

    with pytest.raises(EmbeddingInputTooLargeError) as caught:
        service.embed_many(texts)

    assert "input at index 1" in str(caught.value)
    assert model.tokenizer.call_count == len(texts)
    model.encode_document.assert_not_called()


@pytest.mark.parametrize(
    ("cuda_available", "expected_device"),
    [(True, "cuda"), (False, "cpu")],
)
def test_embedding_service_selects_available_device(
    monkeypatch,
    cuda_available,
    expected_device,
):
    service, _, sentence_transformer = _service(
        monkeypatch,
        cuda_available=cuda_available,
    )

    assert service.device == expected_device
    sentence_transformer.assert_called_once_with(
        EmbeddingService.MODEL_NAME,
        device=expected_device,
        revision=EmbeddingService.MODEL_REVISION,
    )
