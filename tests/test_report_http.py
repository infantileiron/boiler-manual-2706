import http.client
import json
from threading import Thread

from app.access import Actor
from app.http_api import create_server
from tests.support import CatalogCase
from tests.test_entry_points import EDIT_TOKEN, PUBLISH_TOKEN, VIEW_TOKEN

VIEW = Actor("desk-viewer", "viewer")


class ReportHttpTests(CatalogCase):
    def setUp(self):
        super().setUp()
        tokens = {VIEW_TOKEN: VIEW, EDIT_TOKEN: Actor("http-editor", "editor"),
                  PUBLISH_TOKEN: Actor("http-publisher", "publisher")}
        self.server = create_server(("127.0.0.1", 0), self.catalog, tokens)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.close_server)
        self.seed()

    def close_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def request(self, verb, path, token, body=None, key=None):
        headers = {"Authorization": f"Bearer {token}"}
        if body is not None:
            headers["Content-Type"] = "application/json"
        if key is not None:
            headers["Idempotency-Key"] = key
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            client.request(verb, path, json.dumps(body) if body is not None else None, headers)
            response = client.getresponse()
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def test_lookup_receipt_report_flow_over_http(self):
        lookups = {"lookups": [
            {"id": "h1", "branch": "binhe", "consulted_at": "2026-09-01T08:00"},
            {"id": "h2", "branch": "tadong", "consulted_at": "2026-09-02T08:00"}]}
        status, body = self.request("POST", "/v1/lookups", VIEW_TOKEN, lookups)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["accepted"], ["h1", "h2"])

        receipts = {"receipts": [
            {"lookup_id": "h1", "completed": True, "received_at": "2026-10-01T08:00"},
            {"lookup_id": "h2", "completed": False, "received_at": "2026-10-01T08:00"}]}
        # Without an idempotency key the batch must be refused rather than silently accepted.
        status, body = self.request("POST", "/v1/receipts", VIEW_TOKEN, receipts)
        self.assertEqual(status, 400)
        status, first = self.request("POST", "/v1/receipts", VIEW_TOKEN, receipts, key="http-batch")
        self.assertEqual(status, 200, first)
        self.assertEqual(first["late_count"], 2)
        status, replay = self.request("POST", "/v1/receipts", VIEW_TOKEN, receipts, key="http-batch")
        self.assertEqual(status, 200)
        self.assertEqual(replay, first)

        status, body = self.request("GET", "/v1/report?period=2026-09", VIEW_TOKEN)
        self.assertEqual(status, 403)
        status, body = self.request("GET", "/v1/report?period=2026-09", PUBLISH_TOKEN)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["totals"]["lookups"], 2)
        self.assertEqual(body["totals"]["completed"], 1)
        self.assertTrue(body["reconciliation"]["ok"])
        status, body = self.request("GET", "/v1/report", PUBLISH_TOKEN)
        self.assertEqual(status, 400)
        status, body = self.request("GET", "/v1/report?period=bad", PUBLISH_TOKEN)
        self.assertEqual(status, 400)
