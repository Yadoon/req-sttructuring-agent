"""查看 LLM 轨迹日志"""

import json
from pathlib import Path

log_file = Path("logs/llm_trace.log")

if not log_file.exists():
    print("❌ 未找到日志文件，请先跑一次测试")
else:
    print(f"\n📄 读取 {log_file} 最新记录:\n")
    
    # 简单读取并打印，因为现在日志里包含了完整的 Prompt 和 Response
    # 你可以直接去 logs/llm_trace.log 里看完整内容
    
    content = log_file.read_text(encoding="utf-8")
    
    # 只显示最后 3000 字符，避免刷屏
    # 但完整内容已经存在文件里了
    print(content[-3000:])
    print("\n... 更多详细信息请查看 logs/llm_trace.log ...")
