from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import time
class Demo(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path=='/slow':time.sleep(1.1)
        self.send_response({'/auth':401,'/broken':500}.get(self.path,200))
        self.send_header('Content-Type','text/html' if self.path=='/' else 'application/json')
        self.end_headers()
        self.wfile.write(b"<script>for(let x of ['ok','slow','auth','broken'])fetch('/'+x)</script>" if self.path=='/' else b'{"value":42}')
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8099),Demo).serve_forever()
