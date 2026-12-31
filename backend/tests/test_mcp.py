import asyncio
import json

import httpx
import pytest
from mcp.client.session import ClientSession
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from tests.conftest import TEST_EMAIL, TEST_PASSWORD, TEST_TOKEN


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


def test_mcp_endpoint_rejects_wrong_token_over_http(live_server):
    with pytest.raises(Exception):
        asyncio.run(_run_mcp_url(f"{live_server}/mcp/", "wrong-token"))


def test_mcp_tools_modify_same_database_as_rest(live_server):
    url = f"{live_server}/mcp/"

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
