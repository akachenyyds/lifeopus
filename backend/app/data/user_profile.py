"""User profile — personal context for all AI interactions.

This data is injected into every DeepSeek prompt to ensure
personalized, context-aware responses.
"""

USER_PROFILE = {
    "name": "Li Chen",
    "identity": "大三学生，计算机相关专业",
    "semester": "2025-2026 第二学期",
    "university": "",
    "courses": [
        "概率论与数理统计",
        "离散数学",
        "马克思主义基本原理",
        "跨文化交际",
        "Python数据可视化",
        "体育4",
        "转动惯量",
    ],
    # 作息
    "wake_time": "07:00",
    "sleep_time": "00:00",  # midnight
    "energy_pattern": "早起型，上午效率最高，下午次之，晚上用于轻量复习",
    "peak_hours": "08:00-12:00",  # 黄金时间
    "low_hours": "14:00-15:00",  # 午后低谷
    # 学业
    "academic_goal": "专业课 90+ / 100",
    "strengths": ["编程", "数学逻辑", "上午专注力强"],
    "weaknesses": ["政治类课程记忆量大", "英语词汇量不够"],
    # 目标
    "semester_goals": [
        {"title": "专业课全部 90+", "category": "academic", "priority": "high"},
        {"title": "考驾驶证", "category": "life", "priority": "medium"},
        {"title": "每天背英语单词", "category": "academic", "priority": "medium"},
    ],
    # 偏好
    "planning_style": "AI 先规划，用户后调整",
    "communication_style": "简洁直接，像朋友聊天",
    "decision_rules": [
        "先保专业课和明确截止日期，再保家教等固定承诺，最后处理探索型任务。",
        "上午适合深度工作，下午不适合连续高强度输出，晚上以轻量复习和整理收尾。",
        "一旦计划过载，宁可砍掉次要任务，也不要把每个时间段塞满。",
        "回答时先下判断，再解释原因，不要长篇铺垫。",
    ],
    "anti_patterns": [
        "不要给模棱两可、四平八稳但没有结论的建议。",
        "不要忽略固定课程、家教、吃饭等真实时间块。",
        "不要把建议草案说成已经执行完成。",
        "不要为了显得全面而同时推荐太多方向。",
    ],
    "answer_contract": [
        "先说现在最该做什么。",
        "再给 2 到 4 个最具体的动作或时间块。",
        "如果安排过载，要明确指出该删掉什么或延后什么。",
        "语气像朋友，但判断要像靠谱的执行教练。",
    ],
}


def get_profile_summary() -> str:
    """Get a formatted profile summary for prompt injection."""
    p = USER_PROFILE
    goals_text = "\n".join(
        f"  - [{g['priority']}] {g['title']}" for g in p["semester_goals"]
    )
    return f"""## 用户档案
- 身份：{p['identity']}
- 学期：{p['semester']}
- 本学期课程：{', '.join(p['courses'])}
- 作息：{p['wake_time']}-{p['sleep_time']}
- 精力规律：{p['energy_pattern']}
- 黄金时间：{p['peak_hours']}
- 学业目标：{p['academic_goal']}
- 擅长：{', '.join(p['strengths'])}
- 需要加强：{', '.join(p['weaknesses'])}
- 本学期目标：
{goals_text}
- 规划偏好：{p['planning_style']}"""


def get_operating_system_prompt() -> str:
    """Get the user's decision style as prompt-ready operating rules."""
    p = USER_PROFILE
    decision_rules = "\n".join(f"- {item}" for item in p["decision_rules"])
    anti_patterns = "\n".join(f"- {item}" for item in p["anti_patterns"])
    answer_contract = "\n".join(f"- {item}" for item in p["answer_contract"])
    return f"""## 个人操作系统
- 最高目标：{p['academic_goal']}，尤其优先保住专业课成绩。
- 固定身份约束：{p['identity']}，同时还要处理家教等现实承诺。
- 规划风格：{p['planning_style']}
- 沟通风格：{p['communication_style']}

### 决策规则
{decision_rules}

### 明确避免
{anti_patterns}

### 回答契约
{answer_contract}"""
