"""Local SMTP sink for rehearsals: accepts mail on 127.0.0.1:2525 and writes each message to audit/mail/*.eml."""
import pathlib, socketserver, time
OUT = pathlib.Path(__file__).parent / "mail"; OUT.mkdir(exist_ok=True)
class H(socketserver.StreamRequestHandler):
    def handle(self):
        w = lambda s: self.wfile.write((s + "\r\n").encode()); w("220 sink")
        data, buf = False, []
        for line in iter(self.rfile.readline, b""):
            if data:
                if line in (b".\r\n", b".\n"):
                    (OUT / f"{time.time():.6f}.eml").write_bytes(b"".join(buf)); data, buf = False, []; w("250 ok")
                else:
                    buf.append(line[1:] if line.startswith(b"..") else line)
                continue
            c = line.decode(errors="replace").strip().upper()
            if c.startswith("DATA"): w("354 go"); data = True
            elif c.startswith("QUIT"): w("221 bye"); return
            else: w("250 ok")
socketserver.ThreadingTCPServer.allow_reuse_address = True
socketserver.ThreadingTCPServer(("127.0.0.1", 2525), H).serve_forever()
