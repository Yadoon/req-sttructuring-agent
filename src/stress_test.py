import os
import sys
import json

# 确保 src 在路径中
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from api import load_config
from skills import SkillManager
from structuring import StructuringEngine
from structuring.llm_client import LLMClient
from structuring.prompt import build_extraction_prompt
from retrieval import Retriever
from ingestion.indexer import create_client, get_collection


def run_stress_test():
    print("\n🚀 启动压力测试...")
    cfg = load_config()

    # 1. 初始化引擎
    sm = SkillManager()
    ai_client = LLMClient(cfg.get("ai", {}))
    vs_cfg = cfg.get("vector_store", {})
    client = create_client(vs_cfg.get("persist_dir", "data/chroma"))
    collection = get_collection(client, vs_cfg.get("collection", "planning_docs"))
    retriever = Retriever(collection, cfg.get("retrieval", {}))
    engine = StructuringEngine(sm, retriever, ai_client, cfg.get("structuring", {}))

    # 2. 测试用例集 (覆盖不同维度)
    test_cases = [
        {"id": "T1_Standard_Gift", "input": "五一限时礼包，68元宝，限购1次，5月1日到5月5日，送皮肤券*1"},
        {"id": "T2_Standard_Recharge", "input": "周末充值返利活动，累计充值500元宝送武将"},
        {"id": "T3_Standard_Checkin", "input": "做一个连续签到活动，连续7天签到给大量金币"},
        {"id": "T4_Vague", "input": "最近搞个福利回馈，提升一下活跃度"},
        {"id": "T5_Oral", "input": "就按上周那个礼包搞，但是奖励翻倍"},
        {"id": "T6_Missing_Info", "input": "策划一个新手礼包"},
        {"id": "T7_Conflict", "input": "活动开始 5月10号，结束 5月1号，限购 5 次"},
        {"id": "T8_Multi_Skill", "input": "做一个充值送礼包活动，充值满 100 送限定皮肤"},
        {"id": "T9_No_Skill", "input": "明天服务器要停机维护，通知一下大家"},
        {"id": "T10_Complex",
         "input": "周年庆活动，全服登录送 100 钻，同时开启充值返利，累充 1000 送限定武将，活动永久有效，VIP 5 以上额外领双倍"},
    ]

    results = []

    print(f"\n📋 共 {len(test_cases)} 个用例，开始逐一测试:\n")

    for case in test_cases:
        print(f"{'=' * 60}")
        print(f"📝 测试 ID: {case['id']}")
        print(f"🗣️ 输入: {case['input']}")
        print("-" * 40)

        try:
            result = engine.process(case["input"])

            status = result.get("status", "unknown")
            matched = result.get("matched_skills", [])
            extracted_count = len(result.get("extracted_fields", {}))
            missing_count = len(result.get("pending_items", []))

            # 简单的自动化评估
            grade = "✅"
            if status == "no_skill_matched":
                grade = "❌ 意图失败"
            elif missing_count > 3:
                grade = "⚠️ 缺失过多"
            elif status == "need_more_info":
                grade = "🔄 正常反问中"  # 对于模糊输入这是正常的

            print(f"✅ 匹配: {matched}")
            print(f"📊 提取字段数: {extracted_count} (缺失 {missing_count})")
            print(f"🏷️ 状态: {status}")
            print(f"🏁 评级: {grade}")

            if result.get("message"):
                print(f"💬 AI 提示: {result['message'][:100]}")

            results.append({
                "id": case['id'],
                "status": "pass",
                "detail": f"Match: {matched}, Extracted: {extracted_count}"
            })

        except Exception as e:
            print(f"💥 运行报错: {e}")
            results.append({"id": case['id'], "status": "fail", "detail": str(e)})

    # 3. 生成总报告
    print(f"\n\n📊 === 压力测试最终报告 ===")
    passed = len([r for r in results if r["status"] == "pass"])
    failed = len([r for r in results if r["status"] == "fail"])

    print(f"🎯 总用例: {len(test_cases)}")
    print(f"✅ 成功处理: {passed}")
    print(f"❌ 崩溃/异常: {failed}")
    print(f"📈 成功率: {(passed / len(test_cases)) * 100:.1f}%")
    print("=" * 40)


if __name__ == "__main__":
    run_stress_test()
