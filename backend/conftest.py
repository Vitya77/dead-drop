import pytest
from rest_framework.test import APIClient


@pytest.fixture
def client() -> APIClient:
    """Return an unauthenticated API test client.

    :returns: A fresh DRF test client.
    """
    return APIClient()
