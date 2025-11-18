"""
Cisco Catalyst Center (DNAC) MCP Server

MCP server providing wireless client management tools for Cisco Catalyst Center (DNA Center).
"""
from .wireless_client_agent import (
    WirelessClientAgent,
    query_wireless_clients,
    get_client_health
)
from .config import load_config, get_default_credentials
from .server import server

__version__ = "1.0.0"

__all__ = [
    "WirelessClientAgent",
    "query_wireless_clients",
    "get_client_health",
    "load_config",
    "get_default_credentials",
    "server"
]
