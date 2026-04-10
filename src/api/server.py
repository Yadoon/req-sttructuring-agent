"""HTTP API — FastAPI 接口"""

from fastapi import FastAPI
from pydantic import BaseModel

from skills import SkillManager

app = FastAPI(title="策划需求结构化助手", version="0.1.0")
skill_manager = SkillManager()


# ─── Request / Response Models ─────────────────────────────

class AnalyzeRequest(BaseModel):
    text: str  # 策划自然语言输入


class FieldInfo(BaseModel):
    name: str
    type: str
    ask: str
    pitfall: str | None = None


class AnalyzeResponse(BaseModel):
    matched_skills: list[str]
    required_fields: list[FieldInfo]
    missing_fields: list[FieldInfo]
    extracted_fields: dict


class SkillDetail(BaseModel):
    skill: str
    aliases: list[str]
    fields: list[FieldInfo]


# ─── Endpoints ─────────────────────────────────────────────

@app.get("/skills")
def list_skills() -> list[str]:
    """列出所有可用 Skill"""
    return skill_manager.list_skills()


@app.get("/skills/{name}")
def get_skill(name: str) -> SkillDetail | dict:
    """获取指定 Skill 详情"""
    skill = skill_manager.get(name)
    if not skill:
        return {"error": f"Skill '{name}' 不存在"}
    fields = [
        FieldInfo(
            name=f["name"],
            type=f.get("type", "string"),
            ask=f.get("ask", ""),
            pitfall=f.get("pitfall"),
        )
        for f in skill.get("fields", [])
    ]
    return SkillDetail(
        skill=skill["skill"],
        aliases=skill.get("aliases", []),
        fields=fields,
    )


@app.post("/analyze")
def analyze(req: AnalyzeRequest) -> AnalyzeResponse:
    """
    分析策划输入:
    - 匹配活动类型
    - 返回必填字段 + 缺失字段
    """
    matches = skill_manager.match(req.text)
    if not matches:
        return AnalyzeResponse(
            matched_skills=[],
            required_fields=[],
            missing_fields=[],
            extracted_fields={},
        )

    skill = matches[0]
    skill_name = skill["skill"]

    required = skill_manager.get_required_fields(skill_name)
    # 当前还没有 AI 提取，所以 extracted 为空，missing = required
    missing = skill_manager.get_missing_fields(skill_name, {})

    def to_field_info(f: dict) -> FieldInfo:
        return FieldInfo(
            name=f["name"],
            type=f.get("type", "string"),
            ask=f.get("ask", ""),
            pitfall=f.get("pitfall"),
        )

    return AnalyzeResponse(
        matched_skills=[s["skill"] for s in matches],
        required_fields=[to_field_info(f) for f in required],
        missing_fields=[to_field_info(f) for f in missing],
        extracted_fields={},
    )


@app.get("/health")
def health():
    return {"status": "ok", "skills_loaded": len(skill_manager.list_skills())}
