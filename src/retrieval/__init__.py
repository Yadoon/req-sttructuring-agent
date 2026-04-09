"""RAG 混合检索引擎"""

from loguru import logger


class Retriever:
    """
    RAG 检索器。
    语义向量检索 + metadata 过滤（活动类型、日期等）。
    """

    def __init__(self, collection, config: dict | None = None):
        self._collection = collection
        cfg = config or {}
        self._top_k = cfg.get("top_k", 3)
        self._min_similarity = cfg.get("min_similarity", 0.6)

    def search(
        self,
        query: str,
        activity_type: str | None = None,
        top_k: int | None = None,
    ) -> list[dict]:
        """
        混合检索: 语义向量 + 活动类型过滤。
        返回 top-K 最相似的历史策划案。
        """
        k = top_k or self._top_k
        where = {}
        if activity_type:
            where["type"] = activity_type

        results = self._collection.query(
            query_texts=[query],
            n_results=k,
            where=where if where else None,
        )

        docs = []
        for i, doc in enumerate(results.get("documents", [[]])[0]):
            metadata = {}
            if results.get("metadatas"):
                metadata = results["metadatas"][0][i]
            distance = None
            if results.get("distances"):
                distance = results["distances"][0][i]

            docs.append({
                "text": doc,
                "metadata": metadata,
                "distance": distance,
                "id": results["ids"][0][i] if results.get("ids") else None,
            })

        logger.debug(f"检索到 {len(docs)} 个相关文档 query='{query[:30]}...'")
        return docs
