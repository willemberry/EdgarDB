"""Exercise real HTTP serialization without requiring a listening TCP port."""
import os
import socket
import tempfile
import threading
import unittest
from contextlib import closing
from unittest.mock import patch
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

from edgardb import EdgarDB
from edgardb.api import application
from edgardb.store import connect
from edgardb.sec import demo


class HTTP(unittest.TestCase):
    def test_sdk_over_http(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, EDGAR_DB=root+"/db", NO_PROXY="*", no_proxy="*"):
            with closing(connect()) as db:
                demo(db)
            with WSGIServer(("127.0.0.1", 8000), WSGIRequestHandler, bind_and_activate=False) as server:
                server.server_name = "localhost"
                server.server_port = 8000
                server.setup_environ()
                server.set_app(application)
                threads = []

                def dial(connection):
                    client, peer = socket.socketpair()
                    client.settimeout(5)
                    worker = threading.Thread(target=server.process_request, args=(peer, ("127.0.0.1", 50100)))
                    threads.append(worker)
                    worker.start()
                    connection.sock = client

                with patch("http.client.HTTPConnection.connect", dial):
                    client = EdgarDB("http://127.0.0.1:8000")
                    self.assertEqual(client.search("supply chain")["total"], 2)
                    self.assertEqual(client.company("AAPL").financials()[0]["values"]["eps"], 7.46)
                    self.assertEqual(client.company("AAPL").compare("10-K", [2024, 2025])["after"]["report"], "2025-09-27")
                for worker in threads:
                    worker.join(5)
                    self.assertFalse(worker.is_alive())
