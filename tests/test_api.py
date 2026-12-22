import io
import json

from PIL import Image


def make_jpeg(size=(64, 64), color=(210, 230, 250)) -> bytes:
    image = Image.new("RGB", size, color)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


def create_session(client, title=None):
    payload = {} if title is None else {"title": title}
    response = client.post("/api/sessions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def upload_image(client, name="test.jpg"):
    response = client.post(
        "/api/images",
        files={"file": (name, make_jpeg(), "image/jpeg")},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["version"] == "0.2"


def test_session_crud_and_persistence(client):
    created = create_session(client)
    session_id = created["id"]
    assert created["title"] == "新对话"

    response = client.post("/api/sessions", json={"title": "图书馆问题"})
    assert response.status_code == 201
    other_id = response.json()["id"]

    listed = client.get("/api/sessions").json()
    assert {item["id"] for item in listed} == {session_id, other_id}

    renamed = client.patch(f"/api/sessions/{session_id}", json={"title": "周末出行"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "周末出行"

    detail = client.get(f"/api/sessions/{session_id}")
    assert detail.status_code == 200
    assert detail.json()["messages"] == []

    deleted = client.delete(f"/api/sessions/{session_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/sessions/{session_id}").status_code == 404
    assert all(item["id"] != session_id for item in client.get("/api/sessions").json())


def test_image_upload_validation_and_retrieval(client):
    asset = upload_image(client, "menu.jpg")
    assert asset["mime_type"] == "image/jpeg"
    assert asset["width"] == 64 and asset["height"] == 64
    assert asset["url"] == f"/api/images/{asset['id']}"

    fetched = client.get(asset["url"])
    assert fetched.status_code == 200
    assert fetched.headers["content-type"].startswith("image/jpeg")
    with Image.open(io.BytesIO(fetched.content)) as im:
        assert im.format == "JPEG"
        assert im.size == (64, 64)

    invalid = client.post(
        "/api/images",
        files={"file": ("fake.jpg", b"this is not an image", "image/jpeg")},
    )
    assert invalid.status_code == 415
    assert invalid.json()["detail"]["code"] == "UNSUPPORTED_MEDIA_TYPE"


def test_unknown_session_and_validation_errors(client):
    response = client.post("/api/chat", json={"session_id": 99999, "text": "你好"})
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "SESSION_NOT_FOUND"

    created = create_session(client)
    response = client.post(
        "/api/chat",
        json={"session_id": created["id"], "text": "   "},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "VALIDATION_ERROR"
