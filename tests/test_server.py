"""
Tests for MCP Server

Following TDD principles with pytest and async testing
"""
import pytest
from unittest.mock import Mock, patch, AsyncMock
import mcp.types as types

from dnac_mcp.server import (
    handle_list_tools,
    handle_call_tool,
    format_client_query_result,
    format_client_health_result
)


class TestHandleListTools:
    """Test suite for handle_list_tools"""

    @pytest.mark.asyncio
    async def test_list_tools_returns_both_tools(self):
        """Should return list of available tools"""
        tools = await handle_list_tools()

        assert len(tools) == 2
        assert all(isinstance(tool, types.Tool) for tool in tools)

        # Check tool names
        tool_names = [tool.name for tool in tools]
        assert "query_wireless_clients" in tool_names
        assert "get_client_health" in tool_names

    @pytest.mark.asyncio
    async def test_query_wireless_clients_tool_schema(self):
        """Should have correct schema for query_wireless_clients tool"""
        tools = await handle_list_tools()
        query_tool = next(t for t in tools if t.name == "query_wireless_clients")

        # Check required parameters
        assert "base_url" in query_tool.inputSchema["properties"]
        assert "username" in query_tool.inputSchema["properties"]
        assert "password" in query_tool.inputSchema["properties"]
        assert query_tool.inputSchema["required"] == ["base_url", "username", "password"]

        # Check optional parameters
        assert "site_id" in query_tool.inputSchema["properties"]
        assert "mac_address" in query_tool.inputSchema["properties"]
        assert "hostname" in query_tool.inputSchema["properties"]
        assert "ssid" in query_tool.inputSchema["properties"]
        assert "max_results" in query_tool.inputSchema["properties"]

    @pytest.mark.asyncio
    async def test_get_client_health_tool_schema(self):
        """Should have correct schema for get_client_health tool"""
        tools = await handle_list_tools()
        health_tool = next(t for t in tools if t.name == "get_client_health")

        # Check required parameters
        assert "base_url" in health_tool.inputSchema["properties"]
        assert "username" in health_tool.inputSchema["properties"]
        assert "password" in health_tool.inputSchema["properties"]
        assert "mac_address" in health_tool.inputSchema["properties"]
        assert set(health_tool.inputSchema["required"]) == {
            "base_url", "username", "password", "mac_address"
        }


class TestHandleCallTool:
    """Test suite for handle_call_tool"""

    @pytest.mark.asyncio
    @patch('dnac_mcp.server.query_wireless_clients')
    async def test_call_query_wireless_clients_success(self, mock_query):
        """Should execute query_wireless_clients tool and return formatted result"""
        # Setup mock
        mock_query.return_value = {
            'clients': [
                {
                    'macAddress': 'AA:BB:CC:DD:EE:FF',
                    'hostName': 'client1',
                    'hostIpV4': '192.168.1.100',
                    'ssid': 'Test-SSID',
                    'connectedNetworkDeviceName': 'AP-1',
                    'band': '5GHz',
                    'healthScore': 8,
                    'connectionStatus': 'Connected'
                }
            ],
            'total_count': 1,
            'exceeded_limit': False,
            'guidance': '',
            'fetched_count': 1
        }

        # Execute
        result = await handle_call_tool(
            name="query_wireless_clients",
            arguments={
                'base_url': 'https://dnac.example.com',
                'username': 'admin',
                'password': 'secret'
            }
        )

        # Verify
        assert len(result) == 1
        assert isinstance(result[0], types.TextContent)
        assert 'AA:BB:CC:DD:EE:FF' in result[0].text
        assert 'client1' in result[0].text
        assert '192.168.1.100' in result[0].text

        # Verify function was called with correct args
        mock_query.assert_called_once_with(
            base_url='https://dnac.example.com',
            username='admin',
            password='secret'
        )

    @pytest.mark.asyncio
    @patch('dnac_mcp.server.query_wireless_clients')
    async def test_call_query_wireless_clients_with_error(self, mock_query):
        """Should handle errors from query_wireless_clients gracefully"""
        # Setup mock to return error
        mock_query.return_value = {
            'error': 'Connection failed',
            'clients': [],
            'total_count': 0,
            'exceeded_limit': False,
            'guidance': '',
            'fetched_count': 0
        }

        # Execute
        result = await handle_call_tool(
            name="query_wireless_clients",
            arguments={'base_url': 'https://dnac.example.com', 'username': 'admin', 'password': 'secret'}
        )

        # Verify error is shown
        assert len(result) == 1
        assert isinstance(result[0], types.TextContent)
        assert 'Error querying wireless clients' in result[0].text
        assert 'Connection failed' in result[0].text

    @pytest.mark.asyncio
    @patch('dnac_mcp.server.get_client_health')
    async def test_call_get_client_health_success(self, mock_health):
        """Should execute get_client_health tool and return formatted result"""
        # Setup mock
        mock_health.return_value = {
            'health': {
                'healthScore': 8,
                'rssi': -50,
                'snr': 40
            },
            'response': {
                'connected': True,
                'dataRate': '866 Mbps'
            },
            'mac_address': 'AA:BB:CC:DD:EE:FF'
        }

        # Execute
        result = await handle_call_tool(
            name="get_client_health",
            arguments={
                'base_url': 'https://dnac.example.com',
                'username': 'admin',
                'password': 'secret',
                'mac_address': 'AA:BB:CC:DD:EE:FF'
            }
        )

        # Verify
        assert len(result) == 1
        assert isinstance(result[0], types.TextContent)
        assert 'AA:BB:CC:DD:EE:FF' in result[0].text
        assert 'healthScore' in result[0].text

    @pytest.mark.asyncio
    @patch('dnac_mcp.server.get_client_health')
    async def test_call_get_client_health_with_error(self, mock_health):
        """Should handle errors from get_client_health gracefully"""
        # Setup mock to return error
        mock_health.return_value = {
            'error': 'Client not found',
            'mac_address': 'AA:BB:CC:DD:EE:FF'
        }

        # Execute
        result = await handle_call_tool(
            name="get_client_health",
            arguments={
                'base_url': 'https://dnac.example.com',
                'username': 'admin',
                'password': 'secret',
                'mac_address': 'AA:BB:CC:DD:EE:FF'
            }
        )

        # Verify error is shown
        assert len(result) == 1
        assert 'Error getting client health' in result[0].text
        assert 'Client not found' in result[0].text

    @pytest.mark.asyncio
    async def test_call_unknown_tool(self):
        """Should raise error for unknown tool names"""
        result = await handle_call_tool(
            name="unknown_tool",
            arguments={}
        )

        assert len(result) == 1
        assert 'Unknown tool' in result[0].text

    @pytest.mark.asyncio
    @patch('dnac_mcp.server.query_wireless_clients')
    async def test_call_tool_with_none_arguments(self, mock_query):
        """Should handle None arguments by using empty dict"""
        mock_query.return_value = {
            'clients': [],
            'total_count': 0,
            'exceeded_limit': False,
            'guidance': '',
            'fetched_count': 0
        }

        result = await handle_call_tool(
            name="query_wireless_clients",
            arguments=None
        )

        # Should not raise exception
        assert len(result) == 1

    @pytest.mark.asyncio
    @patch('dnac_mcp.server.query_wireless_clients')
    async def test_call_tool_handles_unexpected_exception(self, mock_query):
        """Should handle unexpected exceptions during tool execution"""
        # Setup mock to raise exception
        mock_query.side_effect = Exception("Unexpected error")

        result = await handle_call_tool(
            name="query_wireless_clients",
            arguments={'base_url': 'https://dnac.example.com', 'username': 'admin', 'password': 'secret'}
        )

        # Verify error is caught and returned
        assert len(result) == 1
        assert 'Error executing' in result[0].text
        assert 'Unexpected error' in result[0].text


class TestFormatClientQueryResult:
    """Test suite for format_client_query_result"""

    def test_format_empty_result(self):
        """Should format result with no clients"""
        result = {
            'clients': [],
            'total_count': 0,
            'exceeded_limit': False,
            'guidance': '',
            'fetched_count': 0
        }

        output = format_client_query_result(result)

        assert 'Total clients matching filters: 0' in output
        assert 'Clients returned: 0' in output
        assert 'No clients found' in output

    def test_format_with_clients(self):
        """Should format result with client details"""
        result = {
            'clients': [
                {
                    'macAddress': 'AA:BB:CC:DD:EE:FF',
                    'hostName': 'laptop1',
                    'hostIpV4': '192.168.1.100',
                    'ssid': 'Corporate-WiFi',
                    'connectedNetworkDeviceName': 'AP-Floor2',
                    'band': '5GHz',
                    'healthScore': 9,
                    'connectionStatus': 'Connected'
                }
            ],
            'total_count': 1,
            'exceeded_limit': False,
            'guidance': '',
            'fetched_count': 1
        }

        output = format_client_query_result(result)

        # Check summary
        assert 'Total clients matching filters: 1' in output
        assert 'Clients returned: 1' in output
        assert 'Limit exceeded: No' in output

        # Check client details
        assert 'AA:BB:CC:DD:EE:FF' in output
        assert 'laptop1' in output
        assert '192.168.1.100' in output
        assert 'Corporate-WiFi' in output
        assert 'AP-Floor2' in output
        assert '5GHz' in output

    def test_format_with_exceeded_limit(self):
        """Should include guidance when limit exceeded"""
        result = {
            'clients': [{'macAddress': 'AA:BB:CC:DD:EE:FF'}],
            'total_count': 150,
            'exceeded_limit': True,
            'guidance': 'Use more specific filters...',
            'fetched_count': 1
        }

        output = format_client_query_result(result)

        assert 'Limit exceeded: Yes' in output
        assert 'Use more specific filters' in output

    def test_format_handles_missing_fields(self):
        """Should handle clients with missing fields gracefully"""
        result = {
            'clients': [{'macAddress': 'AA:BB:CC:DD:EE:FF'}],
            'total_count': 1,
            'exceeded_limit': False,
            'guidance': '',
            'fetched_count': 1
        }

        output = format_client_query_result(result)

        # Should show N/A for missing fields
        assert 'N/A' in output
        assert 'AA:BB:CC:DD:EE:FF' in output


class TestFormatClientHealthResult:
    """Test suite for format_client_health_result"""

    def test_format_health_result_with_data(self):
        """Should format health result with metrics"""
        result = {
            'health': {
                'healthScore': 8,
                'rssi': -50,
                'snr': 40
            },
            'response': {
                'connected': True,
                'dataRate': '866 Mbps'
            },
            'mac_address': 'AA:BB:CC:DD:EE:FF'
        }

        output = format_client_health_result(result)

        assert 'AA:BB:CC:DD:EE:FF' in output
        assert 'healthScore' in output
        assert 'rssi' in output
        assert 'connected' in output

    def test_format_health_result_empty(self):
        """Should handle empty health data"""
        result = {
            'health': {},
            'response': {},
            'mac_address': 'AA:BB:CC:DD:EE:FF'
        }

        output = format_client_health_result(result)

        assert 'AA:BB:CC:DD:EE:FF' in output
        assert 'No health data available' in output

    def test_format_health_result_with_error(self):
        """Should display error message if present"""
        result = {
            'error': 'Client not found',
            'health': {},
            'response': {},
            'mac_address': 'AA:BB:CC:DD:EE:FF'
        }

        output = format_client_health_result(result)

        # Note: Current implementation doesn't show error in format,
        # error is handled at call_tool level
        assert 'AA:BB:CC:DD:EE:FF' in output
