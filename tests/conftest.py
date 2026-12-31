"""Pytest configuration and shared fixtures."""

import logging
import time
from urllib.parse import urlsplit

import pytest
import requests

from utils.config import TestConfig

# 設定測試日誌
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s'
)

# 使用集中管理的配置
TEST_DELAY = TestConfig.TEST_DELAY


LOCAL_HOSTS = ("127.0.0.1", "localhost")


@pytest.fixture(autouse=True)
def block_network_in_offline_tests(request, monkeypatch):
    """offline 測試一碰到外部 HTTP 就失敗，而不是悄悄連上外部 API；本機測試伺服器（127.0.0.1）可以."""
    if not request.node.get_closest_marker("offline"):
        return

    send = requests.Session.request

    def _local_only(self, method, url, *args, **kwargs):
        if urlsplit(url).hostname in LOCAL_HOSTS:
            return send(self, method, url, *args, **kwargs)
        raise AssertionError(f"offline 測試不得發出真實 HTTP 請求: {method} {url}")

    monkeypatch.setattr(requests.Session, "request", _local_only)


@pytest.fixture(autouse=True)
def rate_limit_delay(request):
    """每個測試之間自動延遲，避免被視為 DDOS 攻擊."""
    yield
    if request.node.get_closest_marker("offline"):
        return
    # 測試執行後延遲，時間可透過環境變數 PYTEST_DELAY_SECONDS 設定
    if TEST_DELAY > 0:
        logging.info(f"Rate limiting: waiting {TEST_DELAY} seconds before next test")
        time.sleep(TEST_DELAY)
