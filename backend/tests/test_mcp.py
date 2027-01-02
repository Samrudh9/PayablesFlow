import asyncio
import json

import httpx
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from tests.conftest import TEST_EMAIL, TEST_PASSWORD, TEST_TOKEN

MCP_TOOL_NAMES = {
    "create_vendor",
    "create_invoice",
    "list_vendors",
    "list_invoices",
    "update_invoice",
    "update_invoice_status",
    "get_payables_summary",
}
INITIALIZE_PAYLOAD = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-03-26",
        "capabilities": {},
        "clientInfo": {"name": "pytest", "version": "1.0"},
    },
}
MCP_PATHS = ["/mcp", "/mcp/"]


def _mcp_headers(token: str = TEST_TOKEN, session_id: str | None = None) -> dict[str, str]:
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "MCP-Protocol-Version": "2025-03-26",
    }
    if session_id is not None:
        headers["Mcp-Session-Id"] = session_id
    return headers


def _sse_messages(response: httpx.Response) -> list[dict]:
    messages = []
    for line in response.text.splitlines():
        if line.startswith("data:"):
            payload = line.partition(":")[2].strip()
            if payload:
                messages.append(json.loads(payload))
    return messages


def _parse_tool_result(result):
    assert not result.is_error, result.content
    if result.structured_content is not None:
        content = result.structured_content
        if set(content.keys()) == {"result"}:
            return content["result"]
        return content
    return json.loads(result.content[0].text)


async def _run_mcp_url(url: str, token: str):
    async with create_mcp_http_client(headers={"Authorization": f"Bearer {token}"}) as http_client:
        async with streamable_http_client(url, http_client=http_client) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                return [tool.name for tool in tools.tools]


@pytest.mark.parametrize("path", MCP_PATHS)
def test_mcp_endpoint_rejects_wrong_token_over_http(live_server, path):
    with pytest.raises(Exception):
        asyncio.run(_run_mcp_url(f"{live_server}{path}", "wrong-token"))


@pytest.mark.parametrize("path", MCP_PATHS)
def test_mcp_official_client_initialize_and_tools_list(live_server, path):
    tools = asyncio.run(_run_mcp_url(f"{live_server}{path}", TEST_TOKEN))
    assert set(tools) == MCP_TOOL_NAMES


@pytest.mark.parametrize("path", MCP_PATHS)
def test_mcp_initialize_does_not_redirect(live_server, path):
    with httpx.Client(base_url=live_server, follow_redirects=False) as client:
        response = client.post(path, headers=_mcp_headers(), json=INITIALIZE_PAYLOAD)

    assert response.status_code == 200, response.text
    assert response.headers.get("location") is None
    assert response.headers.get("mcp-session-id")
    assert response.headers.get("content-type", "").startswith("text/event-stream")
    result = next(
        message["result"] for message in _sse_messages(response) if message.get("id") == 1
    )
    assert result["serverInfo"]["name"] == "PayablesFlow"


@pytest.mark.parametrize("path", MCP_PATHS)
def test_mcp_unauthenticated_requests_do_not_redirect(live_server, path):
    with httpx.Client(base_url=live_server, follow_redirects=False) as client:
        for method in ["POST", "GET", "DELETE"]:
            response = client.request(
                method,
                path,
                headers={"Accept": "application/json, text/event-stream"},
            )
            assert response.status_code == 401, (method, response.status_code, response.text)
            assert response.headers.get("www-authenticate") == "Bearer"
            assert response.headers.get("location") is None


@pytest.mark.parametrize("path", MCP_PATHS)
def test_mcp_session_get_post_delete_without_redirect(live_server, path):
    with httpx.Client(base_url=live_server, follow_redirects=False, timeout=10) as client:
        initialize = client.post(path, headers=_mcp_headers(), json=INITIALIZE_PAYLOAD)
        assert initialize.status_code == 200, initialize.text
        assert initialize.headers.get("location") is None
        session_id = initialize.headers.get("mcp-session-id")
        assert session_id

        session_headers = _mcp_headers(session_id=session_id)
        notification = client.post(
            path,
            headers=session_headers,
            json={"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        assert notification.status_code == 202, notification.text
        assert notification.headers.get("location") is None

        get_headers = {**session_headers, "Accept": "text/event-stream"}
        with client.stream("GET", path, headers=get_headers) as stream:
            assert stream.status_code == 200, stream.read().decode()
            assert stream.headers.get("location") is None
            assert stream.headers.get("content-type", "").startswith("text/event-stream")
            assert stream.headers.get("mcp-session-id") == session_id

        tools = client.post(
            path,
            headers=session_headers,
            json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        )
        assert tools.status_code == 200, tools.text
        assert tools.headers.get("location") is None
        result = next(
            message["result"] for message in _sse_messages(tools) if message.get("id") == 2
        )
        assert {tool["name"] for tool in result["tools"]} == MCP_TOOL_NAMES

        delete = client.delete(path, headers=session_headers)
        assert delete.status_code == 200, delete.text
        assert delete.headers.get("location") is None

        after_delete = client.post(
            path,
            headers=session_headers,
            json={"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
        )
        assert after_delete.status_code == 404, after_delete.text


@pytest.mark.parametrize("path", MCP_PATHS)
def test_mcp_tools_modify_same_database_as_rest(live_server, path):
    url = f"{live_server}{path}"

    async def scenario():
        async with create_mcp_http_client(
            headers={"Authorization": f"Bearer {TEST_TOKEN}"}
        ) as http_client:
            async with streamable_http_client(url, http_client=http_client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()

                    tools = await session.list_tools()
                    names = {tool.name for tool in tools.tools}
                    assert names == {
                        "create_vendor",
                        "create_invoice",
                        "list_vendors",
                        "list_invoices",
                        "update_invoice",
                        "update_invoice_status",
                        "get_payables_summary",
                    }

                    vendor = _parse_tool_result(
                        await session.call_tool("create_vendor", {"name": "MCP Vendor"})
                    )
                    assert vendor["id"] > 0

                    invoice = _parse_tool_result(
                        await session.call_tool(
                            "create_invoice",
                            {
                                "vendor_id": vendor["id"],
                                "invoice_number": "MCP-INV-1",
                                "amount": "1234.56",
                                "issue_date": "2026-01-01",
                                "due_date": "2026-01-31",
                            },
                        )
                    )
                    assert invoice["amount"] == "1234.56"
                    assert invoice["status"] == "draft"

                    pending = _parse_tool_result(
                        await session.call_tool(
                            "update_invoice_status",
                            {"invoice_id": invoice["id"], "status": "pending_approval"},
                        )
                    )
                    assert pending["status"] == "pending_approval"

                    edit_after_submit = await session.call_tool(
                        "update_invoice", {"invoice_id": invoice["id"], "amount": "1.00"}
                    )
                    assert edit_after_submit.is_error

                    forbidden = await session.call_tool(
                        "update_invoice_status",
                        {"invoice_id": invoice["id"], "status": "paid"},
                    )
                    assert forbidden.is_error

                    approved = _parse_tool_result(
                        await session.call_tool(
                            "update_invoice_status",
                            {"invoice_id": invoice["id"], "status": "approved"},
                        )
                    )
                    assert approved["status"] == "approved"

                    listed = _parse_tool_result(
                        await session.call_tool("list_invoices", {"vendor_id": vendor["id"]})
                    )
                    assert [inv["id"] for inv in listed] == [invoice["id"]]

                    vendors = _parse_tool_result(await session.call_tool("list_vendors", {}))
                    assert [v["id"] for v in vendors] == [vendor["id"]]

                    summary = _parse_tool_result(
                        await session.call_tool("get_payables_summary", {})
                    )
                    assert summary["total_payable_amount"] == "1234.56"

                    # Draft invoice edit via MCP succeeds
                    draft = _parse_tool_result(
                        await session.call_tool(
                            "create_invoice",
                            {
                                "vendor_id": vendor["id"],
                                "invoice_number": "MCP-INV-2",
                                "amount": "100.00",
                                "issue_date": "2026-01-01",
                                "due_date": "2026-01-31",
                            },
                        )
                    )
                    edited = _parse_tool_result(
                        await session.call_tool(
                            "update_invoice",
                            {"invoice_id": draft["id"], "amount": "200.25"},
                        )
                    )
                    assert edited["amount"] == "200.25"

                    return invoice["id"], draft["id"]

    invoice_id, draft_id = asyncio.run(scenario())

    # Same records must be visible through REST on the same running server
    rest = httpx.Client(base_url=live_server)
    login = rest.post("/api/auth/login", json={"email": TEST_EMAIL, "password": TEST_PASSWORD})
    assert login.status_code == 200, login.text
    invoices = rest.get("/api/invoices").json()
    by_id = {inv["id"]: inv for inv in invoices}
    assert by_id[invoice_id]["invoice_number"] == "MCP-INV-1"
    assert by_id[invoice_id]["amount"] == "1234.56"
    assert by_id[invoice_id]["status"] == "approved"
    assert by_id[draft_id]["amount"] == "200.25"

    vendors = rest.get("/api/vendors").json()
    assert any(v["name"] == "MCP Vendor" for v in vendors)

    # REST write is visible to MCP
    rest_vendor = rest.post("/api/vendors", json={"name": "REST Vendor"}).json()

    async def verify_rest_vendor():
        async with create_mcp_http_client(
            headers={"Authorization": f"Bearer {TEST_TOKEN}"}
        ) as http_client:
            async with streamable_http_client(url, http_client=http_client) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    vendors = _parse_tool_result(await session.call_tool("list_vendors", {}))
                    assert any(v["id"] == rest_vendor["id"] for v in vendors)

    asyncio.run(verify_rest_vendor())
    rest.close()


def test_mcp_token_is_scoped_to_demo_workspace(live_server):
    url = f"{live_server}/mcp"
    rest = httpx.Client(base_url=live_server)
    try:
        registered = rest.post(
            "/api/auth/register",
            json={
                "full_name": "MCP Isolation User",
                "email": "mcp-isolation@example.com",
                "business_name": "Isolated Co",
                "password": "StrongPass123",
            },
        )
        assert registered.status_code == 201, registered.text
        user_vendor = rest.post("/api/vendors", json={"name": "User Workspace Vendor"})
        assert user_vendor.status_code == 201
        user_vendor_id = user_vendor.json()["id"]

        async def scenario():
            async with create_mcp_http_client(
                headers={"Authorization": f"Bearer {TEST_TOKEN}"}
            ) as http_client:
                async with streamable_http_client(url, http_client=http_client) as (read, write):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        vendors = _parse_tool_result(
                            await session.call_tool("list_vendors", {})
                        )
                        assert all(v["name"] != "User Workspace Vendor" for v in vendors)

                        created = _parse_tool_result(
                            await session.call_tool(
                                "create_vendor", {"name": "Demo MCP Vendor"}
                            )
                        )
                        return created["id"]

        mcp_vendor_id = asyncio.run(scenario())
        assert mcp_vendor_id != user_vendor_id

        user_vendors = rest.get("/api/vendors").json()
        assert [v["id"] for v in user_vendors] == [user_vendor_id]
        assert all(v["name"] != "Demo MCP Vendor" for v in user_vendors)

        # Demo REST login sees the MCP-created record and not the user's record.
        rest.post("/api/auth/logout")
        login = rest.post(
            "/api/auth/login",
            json={"email": TEST_EMAIL, "password": TEST_PASSWORD},
        )
        assert login.status_code == 200, login.text
        demo_vendors = rest.get("/api/vendors").json()
        assert any(v["id"] == mcp_vendor_id for v in demo_vendors)
        assert all(v["id"] != user_vendor_id for v in demo_vendors)
    finally:
        rest.close()
