"""管理端点（/admin）的单元测试。

测试范围：
- GET /admin/health: 健康检查端点
- GET /admin/config: 配置查看端点（含脱敏验证）
- POST /admin/preferences/export: RLHF 偏好数据导出端点
"""

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, MagicMock, patch

from src.api.app import create_app


# ═══════════════════════════════════════════════════════════════════════
# 模拟 Agent Runtime —— 为 admin 端点测试提供可控的运行环境
# ═══════════════════════════════════════════════════════════════════════


@pytest.fixture
def mock_agent_admin():
    """创建模拟的 AgentRuntime，用于 /admin 端点测试。

    模拟 settings 返回测试配置数据（包含敏感字段），
    tool_registry 返回固定工具数，feedback_collector 默认为 None。
    """
    agent = MagicMock()
    # 模拟 settings 属性
    agent.settings.llm_model = "test-model"
    agent.settings.llm_provider = "test-provider"
    agent.settings.raw = {
        "llm": {
            "model": "test-model",
            "provider": "test-provider",
            "api_key": "sk-real-api-key-should-be-hidden",
            "temperature": 0.1,
        },
        "auth": {
            "enabled": True,
            "token": "secret-token-abc123",
            "secret": "my-secret-value",
            "username": "admin",
            "password": "super-secret-pw",
        },
        "app": {
            "name": "Test App",
            "version": "1.0.0",
            "debug": True,
        },
        "api": {
            "key": "api-key-sensitive",
            "endpoint": "https://api.example.com",
        },
    }
    # 模拟 tool_registry
    agent.tool_registry.tool_count = 5
    # 默认不初始化 feedback_collector
    agent.feedback_collector = None
    return agent


@pytest.fixture
def client_admin(mock_agent_admin):
    """创建 FastAPI 测试客户端，注入模拟的 AgentRuntime。

    通过直接设置 app.state.agent 来绕过依赖注入，
    避免启动真实的 Agent 运行时。
    """
    app = create_app()
    app.state.agent = mock_agent_admin
    return TestClient(app)


# ═══════════════════════════════════════════════════════════════════════
# 健康检查端点测试
# ═══════════════════════════════════════════════════════════════════════


class TestHealthEndpoint:
    """GET /admin/health 健康检查端点测试。"""

    def test_health_returns_200_and_status_ok(self, client_admin):
        """健康检查返回 200 状态码，且 status 字段为 "ok"。"""
        response = client_admin.get("/admin/health")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"

    def test_health_contains_model_provider_tools(self, client_admin):
        """响应包含 model、provider、tools 字段，值与模拟配置一致。"""
        response = client_admin.get("/admin/health")
        data = response.json()
        assert "model" in data
        assert "provider" in data
        assert "tools" in data
        assert data["model"] == "test-model"
        assert data["provider"] == "test-provider"

    def test_health_tools_is_int_type(self, client_admin):
        """tools 字段为整数类型，表示已注册的工具数量。"""
        response = client_admin.get("/admin/health")
        data = response.json()
        assert isinstance(data["tools"], int)
        assert data["tools"] == 5


# ═══════════════════════════════════════════════════════════════════════
# 配置端点测试
# ═══════════════════════════════════════════════════════════════════════


class TestConfigEndpoint:
    """GET /admin/config 配置端点测试。"""

    def test_config_returns_200(self, client_admin):
        """配置端点正常返回 200 状态码。"""
        response = client_admin.get("/admin/config")
        assert response.status_code == 200

    def test_config_api_key_redacted(self, client_admin):
        """敏感字段 api_key 的值被脱敏为 ***REDACTED***。

        验证 llm 节中的 api_key 字段已被替换。
        """
        response = client_admin.get("/admin/config")
        data = response.json()
        assert data["llm"]["api_key"] == "***REDACTED***"

    def test_config_key_field_redacted(self, client_admin):
        """敏感字段 key（api 节中的 key）被脱敏为 ***REDACTED***。"""
        response = client_admin.get("/admin/config")
        data = response.json()
        assert data["api"]["key"] == "***REDACTED***"

    def test_config_token_redacted(self, client_admin):
        """敏感字段 token 被脱敏为 ***REDACTED***。"""
        response = client_admin.get("/admin/config")
        data = response.json()
        assert data["auth"]["token"] == "***REDACTED***"

    def test_config_secret_redacted(self, client_admin):
        """敏感字段 secret 被脱敏为 ***REDACTED***。"""
        response = client_admin.get("/admin/config")
        data = response.json()
        assert data["auth"]["secret"] == "***REDACTED***"

    def test_config_password_redacted(self, client_admin):
        """敏感字段 password 被脱敏为 ***REDACTED***。"""
        response = client_admin.get("/admin/config")
        data = response.json()
        assert data["auth"]["password"] == "***REDACTED***"

    def test_config_nonsensitive_fields_unchanged(self, client_admin):
        """非敏感字段（username、debug、endpoint 等）保持原值不变。"""
        response = client_admin.get("/admin/config")
        data = response.json()
        # 非敏感字段值不被脱敏
        assert data["auth"]["username"] == "admin"
        assert data["app"]["debug"] is True
        assert data["api"]["endpoint"] == "https://api.example.com"

    def test_config_nonsensitive_model_unchanged(self, client_admin):
        """非敏感字段 model 保持原值不变。"""
        response = client_admin.get("/admin/config")
        data = response.json()
        assert data["llm"]["model"] == "test-model"
        assert data["llm"]["provider"] == "test-provider"
        assert data["llm"]["temperature"] == 0.1


# ═══════════════════════════════════════════════════════════════════════
# 偏好数据导出端点测试
# ═══════════════════════════════════════════════════════════════════════


class TestPreferencesExport:
    """POST /admin/preferences/export 偏好数据导出端点测试。"""

    def test_export_without_collector_returns_501(self, client_admin):
        """feedback_collector 未初始化时返回 501，提示 RLHF 功能被禁用。"""
        response = client_admin.post("/admin/preferences/export", json={
            "format": "jsonl",
            "output_dir": "data/",
        })
        assert response.status_code == 501
        assert "disabled" in response.json()["detail"].lower()

    def test_export_with_huggingface_format(self, client_admin, mock_agent_admin):
        """指定 format=huggingface 时返回导出结果（mock PreferenceDataset）。

        模拟 PreferenceDataset 的 export_all 方法，
        验证响应中包含 status=ok 和 files 字段。
        """
        # 启用 feedback_collector 并设置 store
        mock_collector = MagicMock()
        mock_collector.store = MagicMock()
        mock_agent_admin.feedback_collector = mock_collector

        with patch("src.api.routes.feedback.PreferenceDataset") as mock_dataset_class:
            mock_dataset = MagicMock()
            mock_dataset.export_all = AsyncMock(return_value=[
                "data/preferences_huggingface.jsonl"
            ])
            mock_dataset_class.return_value = mock_dataset

            response = client_admin.post("/admin/preferences/export", json={
                "format": "huggingface",
                "output_dir": "data/",
                "min_score_delta": 1.0,
                "limit": 100,
            })

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ok"
            assert "files" in data
            assert isinstance(data["files"], list)

    def test_export_with_all_format(self, client_admin, mock_agent_admin):
        """指定 format=all 时返回所有格式的导出结果（mock PreferenceDataset）。"""
        mock_collector = MagicMock()
        mock_collector.store = MagicMock()
        mock_agent_admin.feedback_collector = mock_collector

        with patch("src.api.routes.feedback.PreferenceDataset") as mock_dataset_class:
            mock_dataset = MagicMock()
            mock_dataset.export_all = AsyncMock(return_value=[
                "data/preferences_huggingface.jsonl",
                "data/preferences_openai.jsonl",
                "data/preferences.jsonl",
            ])
            mock_dataset_class.return_value = mock_dataset

            response = client_admin.post("/admin/preferences/export", json={
                "format": "all",
                "output_dir": "data/",
            })

            assert response.status_code == 200
            data = response.json()
            assert data["status"] == "ok"
            assert len(data["files"]) == 3

    def test_export_passes_parameters_correctly(self, client_admin, mock_agent_admin):
        """导出请求的参数被正确传递给 PreferenceDataset.export_all。

        验证 min_score_delta、limit、output_dir 参数传递正确。
        """
        mock_collector = MagicMock()
        mock_collector.store = MagicMock()
        mock_agent_admin.feedback_collector = mock_collector

        with patch("src.api.routes.feedback.PreferenceDataset") as mock_dataset_class:
            mock_dataset = MagicMock()
            mock_dataset.export_all = AsyncMock(return_value=["data/test.jsonl"])
            mock_dataset_class.return_value = mock_dataset

            client_admin.post("/admin/preferences/export", json={
                "format": "jsonl",
                "output_dir": "custom_output/",
                "min_score_delta": 2.5,
                "limit": 500,
            })

            mock_dataset.export_all.assert_called_once_with(
                output_dir="custom_output/",
                min_score_delta=2.5,
                limit=500,
            )