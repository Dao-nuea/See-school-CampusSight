import asyncio
import json

from sqlmodel import Session, select

from app.config import get_settings
from app.db import engine
from app.models import ImageAsset
from app.seed import seed_all
from app.services.agent import stream_agent_response
from app.services.rag import search_knowledge
from app.services.storage import get_stored_image_path
from app.services.tools import execute_tool


class FakeRouteLLM:
    """A deterministic two-stage fake: plan a route call, then stream an answer."""

    def __init__(self):
        self.plan_rounds = 0
        self.final_messages = []

    async def plan(self, messages, tools):
        self.plan_rounds += 1
        if self.plan_rounds == 1:
            return {
                "role": "assistant",
                "content": "",
                "tool_calls": [
                    {
                        "id": "call_route_1",
                        "type": "function",
                        "function": {
                            "name": "get_accessible_route",
                            "arguments": json.dumps(
                                {"origin": "图书馆", "destination": "教学楼"},
                                ensure_ascii=False,
                            ),
                        },
                    }
                ],
            }
        return {"role": "assistant", "content": ""}

    async def stream_answer(self, messages):
        self.final_messages = messages
        for part in ["从图书馆正门出来右转，", "沿主路向东约 200 米，", "教学楼 A 座一层有无障碍入口。"]:
            yield part


def test_rag_and_tool_checks(client):
    seed_all()
    with Session(engine) as db:
        hits = search_knowledge(db, "图书馆 无障碍入口", k=3)
        assert hits
        assert any("图书馆" in hit["title"] or "图书馆" in hit["content"] for hit in hits)
        assert all(hit["source"] == "无障碍中心 FAQ" for hit in hits)

        missing = search_knowledge(db, "火星交通管制规定", k=3)
        assert missing == []

        route = asyncio.run(
            execute_tool(
                "get_accessible_route",
                {"origin": "图书馆", "destination": "教学楼"},
                db,
                get_settings(),
            )
        )
        assert route["ok"] is True and route["found"] is True
        assert len(route["steps"]) == 3
        assert "非实时导航" in route["note"]

        unknown = asyncio.run(execute_tool("not_allowed", {}, db, get_settings()))
        assert unknown["ok"] is False
        assert unknown["error"] == "unknown_tool"


def test_chat_sse_with_fake_tool_call(client, monkeypatch):
    seed_all()
    from app.services import agent as agent_module

    fake = FakeRouteLLM()
    monkeypatch.setattr(agent_module, "get_llm_client", lambda _settings: fake)

    session = client.post("/api/sessions", json={}).json()
    session_id = session["id"]

    with client.stream(
        "POST",
        "/api/chat",
        json={"session_id": session_id, "text": "从图书馆到教学楼怎么走？", "input_mode": "voice"},
    ) as response:
        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        body = "".join(response.iter_text())

    assert "event: tool_call" in body
    assert "get_accessible_route" in body
    assert "event: tool_result" in body
    assert "event: delta" in body
    assert "event: done" in body

    # The final answer stage must see the server-provided tool result, not just
    # the question. In the two-model pipeline tool output is in the system context.
    system_text = "\n".join(
        str(m.get("content", "")) for m in fake.final_messages if m.get("role") == "system"
    )
    assert "本轮工具结果" in system_text
    assert "找到从图书馆到教学楼的路线" in system_text

    detail = client.get(f"/api/sessions/{session_id}").json()
    assert len(detail["messages"]) == 2
    user_message, assistant_message = detail["messages"]
    assert user_message["role"] == "user"
    assert user_message["input_mode"] == "voice"
    assert assistant_message["role"] == "assistant"
    assert "教学楼" in assistant_message["content"]
    assert assistant_message["tool_trace"]
    assert assistant_message["tool_trace"][0]["name"] == "get_accessible_route"
    assert detail["title"] != "新对话"


def test_chat_with_image_and_session_delete_cascades(client, monkeypatch):
    seed_all()
    from app.services import agent as agent_module

    class ImageFakeLLM:
        async def plan(self, messages, tools):
            return {"role": "assistant", "content": ""}

        async def stream_answer(self, messages):
            # Assert the current user message contains an image data URI.
            current = messages[-1]["content"]
            assert isinstance(current, list)
            assert any(part.get("type") == "image_url" for part in current)
            yield "这是一张测试图片。"

    monkeypatch.setattr(agent_module, "get_llm_client", lambda _settings: ImageFakeLLM())
    session = client.post("/api/sessions", json={}).json()

    # Generate a valid JPEG in memory for the upload.
    from io import BytesIO
    from PIL import Image
    buf = BytesIO()
    Image.new("RGB", (32, 32), (10, 20, 30)).save(buf, format="JPEG")
    asset = client.post(
        "/api/images",
        files={"file": ("pic.jpg", buf.getvalue(), "image/jpeg")},
    )
    assert asset.status_code == 201
    image_id = asset.json()["id"]

    with client.stream(
        "POST",
        "/api/chat",
        json={"session_id": session["id"], "text": "请描述这张图片。", "image_id": image_id},
    ) as response:
        body = "".join(response.iter_text())
        assert response.status_code == 200
    assert "event: done" in body
    assert "这是一张测试图片" in body

    detail = client.get(f"/api/sessions/{session['id']}").json()
    assert detail["messages"][0]["image_url"] == f"/api/images/{image_id}"

    deleted = client.delete(f"/api/sessions/{session['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/images/{image_id}").status_code == 404
    with Session(engine) as db:
        assert db.get(ImageAsset, image_id) is None
        assert get_stored_image_path(get_settings().upload_dir, "missing.jpg").exists() is False


def test_stream_agent_directly_yields_events_saved_only_on_done(client, monkeypatch):
    seed_all()
    from app.services import agent as agent_module

    fake = FakeRouteLLM()
    monkeypatch.setattr(agent_module, "get_llm_client", lambda _settings: fake)

    session = client.post("/api/sessions", json={}).json()
    # Persist a user message exactly as the router does, then consume the generator.
    from app.models import Message
    with Session(engine) as db:
        user_message = Message(
            session_id=session["id"], role="user", content="从图书馆到教学楼怎么走？", input_mode="text"
        )
        db.add(user_message)
        db.commit()
        db.refresh(user_message)
        events = []
        async def consume():
            async for event, data in stream_agent_response(
                db, get_settings(), session["id"], user_message.id, user_message.content, None
            ):
                events.append((event, data))
        asyncio.run(consume())
        assert [e for e, _ in events][0] == "status"
        assert [e for e, _ in events][-1] == "done"
        assistant = db.exec(
            select(Message).where(Message.session_id == session["id"], Message.role == "assistant")
        ).first()
        assert assistant is not None
        assert "教学楼" in assistant.content
