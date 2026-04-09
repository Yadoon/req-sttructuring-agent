"""Confluence 文档采集 + 向量化入库管道"""

from loguru import logger


class ConfluenceLoader:
    """从 Confluence 加载策划案文档"""

    def __init__(self, config: dict):
        self._base_url = config.get("base_url", "")
        self._token = config.get("token", "")
        self._space_key = config.get("space_key", "")

    def fetch_pages(self, space_key: str = "") -> list[dict]:
        """拉取指定空间的所有页面"""
        # TODO: 实现 Confluence REST API 调用
        raise NotImplementedError("Confluence API 集成待实现")

    def fetch_page(self, page_id: str) -> dict:
        """拉取单个页面内容"""
        raise NotImplementedError("Confluence API 集成待实现")


class DocumentChunker:
    """按活动粒度切分文档"""

    def __init__(self, strategy: str = "activity"):
        self._strategy = strategy

    def chunk(self, document: dict) -> list[dict]:
        """
        将文档切分为 chunks。
        每个 chunk 包含: text, metadata (活动类型、日期、标题层级等)
        """
        # TODO: 实现按活动粒度切分
        raise NotImplementedError("文档切分待实现")


class VectorIndexer:
    """将文档 chunks 向量化并存入 ChromaDB"""

    def __init__(self, collection):
        self._collection = collection

    def index(self, chunks: list[dict]) -> int:
        """
        将 chunks 存入向量库。
        返回成功入库的数量。
        """
        documents = [c["text"] for c in chunks]
        metadatas = [c.get("metadata", {}) for c in chunks]
        ids = [c.get("id", f"chunk_{i}") for i, c in enumerate(chunks)]

        self._collection.add(
            documents=documents,
            metadatas=metadatas,
            ids=ids,
        )
        logger.info(f"已入库 {len(documents)} 个 chunks")
        return len(documents)
