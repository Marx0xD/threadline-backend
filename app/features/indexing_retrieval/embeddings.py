import torch
from sentence_transformers import SentenceTransformer

from app.features.indexing_retrieval.exceptions import EmbeddingInputTooLargeError


class EmbeddingService:
    # create a model provider at some point

    PROVIDER = "sentence-transformers"
    MODEL_NAME = "Qwen/Qwen3-Embedding-0.6B"
    MODEL_REVISION = "97b0c614be4d77ee51c0cef4e5f07c00f9eb65b3"
    DIMENSION = 1024
    MAX_INPUT_TOKENS = 32768

    def __init__(self) -> None:
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = SentenceTransformer(
            self.MODEL_NAME,
            device=self.device,
            revision=self.MODEL_REVISION,
        )

    def _token_count(self, text: str) -> int:
        tokens = self.model.tokenizer(
            text,
            truncation=False,
            add_special_tokens=True,
        )
        return len(tokens["input_ids"])

    def _validate_token_count(
        self,
        token_count: int,
        *,
        input_index: int | None = None,
    ) -> None:
        if token_count <= self.MAX_INPUT_TOKENS:
            return

        input_label = (
            "Embedding input"
            if input_index is None
            else f"Embedding input at index {input_index}"
        )
        raise EmbeddingInputTooLargeError(
            f"{input_label} has {token_count} tokens; "
            f"maximum allowed is {self.MAX_INPUT_TOKENS}."
        )

    def embed(
        self,
        text: str,
    ) -> list[float]:
        self._validate_token_count(self._token_count(text))

        embedding = self.model.encode_document(text)
        result = embedding.tolist()

        if len(result) != self.DIMENSION:
            raise ValueError(
                f"Expected embedding dimension {self.DIMENSION}, got {len(result)}"
            )

        return result

    def embed_many(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        token_counts = [self._token_count(text) for text in texts]
        for index, token_count in enumerate(token_counts):
            self._validate_token_count(token_count, input_index=index)

        embeddings = self.model.encode_document(
            texts,
            batch_size=32,
        )

        results = embeddings.tolist()

        for embedding in results:
            if len(embedding) != self.DIMENSION:
                raise ValueError(
                    f"Expected dimension {self.DIMENSION}, got {len(embedding)}"
                )

        return results

    def embed_query(
        self,
        query: str,
    ) -> list[float]:
        self._validate_token_count(self._token_count(query))

        embedding = self.model.encode_query(query)
        result = embedding.tolist()

        if len(result) != self.DIMENSION:
            raise ValueError(
                f"Expected embedding dimension {self.DIMENSION}, got {len(result)}"
            )

        return result
