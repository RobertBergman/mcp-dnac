"""
Tests for configuration management

Following TDD principles with pytest
"""
import pytest
import os
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from dnac_mcp.config import load_config, get_default_credentials


class TestLoadConfig:
    """Test suite for load_config function"""

    def test_load_config_empty_by_default(self):
        """Should return empty config when no env vars or files"""
        with patch.dict(os.environ, {}, clear=True):
            config = load_config()
            assert config == {}

    def test_load_config_from_environment_variables(self):
        """Should load configuration from environment variables"""
        env_vars = {
            'DNAC_BASE_URL': 'https://dnac.example.com',
            'DNAC_USERNAME': 'admin',
            'DNAC_PASSWORD': 'secret',
            'DNAC_VERSION': '2.3.7.6',
            'DNAC_VERIFY': 'true',
            'DNAC_MAX_RESULTS': '100'
        }

        with patch.dict(os.environ, env_vars, clear=True):
            config = load_config()

            assert config['base_url'] == 'https://dnac.example.com'
            assert config['username'] == 'admin'
            assert config['password'] == 'secret'
            assert config['version'] == '2.3.7.6'
            assert config['verify'] is True
            assert config['max_results'] == 100

    def test_load_config_verify_conversion(self):
        """Should convert DNAC_VERIFY to boolean correctly"""
        test_cases = [
            ('true', True),
            ('True', True),
            ('1', True),
            ('yes', True),
            ('false', False),
            ('False', False),
            ('0', False),
            ('no', False)
        ]

        for env_value, expected in test_cases:
            with patch.dict(os.environ, {'DNAC_VERIFY': env_value}, clear=True):
                config = load_config()
                assert config['verify'] is expected, f"Failed for {env_value}"

    def test_load_config_max_results_conversion(self):
        """Should convert DNAC_MAX_RESULTS to integer"""
        with patch.dict(os.environ, {'DNAC_MAX_RESULTS': '250'}, clear=True):
            config = load_config()
            assert config['max_results'] == 250
            assert isinstance(config['max_results'], int)

    def test_load_config_from_file(self):
        """Should load configuration from JSON file"""
        # Create temporary config file
        config_data = {
            'base_url': 'https://dnac.file.com',
            'username': 'fileuser',
            'password': 'filepass',
            'version': '2.3.5.3',
            'verify': False,
            'max_results': 50
        }

        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(config_data, f)
            config_file = f.name

        try:
            with patch.dict(os.environ, {}, clear=True):
                config = load_config(config_file=config_file)

                assert config['base_url'] == 'https://dnac.file.com'
                assert config['username'] == 'fileuser'
                assert config['password'] == 'filepass'
                assert config['verify'] is False
                assert config['max_results'] == 50
        finally:
            os.unlink(config_file)

    def test_load_config_env_overrides_file(self):
        """Should prioritize environment variables over config file"""
        # Create config file
        config_data = {
            'base_url': 'https://dnac.file.com',
            'username': 'fileuser',
            'password': 'filepass'
        }

        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(config_data, f)
            config_file = f.name

        try:
            # Set environment variables that should override
            env_vars = {
                'DNAC_BASE_URL': 'https://dnac.env.com',
                'DNAC_USERNAME': 'envuser'
            }

            with patch.dict(os.environ, env_vars, clear=True):
                config = load_config(config_file=config_file)

                # Env vars should override file
                assert config['base_url'] == 'https://dnac.env.com'
                assert config['username'] == 'envuser'
                # File value should still be present for non-overridden values
                assert config['password'] == 'filepass'
        finally:
            os.unlink(config_file)

    def test_load_config_handles_missing_file(self):
        """Should handle missing config file gracefully"""
        with patch.dict(os.environ, {}, clear=True):
            config = load_config(config_file='/nonexistent/config.json')
            assert config == {}

    def test_load_config_handles_invalid_json(self):
        """Should handle invalid JSON in config file gracefully"""
        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            f.write("{ invalid json }")
            config_file = f.name

        try:
            with patch.dict(os.environ, {}, clear=True):
                config = load_config(config_file=config_file)
                # Should return empty config if file is invalid
                assert config == {}
        finally:
            os.unlink(config_file)

    def test_load_config_from_env_config_file_variable(self):
        """Should load config file from DNAC_CONFIG_FILE env var"""
        config_data = {'base_url': 'https://dnac.example.com'}

        with tempfile.NamedTemporaryFile(mode='w', suffix='.json', delete=False) as f:
            json.dump(config_data, f)
            config_file = f.name

        try:
            env_vars = {'DNAC_CONFIG_FILE': config_file}

            with patch.dict(os.environ, env_vars, clear=True):
                config = load_config()
                assert config['base_url'] == 'https://dnac.example.com'
        finally:
            os.unlink(config_file)


class TestGetDefaultCredentials:
    """Test suite for get_default_credentials function"""

    def test_get_default_credentials_success(self):
        """Should return credentials when all required vars are set"""
        env_vars = {
            'DNAC_BASE_URL': 'https://dnac.example.com',
            'DNAC_USERNAME': 'admin',
            'DNAC_PASSWORD': 'secret'
        }

        with patch.dict(os.environ, env_vars, clear=True):
            creds = get_default_credentials()

            assert creds['base_url'] == 'https://dnac.example.com'
            assert creds['username'] == 'admin'
            assert creds['password'] == 'secret'
            assert creds['version'] == '2.3.7.6'  # Default
            assert creds['verify'] is True  # Default

    def test_get_default_credentials_with_optional_params(self):
        """Should include optional parameters when set"""
        env_vars = {
            'DNAC_BASE_URL': 'https://dnac.example.com',
            'DNAC_USERNAME': 'admin',
            'DNAC_PASSWORD': 'secret',
            'DNAC_VERSION': '2.3.5.3',
            'DNAC_VERIFY': 'false'
        }

        with patch.dict(os.environ, env_vars, clear=True):
            creds = get_default_credentials()

            assert creds['version'] == '2.3.5.3'
            assert creds['verify'] is False

    def test_get_default_credentials_missing_base_url(self):
        """Should raise ValueError when base_url is missing"""
        env_vars = {
            'DNAC_USERNAME': 'admin',
            'DNAC_PASSWORD': 'secret'
        }

        with patch.dict(os.environ, env_vars, clear=True):
            with pytest.raises(ValueError, match="Missing required credentials.*base_url"):
                get_default_credentials()

    def test_get_default_credentials_missing_username(self):
        """Should raise ValueError when username is missing"""
        env_vars = {
            'DNAC_BASE_URL': 'https://dnac.example.com',
            'DNAC_PASSWORD': 'secret'
        }

        with patch.dict(os.environ, env_vars, clear=True):
            with pytest.raises(ValueError, match="Missing required credentials.*username"):
                get_default_credentials()

    def test_get_default_credentials_missing_password(self):
        """Should raise ValueError when password is missing"""
        env_vars = {
            'DNAC_BASE_URL': 'https://dnac.example.com',
            'DNAC_USERNAME': 'admin'
        }

        with patch.dict(os.environ, env_vars, clear=True):
            with pytest.raises(ValueError, match="Missing required credentials.*password"):
                get_default_credentials()

    def test_get_default_credentials_missing_all(self):
        """Should raise ValueError when all credentials are missing"""
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ValueError, match="Missing required credentials"):
                get_default_credentials()

    def test_get_default_credentials_suggests_env_vars(self):
        """Should suggest environment variable names in error message"""
        with patch.dict(os.environ, {}, clear=True):
            with pytest.raises(ValueError, match="DNAC_BASE_URL.*DNAC_USERNAME.*DNAC_PASSWORD"):
                get_default_credentials()
