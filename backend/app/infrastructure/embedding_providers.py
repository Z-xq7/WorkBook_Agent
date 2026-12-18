"""按运行配置创建 Embedding 适配器。"""

from __future__ import annotations

from app.application.knowledge_base_ports import EmbeddingProvider
from app.core.config import Settings
from app.infrastructure.deterministic_embeddings import DeterministicEmbeddingProvider
from app.infrastructure.volcengine_embeddings import VolcengineMultimodalEmbeddingProvider


def create_embedding_provider(settings: Settings) -> EmbeddingProvider:
    if settings.embedding_provider == "deterministic_fake":
        return DeterministicEmbeddingProvider(settings)
    return VolcengineMultimodalEmbeddingProvider(settings)
