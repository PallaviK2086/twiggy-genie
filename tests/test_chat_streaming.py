import json


def test_chat_stream_reports_actual_tools_and_complete_reply(client):
    token = client.post("/api/eval/token", json={
        "city": "Mumbai", "diet": "nonveg", "allergens": [], "budget": 500,
    })
    token.raise_for_status()
    response = client.post("/api/chat", headers={"Authorization": "Bearer " + token.json()["token"]},
                           json={"message": "Recommend spicy chicken", "stream": True})
    response.raise_for_status()
    events = [json.loads(block[6:]) for block in response.text.split("\n\n") if block.startswith("data: ")]
    assert events[-1]["type"] == "done"
    payload = events[-1]["payload"]
    tools = [event["tool_call"] for event in events if event["type"] == "tool_call"]
    assert tools and tools == payload["tool_calls"]
    assert "".join(event["content"] for event in events if event["type"] == "delta") == payload["reply"]
    assert payload["recommendations"] and not payload["cart"]["items"]
