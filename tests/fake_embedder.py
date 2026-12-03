import hashlib
from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import numpy as np
from sqlalchemy.orm import Session, sessionmaker

from minibrain.registry.models import BaseModel, BaseModelStatus
from minibrain.retrieval.embedders import DEFAULT_EMBEDDER, SHARED, EmbedderSpec, normalized
from minibrain.retrieval.search import STOP_WORDS, terms

DIMENSIONS = 256
EMBEDDER_REPO = "ibm-granite/granite-embedding-30m-english"


class FakeEmbedder:
    def __init__(self) -> None:
        self.embedded = 0
        self.asked = 0

    def vector(self, text: str) -> np.ndarray:
        found = np.zeros(DIMENSIONS, dtype=np.float32)
        for word in terms(text):
            if word in STOP_WORDS:
                continue
            digest = hashlib.sha256(word.encode(), usedforsecurity=False).hexdigest()
            found[int(digest[:8], 16) % DIMENSIONS] += 1.0
        if not found.any():
            found[0] = 1.0
        return found

    def documents(self, texts: Sequence[str]) -> np.ndarray:
        self.embedded += len(texts)
        return normalized(np.vstack([self.vector(text) for text in texts]))

    def queries(self, texts: Sequence[str]) -> np.ndarray:
        self.asked += len(texts)
        return normalized(np.vstack([self.vector(text) for text in texts]))


@contextmanager
def fake_embedder() -> Iterator[FakeEmbedder]:
    found = FakeEmbedder()

    def factory(_spec: EmbedderSpec) -> FakeEmbedder:
        return found

    before = SHARED.factory
    SHARED.factory = factory
    SHARED.loaded.clear()
    try:
        yield found
    finally:
        SHARED.factory = before
        SHARED.loaded.clear()


def install_embedder(sessions: sessionmaker[Session], key: str = DEFAULT_EMBEDDER) -> None:
    with sessions() as session:
        if session.get(BaseModel, key) is None:
            session.add(
                BaseModel(
                    id=key,
                    source="download",
                    name="granite embedding 30m english",
                    repo=EMBEDDER_REPO,
                    revision="9b5b096411652ec1189c68fcfb90d0a82c5b45af",
                    status=BaseModelStatus.AVAILABLE,
                    license="apache-2.0",
                    files=[],
                )
            )
            session.commit()
