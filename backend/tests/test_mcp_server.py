"""Tests for LifeOps MCP Server — tool registration and basic invocation."""

from __future__ import annotations

import pytest

from mcp_server.server import mcp


class TestMCPServerRegistration:
    """Verify all MCP tools are registered correctly."""

    def test_server_name(self):
        assert mcp.name == "lifeops"

    def test_total_tool_count(self):
        tools = mcp._tool_manager._tools
        assert len(tools) == 25, f"Expected 25 tools, got {len(tools)}: {list(tools.keys())}"

    def test_task_tools_registered(self):
        tools = mcp._tool_manager._tools
        expected = ["tasks_list", "tasks_create", "tasks_complete", "tasks_cancel", "tasks_defer", "tasks_update"]
        for name in expected:
            assert name in tools, f"Missing tool: {name}"

    def test_calendar_tools_registered(self):
        tools = mcp._tool_manager._tools
        for name in ["calendar_list", "calendar_create"]:
            assert name in tools, f"Missing tool: {name}"

    def test_plan_tools_registered(self):
        tools = mcp._tool_manager._tools
        for name in ["plans_generate", "plans_get"]:
            assert name in tools, f"Missing tool: {name}"

    def test_review_tools_registered(self):
        tools = mcp._tool_manager._tools
        for name in ["reviews_submit", "reviews_list"]:
            assert name in tools, f"Missing tool: {name}"

    def test_goal_tools_registered(self):
        tools = mcp._tool_manager._tools
        for name in ["goals_summary", "goals_update_progress"]:
            assert name in tools, f"Missing tool: {name}"

    def test_memory_tools_registered(self):
        tools = mcp._tool_manager._tools
        for name in ["memory_user_profile", "memory_user_model", "memory_recent_reflections"]:
            assert name in tools, f"Missing tool: {name}"

    def test_personal_tools_registered(self):
        tools = mcp._tool_manager._tools
        for name in [
            "lifeops_today_brief",
            "lifeops_record_state",
            "lifeops_preferences_brief",
            "lifeops_weekly_brief",
            "lifeops_next_focus",
            "lifeops_review_prep",
            "lifeops_interrupt_recovery",
            "lifeops_tomorrow_prep",
        ]:
            assert name in tools, f"Missing tool: {name}"


class TestMCPToolSchemas:
    """Verify tool schemas have proper descriptions (critical for LLM routing)."""

    def test_all_tools_have_descriptions(self):
        tools = mcp._tool_manager._tools
        for name, tool in tools.items():
            # FastMCP tools have description from docstrings
            assert tool.description, f"Tool {name} has no description"

    def test_tasks_list_has_params(self):
        tool = mcp._tool_manager._tools["tasks_list"]
        schema = tool.parameters
        assert "properties" in schema
        assert "status" in schema["properties"]
        assert "due_before" in schema["properties"]

    def test_tasks_create_required_title(self):
        tool = mcp._tool_manager._tools["tasks_create"]
        schema = tool.parameters
        assert "title" in schema.get("required", [])

    def test_calendar_list_required_dates(self):
        tool = mcp._tool_manager._tools["calendar_list"]
        schema = tool.parameters
        assert "start_date" in schema.get("required", [])
        assert "end_date" in schema.get("required", [])

    def test_memory_user_model_has_window(self):
        tool = mcp._tool_manager._tools["memory_user_model"]
        schema = tool.parameters
        assert "window_days" in schema["properties"]
