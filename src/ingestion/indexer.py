"""ChromaDB 向量入库 — 初始化 collection + upsert 入库"""

import chromadb
from loguru import logger


def create_client(persist_dir: str = "data/chroma") -> chromadb.ClientAPI:
    """创建 ChromaDB 持久化 client"""
    client = chromadb.PersistentClient(path=persist_dir)
    logger.debug(f"ChromaDB client 初始化 persist_dir={persist_dir}")
    return client


def get_collection(
    client: chromadb.ClientAPI, name: str = "planning_docs"
) -> chromadb.Collection:
    """获取或创建 collection"""
    collection = client.get_or_create_collection(name=name)
    logger.debug(f"Collection '{name}' count={collection.count()}")
    return collection


def upsert_chunks(collection: chromadb.Collection, chunks: list[dict]) -> int:
    """
    将 chunks upsert 到 collection（相同 ID 会更新）。

    chunks: [{"id": "xxx", "text": "...", "metadata": {"type": "礼包", ...}}, ...]
    返回: 入库数量
    """
    if not chunks:
        return 0

    ids = [c["id"] for c in chunks]
    documents = [c["text"] for c in chunks]
    metadatas = [c.get("metadata", {}) for c in chunks]

    collection.upsert(
        ids=ids,
        documents=documents,
        metadatas=metadatas,
    )
    logger.info(f"upsert {len(chunks)} 个 chunks → collection count={collection.count()}")
    return len(chunks)
