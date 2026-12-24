# langchain_agent

A small LangGraph prototype of a banking assistant built from a supervisor and two specialist agents. The supervisor splits a question into parts, sends each part to the right specialist and combines their answers. The specialists get their tools from a local MCP server. All data is mock data that ships with the repository.

I built it to learn supervisor/sub-agent routing in LangGraph and to check that the routing still works when the tools are served over MCP instead of imported in-process.

## Quick start

Requires Python 3.11 or later (the pinned `rpds-py` needs it) and an OpenAI API key. The model is `gpt-5-mini` through `langchain-openai`.

```bash
git clone https://github.com/martush/langchain-agent.git
cd langchain-agent
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

Set `OPENAI_API_KEY`, either in your shell or in a `.env` file in the repository root (`.env` is git-ignored). Then run the MCP example from the repository root:

```bash
python supervisor_mcp.py
```

You don't need to start the MCP server yourself. [`agents_mcp.py`](agents_mcp.py) starts [`mcp_server.py`](mcp_server.py) as a subprocess over stdio, using the same Python interpreter.

TLS certificates are verified by default. If you're behind a proxy that uses its own certificate authority, set `SSL_CERT_FILE` to the path of your CA bundle (httpx reads it). Don't turn verification off.

## Example: one question, two specialists

[`supervisor_mcp.py`](supervisor_mcp.py) is the recommended entry point. It asks:

> Show me transactions for ACC-001 between 2026-05-01 and 2026-05-31, and tell me the refund policy on subscriptions.

The trace below is **illustrative**. It's adapted from the run I recorded at the bottom of [`supervisor_multi_routing.py`](supervisor_multi_routing.py), and the model's wording will vary between runs. I didn't call the model while writing this README. The tool outputs are deterministic and come from the mock data.

**1. The supervisor makes a structured plan.** [`supervisor()`](supervisor_mcp.py#L44) calls the model with `with_structured_output(Plan)`. Each sub-task's `specialist` field is a `Literal["docs", "utility"]`, so the plan can't name anything else. The prompt asks for a faithful restatement of each part, because earlier versions invented extra requirements.

```text
[supervisor] planned 2 sub-task(s):
    -> utility: 'Show me transactions for ACC-001 between 2026-05-01 and 2026-05-31'
    -> docs: 'Tell me the refund policy on subscriptions'
```

**2. Each part goes to one specialist.** [`route_decision()`](supervisor_mcp.py#L62) reads `next_index` and sends the next sub-task to its specialist. A specialist sees only its own sub-task, not the full question. Each specialist hands control back to the supervisor, and once every sub-task is done the graph moves on to `synthesize`.

The utility agent calls `get_transaction_history(account="ACC-001", start_date="2026-05-01", end_date="2026-05-31")`, which returns:

```text
Account ACC-001 — transactions (2026-05-01 to 2026-05-31):
2026-05-02  Spotify              -9.99  subscriptions (posted)
2026-05-04  Tesco               -54.20  groceries     (posted)
2026-05-09  Salary - Tradu     3200.00  income        (posted)
2026-05-15  Shell               -71.45  transport     (posted)
2026-05-21  Amazon             -129.99  shopping      (posted)
```

The docs agent calls `search_documents`, which returns [`refund_policy.md`](mock_data/docs/refund_policy.md). The relevant line is: *"Subscription charges are refundable only within 14 days of the billing date."*

**3. The results are combined.** [`synthesize()`](supervisor_mcp.py#L82) gives the model the original question plus the gathered `[utility]` and `[docs]` results, and tells it not to add facts they don't support. The final answer lists the five May transactions and the subscription refund rules: refunds within 14 days of billing, issued to the original payment method and processed within 5 business days of approval.

## Which agent can use which tool

| Agent | MCP tools | What they do |
|---|---|---|
| `docs` | `search_documents` | Keyword search over the three Markdown files in [`mock_data/docs/`](mock_data/docs) |
| `utility` | `get_transaction_history`, `lookup_fx_rate` | Mock transactions and a fixed table of exchange rates |

The MCP server exposes all three tools to any client. The restriction lives on the client side, in [`build_agents()`](agents_mcp.py#L42): it loads every tool from the server, picks them out by name (lines 52–53) and passes each agent only its own list through `create_agent`. The server itself enforces nothing.

**Trade-off of fixed tool sets.** Each specialist's prompt stays short and focused, and an agent can't reach data outside its area. The cost is that routing has to be right first time. If the planner sends a transactions question to `docs`, that agent has no way to fetch transactions; all it can do is say it doesn't know. A question that needs both kinds of data in one step, such as "is my Spotify charge from 2 May still refundable?", also has to be split by the planner, because neither specialist sees the other's result.

## Data and limits

Everything here is mock data. There's no database, authentication or real banking API.

- **Transactions:** [`mock_data/transactions.py`](mock_data/transactions.py) holds a Python list of 12 transactions for `ACC-001` and `ACC-002`. [`query_transactions()`](mock_data/transactions.py#L36) keeps the rows whose `account` matches exactly. Then [`in_range()`](mock_data/transactions.py#L24) parses the ISO dates and keeps the rows within the bounds, inclusive at both ends; an empty bound is left open. An invalid date string raises an error instead of returning an empty result.
- **Exchange rates:** `lookup_fx_rate` reads a hard-coded table in [`mcp_server.py`](mcp_server.py) and inverts a pair if only the reverse is listed. The rates aren't live.
- **Policy search:** `search_documents` counts how many query words of three or more letters appear anywhere in each file, then returns the top two files. It's a substring match, so common words count too: "Tell me the refund policy on subscriptions" returns `fees.md` as well as `refund_policy.md`, because both contain "the".
- **Answers:** the planner, the specialists and the synthesis step are all LLM calls, so wording and occasionally routing vary from run to run.

This is a learning prototype. It makes no claims about access control, security or regulatory compliance.

## Other entry points

The repository keeps the earlier steps so you can compare them. All of them use the same OpenAI model and `OPENAI_API_KEY`.

| File | What it shows |
|---|---|
| [`supervisor_mcp.py`](supervisor_mcp.py) | **Recommended.** Plan, then multi-routing, with tools served over MCP |
| [`supervisor_multi_routing.py`](supervisor_multi_routing.py) | The same graph with in-process tools from [`tools.py`](tools.py); includes notes on earlier supervisor versions |
| [`supervisor_single_routing.py`](supervisor_single_routing.py), [`supervisor.py`](supervisor.py) | The supervisor picks one specialist per question, so cross-domain questions lose a part (the two files are near-identical) |
| [`agents.py`](agents.py) | The two specialists on their own, with in-process tools |
| [`main.py`](main.py) | First single-agent test (obsolete) |

## Offline checks

[`tests/test_offline.py`](tests/test_offline.py) runs without a model or network access. It checks the date filtering on the mock transactions. It also starts the local MCP server and confirms that `build_agents()` gives `docs` only `search_documents` and `utility` only `get_transaction_history` and `lookup_fx_rate`.

```bash
python -m unittest discover -s tests -v
```

## Licence

MIT. See [LICENSE](LICENSE).
