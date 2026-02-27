# Trillium MCP Server

MCP server for [Trillium](https://trillium.so) Solana validator analytics. Connect your AI agent to query validator performance, APY, MEV, stake pools, and more.

**Hosted endpoint:** `https://mcp.trillium.so/mcp/`

## Connect Your Agent

**Claude Desktop** — add to `~/.claude/claude_desktop_config.json`:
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

**Claude Code:**
```bash
claude mcp add --transport http trillium https://mcp.trillium.so/mcp/
```

**ChatGPT:** Settings > Apps > Advanced > Developer Mode, add MCP server URL `https://mcp.trillium.so/mcp/`

**Codex:**
```bash
codex --mcp-server "https://mcp.trillium.so/mcp/"
```

**Cursor** — add to `.cursor/mcp.json`:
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

## Example Queries

Once connected, ask your AI agent:

- "What's the skip rate for Trillium validator?"
- "Top 10 BAM validators by APY"
- "Compare Helius and Jupiter on skip rate and MEV"
- "Which validators does the Jito stake pool delegate to?"
- "Show me Firedancer validators in the US with under 5% commission"
- "How has validator X's APY changed over the last 10 epochs?"

## Data Notes

- Stake and rewards in SOL. APY, commission, and skip rate are percentages.
- Epochs are ~2-3 days long (432,000 slots each)
- Client types: 1=Jito-Solana, 2=Frankendancer, 3=Agave, 5=Firedancer, 6=Jito BAM
- BAM = Block Assembly Marketplace, DZ = DoubleZero, SFDP = Solana Foundation Delegation Program

## Self-Hosting

To run locally instead of using the hosted endpoint:
```bash
pip install "mcp[cli]" httpx
python trillium_mcp_server.py
```

## Attribution

Data provided by [Trillium](https://trillium.so) — Solana validator analytics.
