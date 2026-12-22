import json
from http.server import BaseHTTPRequestHandler, HTTPServer

from api.auth import current_user, login
from api.db import save_order
from ml.wait_time import predict


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/login":
            return self.reply({"token": login(body["email"], body["password"])})
        user = current_user(self.headers.get("Token"))
        if not user:
            return self.reply({"error": "Payment failed"}, 401)
        save_order(user, json.dumps(body["items"]), body["total"])
        self.reply({"ready_in_minutes": predict(len(body["items"]))})

    def reply(self, data, status=200):
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(data).encode())


if __name__ == "__main__":
    HTTPServer(("", 3000), Handler).serve_forever()
