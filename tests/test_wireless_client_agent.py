"""
Tests for WirelessClientAgent

Following TDD principles:
1. RED - Write failing test
2. GREEN - Minimal implementation
3. REFACTOR - Improve code
"""
import pytest
from unittest.mock import Mock, patch, MagicMock
from dnacentersdk.exceptions import ApiError

from dnac_mcp.wireless_client_agent import (
    WirelessClientAgent,
    query_wireless_clients,
    get_client_health
)


class TestWirelessClientAgent:
    """Test suite for WirelessClientAgent following TDD approach"""

    @pytest.fixture
    def mock_dnac_client(self):
        """Create a mock DNAC client for testing"""
        client = Mock()
        client.base_url = "https://dnac.example.com"
        client.clients = Mock()
        return client

    @pytest.fixture
    def agent(self, mock_dnac_client):
        """Create a WirelessClientAgent instance for testing"""
        return WirelessClientAgent(
            dnac_client=mock_dnac_client,
            max_results=100,
            rate_limit_delay=0.0,  # No delay in tests
            debug=False
        )

    def test_agent_initialization(self, mock_dnac_client):
        """Should initialize agent with correct parameters"""
        agent = WirelessClientAgent(
            dnac_client=mock_dnac_client,
            max_results=50,
            rate_limit_delay=0.5,
            debug=True
        )

        assert agent.dnac == mock_dnac_client
        assert agent.max_results == 50
        assert agent.rate_limit_delay == 0.5
        assert agent.debug is True

    def test_get_count_with_filters(self, agent, mock_dnac_client):
        """Should get total count of clients matching filters"""
        # Setup mock response
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 150},
            'version': '1.0'
        }

        # Execute
        count = agent._get_count(ssid="Test-SSID")

        # Verify
        assert count == 150
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.assert_called_once_with(
            ssid="Test-SSID"
        )

    def test_get_count_handles_integer_response(self, agent, mock_dnac_client):
        """Should handle count response as integer"""
        # Some API versions return count directly as integer
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': 200
        }

        count = agent._get_count()

        assert count == 200

    def test_get_count_handles_api_error(self, agent, mock_dnac_client):
        """Should raise exception when API call fails"""
        # Setup mock to raise ApiError
        error = ApiError("API Error")
        error.status_code = 401
        error.body = "Unauthorized"
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.side_effect = error

        # Verify exception is raised
        with pytest.raises(Exception, match="Failed to get client count"):
            agent._get_count()

    def test_fetch_paginated_returns_clients(self, agent, mock_dnac_client):
        """Should fetch and return list of clients"""
        # Setup mock response
        mock_clients = [
            {'macAddress': 'AA:BB:CC:DD:EE:FF', 'hostName': 'client1'},
            {'macAddress': '11:22:33:44:55:66', 'hostName': 'client2'}
        ]
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': mock_clients
        }

        # Execute
        clients = agent._fetch_paginated()

        # Verify
        assert len(clients) == 2
        assert clients[0]['macAddress'] == 'AA:BB:CC:DD:EE:FF'
        assert clients[1]['hostName'] == 'client2'

    def test_fetch_paginated_truncates_to_max_results(self, agent, mock_dnac_client):
        """Should truncate results to max_results limit"""
        # Setup mock with more clients than max_results
        agent.max_results = 5
        mock_clients = [{'macAddress': f'{i:02d}:00:00:00:00:00'} for i in range(10)]
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': mock_clients
        }

        # Execute
        clients = agent._fetch_paginated()

        # Verify truncation
        assert len(clients) == 5

    def test_fetch_paginated_handles_empty_response(self, agent, mock_dnac_client):
        """Should handle empty client list gracefully"""
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': []
        }

        clients = agent._fetch_paginated()

        assert clients == []

    def test_fetch_paginated_handles_api_error(self, agent, mock_dnac_client):
        """Should raise exception when API call fails"""
        error = ApiError("API Error")
        error.status_code = 500
        error.body = "Internal Server Error"
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.side_effect = error

        with pytest.raises(Exception, match="Failed to fetch clients"):
            agent._fetch_paginated()

    def test_get_clients_with_no_filters(self, agent, mock_dnac_client):
        """Should query all clients without filters"""
        # Setup mocks
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 2}
        }
        mock_clients = [
            {'macAddress': 'AA:BB:CC:DD:EE:FF'},
            {'macAddress': '11:22:33:44:55:66'}
        ]
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': mock_clients
        }

        # Execute
        result = agent.get_clients()

        # Verify
        assert result['total_count'] == 2
        assert result['fetched_count'] == 2
        assert result['exceeded_limit'] is False
        assert len(result['clients']) == 2
        assert result['guidance'] == ""

    def test_get_clients_exceeds_limit(self, agent, mock_dnac_client):
        """Should provide guidance when results exceed limit"""
        agent.max_results = 10

        # Setup mocks - total count exceeds limit
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 150}
        }
        mock_clients = [{'macAddress': f'{i:02d}:00:00:00:00:00'} for i in range(150)]
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': mock_clients
        }

        # Execute
        result = agent.get_clients()

        # Verify
        assert result['total_count'] == 150
        assert result['fetched_count'] == 10  # Truncated to max_results
        assert result['exceeded_limit'] is True
        assert result['guidance'] != ""
        assert "Total clients: 150" in result['guidance']

    def test_get_clients_with_filters(self, agent, mock_dnac_client):
        """Should apply filters when querying clients"""
        # Setup mocks
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 1}
        }
        mock_clients = [{'macAddress': 'AA:BB:CC:DD:EE:FF', 'ssid': 'Test-SSID'}]
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': mock_clients
        }

        # Execute with filters
        result = agent.get_clients(ssid="Test-SSID", band="5GHz")

        # Verify filters were passed
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.assert_called_with(
            ssid="Test-SSID",
            band="5GHz"
        )

    def test_get_clients_handles_zero_count(self, agent, mock_dnac_client):
        """Should handle zero clients gracefully"""
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 0}
        }

        result = agent.get_clients()

        # Should not call fetch when count is 0
        assert result['total_count'] == 0
        assert result['fetched_count'] == 0
        assert result['clients'] == []
        mock_dnac_client.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.assert_not_called()

    def test_get_clients_handles_exception(self, agent, mock_dnac_client):
        """Should return error dict when exception occurs"""
        mock_dnac_client.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.side_effect = Exception(
            "Network error"
        )

        result = agent.get_clients()

        assert 'error' in result
        assert "Network error" in result['error']
        assert result['total_count'] == 0
        assert result['fetched_count'] == 0

    def test_generate_guidance(self, agent):
        """Should generate helpful guidance when limit exceeded"""
        filters = {'ssid': 'Corporate-WiFi'}
        total_count = 250

        guidance = agent._generate_guidance(filters, total_count)

        # Verify guidance contains key information
        assert "Total clients: 250" in guidance
        assert "site_id" in guidance
        assert "mac_address" in guidance
        assert "Current filters:" in guidance
        assert "ssid='Corporate-WiFi'" in guidance


class TestQueryWirelessClientsFunction:
    """Test the standalone query_wireless_clients function"""

    @patch('dnac_mcp.wireless_client_agent.api.DNACenterAPI')
    def test_query_wireless_clients_with_credentials(self, mock_api_class):
        """Should initialize DNAC client and query clients"""
        # Setup mocks
        mock_dnac = Mock()
        mock_api_class.return_value = mock_dnac
        mock_dnac.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 1}
        }
        mock_dnac.clients.retrieves_the_list_of_clients_while_also_offering_basic_filtering_and_sorting_capabilities.return_value = {
            'response': [{'macAddress': 'AA:BB:CC:DD:EE:FF'}]
        }

        # Execute
        result = query_wireless_clients(
            base_url="https://dnac.example.com",
            username="admin",
            password="password",
            ssid="Test-SSID"
        )

        # Verify DNAC client was initialized
        mock_api_class.assert_called_once_with(
            base_url="https://dnac.example.com",
            username="admin",
            password="password",
            version="2.3.7.6",
            verify=True
        )

        # Verify result
        assert result['fetched_count'] == 1
        assert result['clients'][0]['macAddress'] == 'AA:BB:CC:DD:EE:FF'

    @patch('dnac_mcp.wireless_client_agent.api.DNACenterAPI')
    def test_query_wireless_clients_maps_parameters(self, mock_api_class):
        """Should map function parameters to API filters correctly"""
        mock_dnac = Mock()
        mock_api_class.return_value = mock_dnac
        mock_dnac.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.return_value = {
            'response': {'count': 0}
        }

        # Execute with various parameters
        query_wireless_clients(
            base_url="https://dnac.example.com",
            username="admin",
            password="password",
            hostname="AP-Floor2",
            ip_address="192.168.1.100",
            mac_address="AA:BB:CC:DD:EE:FF"
        )

        # Verify parameter mapping
        call_kwargs = mock_dnac.clients.retrieves_the_total_count_of_clients_by_applying_basic_filtering.call_args[1]
        assert call_kwargs['connected_network_device_name'] == "AP-Floor2"
        assert call_kwargs['ipv4_address'] == "192.168.1.100"
        assert call_kwargs['mac_address'] == "AA:BB:CC:DD:EE:FF"

    @patch('dnac_mcp.wireless_client_agent.api.DNACenterAPI')
    def test_query_wireless_clients_handles_exception(self, mock_api_class):
        """Should return error dict when exception occurs"""
        mock_api_class.side_effect = Exception("Connection failed")

        result = query_wireless_clients(
            base_url="https://dnac.example.com",
            username="admin",
            password="password"
        )

        assert 'error' in result
        assert "Connection failed" in result['error']
        assert result['fetched_count'] == 0


class TestGetClientHealthFunction:
    """Test the get_client_health function"""

    @patch('dnac_mcp.wireless_client_agent.api.DNACenterAPI')
    def test_get_client_health_success(self, mock_api_class):
        """Should get health information for specific client"""
        # Setup mocks
        mock_dnac = Mock()
        mock_api_class.return_value = mock_dnac
        mock_dnac.clients.retrieves_specific_client_information_matching_the_macaddress.return_value = {
            'detail': {'healthScore': 8, 'rssi': -50},
            'response': {'connected': True}
        }

        # Execute
        result = get_client_health(
            base_url="https://dnac.example.com",
            username="admin",
            password="password",
            mac_address="AA:BB:CC:DD:EE:FF"
        )

        # Verify
        assert result['mac_address'] == "AA:BB:CC:DD:EE:FF"
        assert result['health']['healthScore'] == 8
        assert result['response']['connected'] is True
        mock_dnac.clients.retrieves_specific_client_information_matching_the_macaddress.assert_called_once_with(
            id="AA:BB:CC:DD:EE:FF"
        )

    @patch('dnac_mcp.wireless_client_agent.api.DNACenterAPI')
    def test_get_client_health_handles_exception(self, mock_api_class):
        """Should return error dict when exception occurs"""
        mock_api_class.side_effect = Exception("Client not found")

        result = get_client_health(
            base_url="https://dnac.example.com",
            username="admin",
            password="password",
            mac_address="AA:BB:CC:DD:EE:FF"
        )

        assert 'error' in result
        assert "Client not found" in result['error']
        assert result['mac_address'] == "AA:BB:CC:DD:EE:FF"
