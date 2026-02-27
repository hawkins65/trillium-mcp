"""
Trillium MCP Server — Solana Validator Analytics

Exposes Trillium validator data as MCP tools for AI agents
(Claude Desktop, Cursor, Claude Code, custom agents).

Run modes:
  stdio (default):        python trillium_mcp_server.py
  streamable-http:        python trillium_mcp_server.py --transport streamable-http --port 8081
  MCP Inspector:          mcp dev trillium_mcp_server.py

Environment variables:
  TRILLIUM_API_URL    Base URL for Trillium API (default: https://api.trillium.so)
  TRILLIUM_CACHE_TTL  Cache TTL in seconds (default: 300)
"""

import argparse
import hashlib
import json
import os
import time
from typing import Any

import httpx
from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.server import TransportSecuritySettings

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

API_BASE = os.environ.get("TRILLIUM_API_URL", "https://api.trillium.so").rstrip("/")
CACHE_TTL = int(os.environ.get("TRILLIUM_CACHE_TTL", "300"))
MAX_RESULTS = 100
DEFAULT_LIMIT = 20
HTTP_TIMEOUT = 30.0

# Key fields to suggest in tool descriptions (subset of ~245 total)
COMMON_FIELDS = [
    "identity_pubkey", "vote_account_pubkey", "name", "epoch",
    "activated_stake", "stake_percentage", "commission",
    "blocks_produced", "leader_slots", "skip_rate",
    "rewards", "avg_rewards_per_block", "avg_priority_fees_per_block",
    "avg_mev_per_block", "mev_earned", "mev_to_validator", "mev_to_stakers",
    "mev_commission", "validator_priority_fees",
    "avg_cu_per_block", "avg_tx_per_block", "avg_user_tx_per_block",
    "median_cu_per_block", "median_priority_fees_per_block",
    "median_rewards_per_block", "median_tx_per_block",
    "avg_priority_fee_per_cu", "avg_mev_per_cu", "avg_cu_per_user_tx",
    "delegator_inflation_apy", "delegator_compound_inflation_apy",
    "delegator_mev_apy", "delegator_total_apy",
    "validator_inflation_apy", "validator_total_apy",
    "vote_latency_average", "credits",
    "client_type", "client_type_name", "version",
    "ip", "city", "country", "asname", "data_center",
    "is_bam", "is_dz", "is_sfdp", "is_jito",
    "jito_rank", "jito_mev_rank",
    "stake_pools",
    "slot_duration_median_slot_duration_ms",
    "ibrl_score", "ibrl_rank",
]

CLIENT_TYPE_MAP = {
    1: "Jito-Solana", 2: "Frankendancer", 3: "Agave",
    5: "Firedancer", 6: "Jito BAM", 8: "Harmonic", 10: "Harmonic",
    11: "Frankendancer Harmonic", 61: "Jito Agave",
}

# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

_cache: dict[str, tuple[float, Any]] = {}


def _cache_key(endpoint: str, params: dict | None = None) -> str:
    raw = endpoint + (json.dumps(params, sort_keys=True) if params else "")
    return hashlib.md5(raw.encode()).hexdigest()


def _cache_get(key: str) -> Any | None:
    if key in _cache:
        ts, data = _cache[key]
        if time.time() - ts < CACHE_TTL:
            return data
        del _cache[key]
    return None


def _cache_set(key: str, data: Any) -> None:
    _cache[key] = (time.time(), data)


# ---------------------------------------------------------------------------
# HTTP Client
# ---------------------------------------------------------------------------

_client: httpx.AsyncClient | None = None


async def _get_client() -> httpx.AsyncClient:
    global _client
    if _client is None or _client.is_closed:
        _client = httpx.AsyncClient(
            base_url=API_BASE,
            timeout=HTTP_TIMEOUT,
            headers={"Accept": "application/json", "Accept-Encoding": "gzip"},
            follow_redirects=True,
        )
    return _client


async def _api_get(endpoint: str, params: dict | None = None) -> Any:
    key = _cache_key(endpoint, params)
    cached = _cache_get(key)
    if cached is not None:
        return cached

    client = await _get_client()
    resp = await client.get(endpoint, params=params)
    resp.raise_for_status()
    data = resp.json()
    _cache_set(key, data)
    return data


# ---------------------------------------------------------------------------
# Filtering / Sorting / Projection helpers
# ---------------------------------------------------------------------------

def _matches_filter(validator: dict, filters: dict) -> bool:
    """Check if a validator matches all filter criteria."""
    for key, value in filters.items():
        if key.startswith("min_"):
            field = key[4:]
            v = validator.get(field)
            if v is None or float(v) < float(value):
                return False
        elif key.startswith("max_"):
            field = key[4:]
            v = validator.get(field)
            if v is None or float(v) > float(value):
                return False
        elif key == "stake_pool":
            pools = validator.get("stake_pools")
            if not isinstance(pools, dict):
                return False
            pool_names = [k.lower() for k in pools.keys()]
            if str(value).lower() not in pool_names:
                return False
        elif key == "name":
            name = validator.get("name") or validator.get("asname") or ""
            if str(value).lower() not in name.lower():
                return False
        elif key == "client_type_name":
            ct_name = validator.get("client_type_name", "") or ""
            if str(value).lower() not in ct_name.lower():
                return False
        elif key in ("is_bam", "is_dz", "is_sfdp", "is_jito"):
            v = validator.get(key)
            target = str(value).lower() in ("true", "1", "yes")
            if bool(v) != target:
                return False
        elif key == "country":
            v = validator.get("country") or ""
            if str(value).lower() != v.lower():
                return False
        elif key == "client_type":
            v = validator.get("client_type")
            if v is None:
                return False
            if int(v) != int(value):
                return False
        else:
            # Generic equality
            v = validator.get(key)
            if v is None:
                return False
            if str(v).lower() != str(value).lower():
                return False
    return True


def _sort_validators(validators: list[dict], sort_by: str, sort_order: str) -> list[dict]:
    """Sort validators by a field."""
    desc = sort_order.lower().startswith("desc")

    def sort_key(v: dict):
        val = v.get(sort_by)
        if val is None:
            return (1, 0)  # nulls last
        if isinstance(val, (int, float)):
            return (0, val)
        return (0, str(val).lower())

    return sorted(validators, key=sort_key, reverse=desc)


def _project_fields(validator: dict, fields: list[str] | None) -> dict:
    """Return only requested fields (plus always-included keys)."""
    if not fields:
        return validator
    always = {"identity_pubkey", "vote_account_pubkey", "name", "epoch"}
    keep = always | set(fields)
    return {k: v for k, v in validator.items() if k in keep}


def _find_validator(validators: list[dict], identifier: str) -> dict | None:
    """Find a validator by name, identity pubkey, or vote account pubkey."""
    ident_lower = identifier.lower().strip()
    # Try exact pubkey match first
    for v in validators:
        if v.get("identity_pubkey", "").lower() == ident_lower:
            return v
        if v.get("vote_account_pubkey", "").lower() == ident_lower:
            return v
    # Try name match (case-insensitive contains)
    for v in validators:
        name = v.get("name") or v.get("asname") or ""
        if ident_lower in name.lower():
            return v
    return None


# ---------------------------------------------------------------------------
# MCP Server
# ---------------------------------------------------------------------------

mcp_server = FastMCP(
    "Trillium",
    instructions=(
        "Trillium provides Solana validator analytics: performance metrics, APY, "
        "MEV data, stake pools, skip rates, and more. Use these tools to query "
        "validator data for any epoch. Solana epochs are ~2-3 days long; each has "
        "432,000 slots. Stake and rewards are in SOL (1 SOL = 1B lamports). "
        "APY values are percentages. Commission is 0-100%."
    ),
)


@mcp_server.tool()
async def get_validator(
    identifier: str,
    epoch: int | None = None,
) -> dict:
    """Look up a single Solana validator by name, identity pubkey, or vote account pubkey.

    Returns the full validator stats object with ~100+ fields including performance,
    APY, MEV, stake pool membership, skip rate, geographic info, and more.

    Args:
        identifier: Validator name (partial match OK), identity pubkey, or vote account pubkey.
                    Examples: "Trillium", "Tri1F8B6YtjkBztGCwBNSLEZib1EAqMUEUM7dTT7ZG3"
        epoch: Specific epoch number. If omitted, uses the latest epoch.

    Common queries this tool handles:
    - "What's the skip rate for Trillium?" → get_validator(identifier="Trillium")
    - "Show me validator ABC's stats for epoch 920" → get_validator(identifier="ABC", epoch=920)
    - "Look up vote account Jmki..." → get_validator(identifier="Jmki...")
    """
    # If identifier looks like a pubkey (32+ chars, base58), try the dedicated endpoint
    if len(identifier) >= 32 and identifier.isalnum():
        try:
            data = await _api_get(f"/validator_rewards/{identifier}")
            if isinstance(data, list) and data:
                if epoch is not None:
                    for v in data:
                        if v.get("epoch") == epoch:
                            return v
                    return {"error": f"No data for epoch {epoch}", "available_epochs": [v.get("epoch") for v in data]}
                return data[0]  # most recent epoch
            elif isinstance(data, dict) and "identity_pubkey" in data:
                return data
        except httpx.HTTPStatusError:
            pass  # fall through to epoch search

    # Fetch full epoch data and search by name/pubkey
    endpoint = f"/validator_rewards/{epoch}" if epoch else "/validator_rewards/"
    validators = await _api_get(endpoint)
    if not isinstance(validators, list):
        return {"error": "Unexpected API response format"}

    result = _find_validator(validators, identifier)
    if result:
        return result
    return {"error": f"Validator '{identifier}' not found", "hint": "Try a different name or pubkey"}


@mcp_server.tool()
async def search_validators(
    epoch: int | None = None,
    filters: dict | None = None,
    sort_by: str = "activated_stake",
    sort_order: str = "desc",
    fields: list[str] | None = None,
    limit: int = DEFAULT_LIMIT,
) -> list[dict]:
    """Filter, sort, and rank Solana validators with flexible criteria.

    This is the main search tool — use it for leaderboards, rankings, and filtered queries.
    Returns an array of validator objects with selected fields.

    Args:
        epoch: Epoch number. If omitted, uses the latest epoch.
        filters: Dict of filter criteria. Supported keys:
            - is_bam (bool): Block Assembly Marketplace validators
            - is_dz (bool): DoubleZero network validators
            - is_sfdp (bool): Solana Foundation Delegation Program
            - is_jito (bool): Jito-enabled validators
            - client_type (int): 1=Jito-Solana, 2=Frankendancer, 3=Agave, 5=Firedancer, 6=Jito BAM
            - client_type_name (str): partial match, e.g. "Firedancer"
            - country (str): exact country name, e.g. "United States"
            - name (str): partial name match
            - stake_pool (str): pool name, e.g. "JITO", "MARINADE", "BLAZE"
            - min_activated_stake / max_activated_stake (float): stake range in SOL
            - min_skip_rate / max_skip_rate (float): skip rate range (0-100)
            - min_commission / max_commission (int): commission range (0-100)
            - min_delegator_total_apy / max_delegator_total_apy (float): APY range
            - min_mev_earned / max_mev_earned (float): MEV earned in SOL
            Any other validator field can be used with exact match or min_/max_ prefix.
        sort_by: Field to sort by. Common choices: activated_stake, skip_rate,
                 delegator_total_apy, mev_earned, rewards, avg_priority_fees_per_block,
                 blocks_produced, commission, jito_rank, ibrl_score.
        sort_order: "asc" or "desc" (default: desc)
        fields: List of specific fields to include in output. If omitted, returns all fields.
                Always includes identity_pubkey, vote_account_pubkey, name, epoch.
        limit: Max results to return (1-100, default 20).

    Common queries:
    - "Top 10 validators by APY" → search_validators(sort_by="delegator_total_apy", limit=10)
    - "BAM validators with lowest skip rate" → search_validators(filters={"is_bam": true}, sort_by="skip_rate", sort_order="asc")
    - "Firedancer validators in Germany" → search_validators(filters={"client_type": 5, "country": "Germany"})
    - "Validators with >1M stake and <5% commission" → search_validators(filters={"min_activated_stake": 1000000, "max_commission": 5})
    """
    limit = max(1, min(limit, MAX_RESULTS))
    endpoint = f"/validator_rewards/{epoch}" if epoch else "/validator_rewards/"
    validators = await _api_get(endpoint)
    if not isinstance(validators, list):
        return [{"error": "Unexpected API response format"}]

    # Filter
    if filters:
        validators = [v for v in validators if _matches_filter(v, filters)]

    # Sort
    validators = _sort_validators(validators, sort_by, sort_order)

    # Limit
    validators = validators[:limit]

    # Project fields
    if fields:
        validators = [_project_fields(v, fields) for v in validators]

    if not validators:
        return [{"info": "No validators matched the given filters"}]
    return validators


@mcp_server.tool()
async def get_epoch_summary(epoch: int | None = None) -> dict:
    """Get network-wide aggregate stats for a Solana epoch.

    Returns total stake, MEV totals, average APY, validator counts, SOL price,
    slot duration stats, epoch timing, and more.

    Args:
        epoch: Epoch number. If omitted, uses the latest epoch.

    Common queries:
    - "What's the current SOL price?" → get_epoch_summary()
    - "How many active validators in epoch 920?" → get_epoch_summary(epoch=920)
    - "What was total MEV earned last epoch?" → get_epoch_summary()
    - "Average APY across all validators?" → get_epoch_summary()

    Key fields in response:
    - epoch, total_active_validators, total_blocks_produced
    - sol_price_usd, total_activated_stake
    - avg_delegator_total_apy, avg_validator_total_apy
    - total_mev_earned, total_mev_to_validator, total_mev_to_stakers
    - avg_commission, avg_skip_rate
    - slot_duration_median_slot_duration_ms
    - min_block_time_calendar, max_block_time_calendar (epoch start/end times)
    - elapsed_time_minutes, elapsed_time_DD_HH_MM
    """
    endpoint = f"/epoch_data/{epoch}" if epoch else "/epoch_data/"
    data = await _api_get(endpoint)

    # /epoch_data/ (no epoch) returns last 10 epochs as a list — return the first (most recent)
    if isinstance(data, list) and data:
        if epoch is None:
            return data[0]
        # Shouldn't happen with specific epoch, but handle it
        for item in data:
            if item.get("epoch") == epoch:
                return item
        return data[0]

    return data


@mcp_server.tool()
async def get_validator_history(
    identifier: str,
    fields: list[str] | None = None,
) -> list[dict]:
    """Get 10-epoch performance history for a validator.

    Returns an array of up to 10 epoch records (most recent first) showing
    how the validator's performance has changed over time.

    Args:
        identifier: Identity pubkey of the validator.
                    Example: "Tri1F8B6YtjkBztGCwBNSLEZib1EAqMUEUM7dTT7ZG3"
        fields: Optional list of fields to include. If omitted, returns all fields.
                Useful to reduce output size. Always includes identity_pubkey, name, epoch.

    Common queries:
    - "Show me Trillium's performance trend" → first get_validator to get pubkey, then get_validator_history
    - "How has this validator's skip rate changed?" → get_validator_history(identifier="...", fields=["skip_rate", "blocks_produced"])
    - "APY history for validator X" → get_validator_history(identifier="...", fields=["delegator_total_apy", "commission"])
    """
    # Try the dedicated pubkey endpoint first (returns last 10 epochs)
    if len(identifier) >= 32:
        try:
            data = await _api_get(f"/validator_rewards/{identifier}")
            if isinstance(data, list) and data:
                if fields:
                    return [_project_fields(v, fields) for v in data]
                return data
        except httpx.HTTPStatusError:
            pass

    # Fallback: try the API endpoint
    try:
        data = await _api_get("/api/validator_data", params={"pubkey": identifier})
        if isinstance(data, list) and data:
            if fields:
                return [_project_fields(v, fields) for v in data]
            return data
    except httpx.HTTPStatusError:
        pass

    return [{"error": f"No history found for '{identifier}'", "hint": "Use the full identity pubkey (44 characters)"}]


@mcp_server.tool()
async def compare_validators(
    identifiers: list[str],
    epoch: int | None = None,
    fields: list[str] | None = None,
) -> list[dict]:
    """Compare 2-5 validators side by side on selected metrics.

    Returns one object per validator for easy comparison.

    Args:
        identifiers: List of 2-5 validator names or pubkeys to compare.
        epoch: Epoch number. If omitted, uses the latest epoch.
        fields: Optional list of fields to include. Useful fields for comparison:
                skip_rate, delegator_total_apy, mev_earned, commission,
                activated_stake, avg_priority_fees_per_block, blocks_produced,
                client_type_name, country.

    Common queries:
    - "Compare Trillium and Helius" → compare_validators(identifiers=["Trillium", "Helius"])
    - "Compare these 3 validators on APY and skip rate" → compare_validators(identifiers=[...], fields=["delegator_total_apy", "skip_rate"])
    """
    if len(identifiers) < 2:
        return [{"error": "Provide at least 2 identifiers to compare"}]
    if len(identifiers) > 5:
        return [{"error": "Maximum 5 validators for comparison"}]

    endpoint = f"/validator_rewards/{epoch}" if epoch else "/validator_rewards/"
    validators = await _api_get(endpoint)
    if not isinstance(validators, list):
        return [{"error": "Unexpected API response format"}]

    results = []
    for ident in identifiers:
        match = _find_validator(validators, ident)
        if match:
            results.append(_project_fields(match, fields) if fields else match)
        else:
            results.append({"identifier": ident, "error": f"Validator '{ident}' not found"})
    return results


@mcp_server.tool()
async def list_stake_pool_validators(
    pool_name: str,
    epoch: int | None = None,
    sort_by: str = "activated_stake",
    limit: int = DEFAULT_LIMIT,
) -> list[dict]:
    """Find all validators delegated to by a specific stake pool.

    Returns validators that have stake from the given pool, including the
    pool's stake amount for each validator.

    Args:
        pool_name: Stake pool name. Examples: "JITO", "MARINADE", "BLAZE",
                   "COINBASE", "GALAXY", "BINANCE", "LIDO", "MARINADE_NATIVE",
                   "MARINADE_NATIVE_2", "SOLAYER", "BYBIT", "FRAGMETRIC"
        epoch: Epoch number. If omitted, uses the latest.
        sort_by: Field to sort by (default: activated_stake). Also useful:
                 skip_rate, delegator_total_apy, mev_earned, commission.
        limit: Max results (1-100, default 20).

    Common queries:
    - "Which validators does Jito stake pool delegate to?" → list_stake_pool_validators(pool_name="JITO")
    - "Marinade validators sorted by APY" → list_stake_pool_validators(pool_name="MARINADE", sort_by="delegator_total_apy")
    """
    limit = max(1, min(limit, MAX_RESULTS))
    endpoint = f"/validator_rewards/{epoch}" if epoch else "/validator_rewards/"
    validators = await _api_get(endpoint)
    if not isinstance(validators, list):
        return [{"error": "Unexpected API response format"}]

    pool_lower = pool_name.lower()
    matched = []
    for v in validators:
        pools = v.get("stake_pools")
        if not isinstance(pools, dict):
            continue
        for pname, pdata in pools.items():
            if pool_lower in pname.lower():
                # Add pool-specific info to output
                v_copy = {
                    "identity_pubkey": v.get("identity_pubkey"),
                    "vote_account_pubkey": v.get("vote_account_pubkey"),
                    "name": v.get("name"),
                    "epoch": v.get("epoch"),
                    "activated_stake": v.get("activated_stake"),
                    "pool_name": pname,
                    "pool_stake_sol": pdata.get("stake_sol") if isinstance(pdata, dict) else pdata,
                    "skip_rate": v.get("skip_rate"),
                    "commission": v.get("commission"),
                    "delegator_total_apy": v.get("delegator_total_apy"),
                    "mev_earned": v.get("mev_earned"),
                    "client_type_name": v.get("client_type_name"),
                    "is_bam": v.get("is_bam"),
                    "is_dz": v.get("is_dz"),
                    "country": v.get("country"),
                }
                matched.append(v_copy)
                break

    matched = _sort_validators(matched, sort_by, "desc")[:limit]
    if not matched:
        return [{"info": f"No validators found with stake pool '{pool_name}'",
                 "hint": "Pool names are case-insensitive. Try: JITO, MARINADE, BLAZE, COINBASE, GALAXY"}]
    return matched


@mcp_server.tool()
async def list_epochs(limit: int = 10) -> list[dict]:
    """List recent Solana epochs with basic metadata.

    Returns epoch numbers, SOL price, validator count, and timing info
    for the most recent epochs. Useful for finding the current/latest epoch
    or browsing epoch history.

    Args:
        limit: Number of epochs to return (1-50, default 10).

    Common queries:
    - "What's the current epoch?" → list_epochs(limit=1)
    - "Show me the last 5 epochs" → list_epochs(limit=5)
    - "When did epoch 925 start and end?" → list_epochs() then look for epoch 925
    """
    limit = max(1, min(limit, 50))
    data = await _api_get("/epoch_data/")
    if not isinstance(data, list):
        return [{"error": "Unexpected API response format"}]

    results = []
    for item in data[:limit]:
        results.append({
            "epoch": item.get("epoch"),
            "sol_price_usd": item.get("sol_price_usd"),
            "total_active_validators": item.get("total_active_validators"),
            "total_blocks_produced": item.get("total_blocks_produced"),
            "elapsed_time_minutes": item.get("elapsed_time_minutes"),
            "elapsed_time_DD_HH_MM": item.get("elapsed_time_DD_HH_MM"),
            "start_time": item.get("min_block_time_calendar"),
            "end_time": item.get("max_block_time_calendar"),
            "avg_delegator_total_apy": item.get("avg_delegator_total_apy"),
            "total_mev_earned": item.get("total_mev_earned"),
        })
    return results


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Trillium MCP Server")
    parser.add_argument(
        "--transport",
        choices=["stdio", "streamable-http", "sse"],
        default="stdio",
        help="Transport protocol (default: stdio)",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Host for HTTP transports")
    parser.add_argument("--port", type=int, default=8081, help="Port for HTTP transports")
    args = parser.parse_args()

    # Update server settings for HTTP modes
    if args.transport in ("streamable-http", "sse"):
        mcp_server.settings.host = args.host
        mcp_server.settings.port = args.port
        # Allow requests from Cloudflare tunnel (Host: mcp.trillium.so)
        mcp_server.settings.transport_security = TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[
                "127.0.0.1:*", "localhost:*", "[::1]:*",
                "mcp.trillium.so", "mcp.trillium.so:*",
            ],
        )

    mcp_server.run(transport=args.transport)
