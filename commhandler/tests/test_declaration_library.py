"""
Tests the declaration library client against a local HTTP server that plays the library.
"""

import socket
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from sgr_commhandler import declaration_library


class _LibraryHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == '/prodx/test_eid' and self.headers['Accept'].startswith('application/xml'):
            body = '<deviceFrame>Wärmepumpe</deviceFrame>'.encode('utf-8')
            content_type = 'application/xml;charset=UTF-8'
        elif self.path == '/prods/test_eid' and self.headers['Accept'].startswith('application/json'):
            body = b'{"name": "test_eid", "version": 1}'
            content_type = 'application/json'
        else:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def library_server(monkeypatch):
    server = HTTPServer(('127.0.0.1', 0), _LibraryHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(declaration_library, 'LIB_BASE_URL', f'http://127.0.0.1:{server.server_port}')
    yield
    server.shutdown()
    server.server_close()


def test_get_product_eid_xml(library_server):
    assert declaration_library.get_product_eid_xml('test_eid') == '<deviceFrame>Wärmepumpe</deviceFrame>'


def test_get_product_info(library_server):
    assert declaration_library.get_product_info('test_eid') == {'name': 'test_eid', 'version': 1}


def test_get_product_eid_xml_not_found(library_server):
    with pytest.raises(Exception, match='status=404'):
        declaration_library.get_product_eid_xml('unknown_eid')


def test_get_product_info_not_found(library_server):
    with pytest.raises(Exception, match='status=404'):
        declaration_library.get_product_info('unknown_eid')


def test_request_timeout(monkeypatch):
    # a server that accepts connections but never responds
    with socket.socket() as silent_server:
        silent_server.bind(('127.0.0.1', 0))
        silent_server.listen()
        monkeypatch.setattr(declaration_library, 'LIB_BASE_URL', f'http://127.0.0.1:{silent_server.getsockname()[1]}')
        monkeypatch.setattr(declaration_library, 'REQUEST_TIMEOUT', 0.5)
        with pytest.raises(TimeoutError):
            declaration_library.get_product_info('test_eid')
