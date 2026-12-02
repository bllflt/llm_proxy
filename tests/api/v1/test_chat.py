"""Tests for chat endpoints."""

from datetime import timedelta
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.auth.jwt import create_access_token
from app.main import create_app


class MockMCPClient:
    """Mock MCP client for testing."""

    def __init__(self):
        self.session = []


@pytest.fixture
def client_with_config() -> TestClient:
    """FastAPI test client with MCP configured."""
    mock_mcp = MockMCPClient()
    test_app = create_app()
    with TestClient(test_app) as test_client:
        yield test_client


@pytest.fixture
def access_token_1() -> str:
    """Create a valid JWT token for user 1."""
    data = {"sub": "test_user_1"}
    token = create_access_token(
        data=data,
        expires_delta=timedelta(minutes=30),
    )
    return token


@pytest.fixture
def access_token_2() -> str:
    """Create a valid JWT token for user 2."""
    data = {"sub": "test_user_2"}
    token = create_access_token(
        data=data,
        expires_delta=timedelta(minutes=30),
    )
    return token


@pytest.fixture
def auth_headers_1(access_token_1: str) -> dict[str, str]:
    """HTTP headers with user 1's JWT Bearer token."""
    return {"Authorization": f"Bearer {access_token_1}"}


@pytest.fixture
def auth_headers_2(access_token_2: str) -> dict[str, str]:
    """HTTP headers with user 2's JWT Bearer token."""
    return {"Authorization": f"Bearer {access_token_2}"}


# ============================================================================
# Tests for POST /chat/message endpoint
# ============================================================================


def test_send_message_authenticated(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test sending a chat message with valid authentication."""
    with patch("app.services.chat_service.send_message") as mock_send:
        mock_send.return_value = "This is an assistant response."

        response = client_with_config.post(
            "/api/v1/chat/message",
            json={
                "content": "Hello, assistant!",
                "story_uuid": "test_story_1",
                "user_id": "test_user_1",
                "permitted_stories": ["test_story_1"],
            },
            headers=auth_headers_1,
        )

        assert response.status_code == 200
        data = response.json()
        assert "assistant" in data
        assert data["assistant"] == "This is an assistant response."
        mock_send.assert_called_once()


def test_send_message_unauthorized(client_with_config: TestClient) -> None:
    """Test sending message without authentication."""
    response = client_with_config.post(
        "/api/v1/chat/message",
        json={
            "content": "Hello!",
            "story_uuid": "test_story_1",
            "user_id": "test_user_1",
            "permitted_stories": ["test_story_1"],
        },
    )
    assert response.status_code == 401


def test_send_message_invalid_token(client_with_config: TestClient) -> None:
    """Test sending message with invalid token."""
    response = client_with_config.post(
        "/api/v1/chat/message",
        json={
            "content": "Hello!",
            "story_uuid": "test_story_1",
            "user_id": "test_user_1",
            "permitted_stories": ["test_story_1"],
        },
        headers={"Authorization": "Bearer invalid_token"},
    )
    assert response.status_code == 401


def test_send_message_empty_content(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test sending a message with empty content."""
    response = client_with_config.post(
        "/api/v1/chat/message",
        json={
            "content": "",
            "story_uuid": "test_story_1",
            "user_id": "test_user_1",
            "permitted_stories": ["test_story_1"],
        },
        headers=auth_headers_1,
    )
    assert response.status_code == 422  # Validation error


def test_send_message_missing_content(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test sending a message without content field."""
    response = client_with_config.post(
        "/api/v1/chat/message",
        json={
            "story_uuid": "test_story_1",
            "user_id": "test_user_1",
            "permitted_stories": ["test_story_1"],
        },
        headers=auth_headers_1,
    )
    assert response.status_code == 422


def test_send_message_service_error(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test handling service errors."""
    with patch("app.services.chat_service.send_message") as mock_send:
        mock_send.side_effect = RuntimeError("Gemini API error")

        response = client_with_config.post(
            "/api/v1/chat/message",
            json={
                "content": "Hello!",
                "story_uuid": "test_story_1",
                "user_id": "test_user_1",
                "permitted_stories": ["test_story_1"],
            },
            headers=auth_headers_1,
        )

        assert response.status_code == 500


# ============================================================================
# Tests for GET /chat/history endpoint
# ============================================================================


def test_get_empty_history(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test retrieving empty chat history."""
    with patch("app.services.chat_service.get_history") as mock_get:
        mock_get.return_value = []

        response = client_with_config.post(
            "/api/v1/chat/get_history/test_user_1",
            headers=auth_headers_1,
        )

        assert response.status_code == 200
        data = response.json()
        assert data == []
        mock_get.assert_called_once_with("test_user_1")


def test_get_chat_history(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test retrieving chat history."""

    mock_history = [
        {"parts": [{"text": "Hello!"}]},
        {"parts": [{"text": "Hi there!"}]},
        {"parts": [{"text": "How are you?"}]},
        {"parts": [{"text": "I'm doing great!"}]},
    ]

    with patch("app.services.chat_service.get_history") as mock_get:
        mock_get.return_value = mock_history

        response = client_with_config.post(
            "/api/v1/chat/get_history/test_user_1",
            headers=auth_headers_1,
        )

        assert response.status_code == 200
        assert response.json() == ["Hello!", "Hi there!", "How are you?", "I'm doing great!"]
        mock_get.assert_called_once_with("test_user_1")


def test_get_history_unauthorized(client_with_config: TestClient) -> None:
    """Test retrieving history without authentication."""
    response = client_with_config.post("/api/v1/chat/get_history/test_user_1")
    assert response.status_code == 401


def test_get_history_service_error(
    client_with_config: TestClient,
    auth_headers_1: dict[str, str],
) -> None:
    """Test handling service errors for history retrieval."""
    with patch("app.services.chat_service.get_history") as mock_get:
        mock_get.side_effect = RuntimeError("Redis error")

        response = client_with_config.post(
            "/api/v1/chat/get_history/test_user_1",
            headers=auth_headers_1,
        )

        assert response.status_code == 500
