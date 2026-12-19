import pytest
from integrations.browser_peer import browser_chain, BrowserPeer
from integrations.native_host import request_route
from unittest.mock import patch

@pytest.mark.parametrize('name', ['chrome.exe','msedge.exe','CCleanerBrowser.exe'])
def test_known_browser_ancestor(name):
    assert browser_chain({1:(2,'python.exe'),2:(3,'python3.15.exe'),3:(4,'cmd.exe'),4:(5,name)},1) == (1,2,3,4)

@pytest.mark.parametrize('processes', [
    {1:(2,'python.exe')},
    {1:(2,'python.exe'),2:(3,'untrusted.exe'),3:(4,'chrome.exe')},
    {1:(2,'python.exe'),2:(1,'cmd.exe')},
    {1:(2,'chrome.exe')},
])
def test_unknown_or_cyclic_ancestry(processes):
    assert browser_chain(processes,1) is None


def test_route_requires_native_identity():
    with patch('integrations.native_host._exchange') as exchange:
        assert request_route({'version':1,'op':'route_poll','client':'a'*32}) is None
        exchange.assert_not_called()


def test_js_cannot_supply_browser_pid():
    with patch('integrations.native_host._exchange') as exchange:
        assert request_route({'version':1,'op':'route_poll','client':'a'*32,'browser_pid':9}, browser_pid=8) is None
        exchange.assert_not_called()


def test_exited_browser_not_rebound():
    from unittest.mock import Mock
    peer = BrowserPeer(); peer.kernel = Mock(); peer.handle = 99; peer.browser_pid = 42
    peer.kernel.WaitForSingleObject.return_value = 258
    assert peer.pid() == 42
    peer.kernel.WaitForSingleObject.return_value = 0
    assert peer.pid() is None
    peer.close(); peer.kernel.CloseHandle.assert_called_once_with(99)
