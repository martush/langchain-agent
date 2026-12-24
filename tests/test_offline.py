"""Offline checks for the MCP example: date filtering and tool assignment.

No model is called. The MCP server is started locally over stdio, and
create_agent is replaced with a stub that records which tools each agent gets.

Run from the repository root:  python -m unittest discover -s tests -v
"""

import asyncio
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# ChatOpenAI needs a key to be constructed; this placeholder is never sent anywhere.
os.environ.setdefault("OPENAI_API_KEY", "offline-test-placeholder")

from mock_data.transactions import query_transactions  # noqa: E402
import agents_mcp  # noqa: E402


class DateFilteringTest(unittest.TestCase):
    def test_may_2026_for_acc_001(self):
        rows = query_transactions("ACC-001", "2026-05-01", "2026-05-31")
        self.assertEqual(
            [r["merchant"] for r in rows],
            ["Spotify", "Tesco", "Salary - Tradu", "Shell", "Amazon"],
        )

    def test_bounds_are_inclusive(self):
        rows = query_transactions("ACC-001", "2026-05-02", "2026-05-21")
        self.assertEqual([r["date"] for r in rows][0], "2026-05-02")
        self.assertEqual([r["date"] for r in rows][-1], "2026-05-21")

    def test_open_bounds_and_account_isolation(self):
        self.assertEqual(len(query_transactions("ACC-001")), 7)
        self.assertEqual(len(query_transactions("ACC-002", start_date="2026-06-01")), 1)
        self.assertEqual(query_transactions("ACC-999"), [])


class McpToolAssignmentTest(unittest.TestCase):
    def test_each_agent_gets_only_its_tools(self):
        recorded = []

        def fake_create_agent(model, tools, system_prompt):
            recorded.append(sorted(t.name for t in tools))
            return object()

        async def run():
            with mock.patch.object(agents_mcp, "create_agent", fake_create_agent):
                await agents_mcp.build_agents()
            tools = await agents_mcp._mcp_client.get_tools()
            by_name = {t.name: t for t in tools}
            output = await by_name["get_transaction_history"].ainvoke(
                {"account": "ACC-001", "start_date": "2026-05-01", "end_date": "2026-05-31"}
            )
            return sorted(by_name), output

        server_tools, output = asyncio.run(run())

        self.assertEqual(
            server_tools, ["get_transaction_history", "lookup_fx_rate", "search_documents"]
        )
        docs_tools, utility_tools = recorded
        self.assertEqual(docs_tools, ["search_documents"])
        self.assertEqual(utility_tools, ["get_transaction_history", "lookup_fx_rate"])

        text = output if isinstance(output, str) else str(output)
        self.assertIn("Account ACC-001", text)
        self.assertIn("Amazon", text)
        self.assertNotIn("2026-06-01", text)


if __name__ == "__main__":
    unittest.main()
