"""种子数据入库脚本 — 读取 data/seed/ → 向量化存入 ChromaDB"""

import sys
from pathlib import Path

# 将 src 加入路径
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ingestion.seed_loader import load_seed_files
from ingestion.indexer import create_client, get_collection, upsert_chunks


def main():
    seed_dir = Path(__file__).parent.parent / "data" / "seed"
    persist_dir = str(Path(__file__).parent.parent / "data" / "chroma")

    print(f"读取种子数据: {seed_dir}")
    chunks = load_seed_files(seed_dir)
    if not chunks:
        print("未找到种子数据文件")
        return

    print(f"初始化 ChromaDB: {persist_dir}")
    client = create_client(persist_dir)
    collection = get_collection(client)

    print(f"入库前 count={collection.count()}")
    count = upsert_chunks(collection, chunks)
    print(f"入库完成: {count} 个 chunks, 总 count={collection.count()}")


if __name__ == "__main__":
    main()
