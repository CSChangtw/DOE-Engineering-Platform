class DOEMasterAgent:
    """Orchestrator contract; LLM planning must delegate numerical work to Python engines."""

    agent_id = "doe-master-agent"
    responsibilities = (
        "需求解析與資訊缺口辨識",
        "DOE 方法建議與適用條件檢查",
        "呼叫確定性設計／統計工具",
        "整合結果、限制與待確認事項",
    )

    def plan(self, user_request: str) -> dict:
        return {
            "agent": self.agent_id,
            "status": "scaffold_only",
            "request": user_request,
            "next_step": "validate_factors_and_responses",
        }
