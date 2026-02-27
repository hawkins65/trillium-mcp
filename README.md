# Trillium MCP Server

MCP (Model Context Protocol) server for Solana validator analytics from [Trillium](https://trillium.so). Lets AI agents (Claude Desktop, Claude Code, ChatGPT, Cursor, Codex, Windsurf, and custom agents) query validator data directly.

## Requirements

- Python 3.10+
- `mcp[cli]` and `httpx` packages

```bash
pip install "mcp[cli]" httpx
```

## Quick Start

```bash
# Run in stdio mode (for Claude Desktop, Claude Code, Cursor)
python trillium_mcp_server.py

# Run as HTTP server (for remote/hosted access)
python trillium_mcp_server.py --transport streamable-http --port 8081

# Test interactively with MCP Inspector
mcp dev trillium_mcp_server.py
```

## Configuration

| Environment Variable | Default | Description |
|---------------------|---------|-------------|
| `TRILLIUM_API_URL` | `https://api.trillium.so` | Base URL for the Trillium API |
| `TRILLIUM_CACHE_TTL` | `300` | Cache TTL in seconds (5 min default) |

## Tools

| Tool | Description |
|------|-------------|
| `get_validator` | Look up a single validator by name, identity pubkey, or vote account |
| `search_validators` | Filter, sort, and rank validators (leaderboards, rankings, filtered queries) |
| `get_epoch_summary` | Network-wide aggregate stats for an epoch (total stake, MEV, APY, etc.) |
| `get_validator_history` | 10-epoch performance trend for a validator |
| `compare_validators` | Compare 2-5 validators side by side |
| `list_stake_pool_validators` | Find validators delegated to by a stake pool (JITO, MARINADE, etc.) |
| `list_epochs` | List recent epochs with metadata |

## Setup: Claude Desktop

Add to `~/.claude/claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "trillium": {
      "command": "python",
      "args": ["/path/to/trillium_mcp_server.py"]
    }
  }
}
```

Or connect to the hosted server:

```json
{
  "mcpServers": {
    "trillium": {
      "type": "url",
      "url": "https://mcp.trillium.so/mcp/"
    }
  }
}
```

## Setup: Claude Code

```bash
# Add as project MCP server (stdio)
claude mcp add trillium -- python /path/to/trillium_mcp_server.py

# Or connect to hosted server
claude mcp add --transport http trillium https://mcp.trillium.so/mcp/
```

## Setup: ChatGPT

In ChatGPT, go to **Settings > Apps > Advanced > Developer Mode**, then add an MCP server with the hosted URL:

```
https://mcp.trillium.so/mcp/
```

Or run locally (stdio) and point ChatGPT Desktop to the server command.

## Setup: Cursor

Add to `.cursor/mcp.json` in your project:

```json
{
  "mcpServers": {
    "trillium": {
      "command": "python",
      "args": ["/path/to/trillium_mcp_server.py"]
    }
  }
}
```

## Setup: Codex

Codex supports MCP servers via both stdio and streamable HTTP:

```bash
# Local stdio
codex --mcp-server "python /path/to/trillium_mcp_server.py"

# Or hosted HTTP
codex --mcp-server "https://mcp.trillium.so/mcp/"
```

## Example Queries

Once connected, ask your AI agent natural language questions:

- "What's the skip rate for Trillium validator?"
- "Top 10 BAM validators by APY"
- "Compare Helius and Jupiter on skip rate and MEV"
- "Which validators does the Jito stake pool delegate to?"
- "Show me Firedancer validators in the US with under 5% commission"
- "What's the current epoch and SOL price?"
- "How has validator X's APY changed over the last 10 epochs?"

## Data Notes

- Stake amounts are in SOL (1 SOL = 1,000,000,000 lamports)
- APY values are percentages (e.g., 5.85 = 5.85%)
- Commission is 0-100%
- Skip rate is 0-100%
- Epochs are ~2-3 days long with 432,000 slots each
- Client types: 1=Jito-Solana, 2=Frankendancer, 3=Agave, 5=Firedancer, 6=Jito BAM
- BAM = Block Assembly Marketplace, DZ = DoubleZero, SFDP = Solana Foundation Delegation Program

## Attribution

Data provided by [Trillium](https://trillium.so) — Solana validator analytics.
