import torch
from sentence_transformers import SentenceTransformer


class EmbeddingService:
    PROVIDER = "sentence-transformers"
    MODEL_NAME = "Qwen/Qwen3-Embedding-0.6B"
    DIMENSION = 1024

    def __init__(self) -> None:
        self.device = "cuda" if torch.cuda.is_available() else "cpu"

        self.model = SentenceTransformer(
            self.MODEL_NAME,
            device=self.device,
        )

    def embed(
        self,
        text: str,
    ) -> list[float]:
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
        query: str
    ) -> list[float]:
        embedding = self.model.encode_query(query)
        result = embedding.tolist()
        if len(result) != self.DIMENSION:
            raise ValueError(
                f"Expected embedding dimension {self.DIMENSION}, got {len(result)}"
            )
        return result
        