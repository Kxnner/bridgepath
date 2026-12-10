from random import Random

import pytest
from langchain_core.embeddings import Embeddings


class FakeEmbeddings(Embeddings):
    def embed_query(self, text: str) -> list[float]:
        random = Random(text)
        return [random.uniform(-1, 1) for _ in range(8)]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self.embed_query(text) for text in texts]


@pytest.fixture
def fake_embeddings() -> Embeddings:
    return FakeEmbeddings()
