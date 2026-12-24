#!/usr/bin/env bash
# Makes the dashboard of the emulated cloud reachable at http://localhost:9000 on the host (loopback only). Ctrl-C stops it.
exec "${PYTHON:-python3}" - <<'P'
import os, socket, threading
def ns_connect():
    o = os.open("/proc/thread-self/ns/net", os.O_RDONLY); f = os.open("/run/netns/cloud", os.O_RDONLY); os.setns(f, os.CLONE_NEWNET)
    try: return socket.create_connection(("10.1.0.20", 9000), 5)
    finally: os.setns(o, os.CLONE_NEWNET); os.close(o); os.close(f)
def pump(a, b):
    try:
        while d := a.recv(65536): b.sendall(d)
    except OSError: pass
    for s in (a, b):
        try: s.shutdown(socket.SHUT_RDWR)
        except OSError: pass
s = socket.create_server(("127.0.0.1", 9000)); print("http://localhost:9000")
while True:
    c, _ = s.accept()
    try: u = ns_connect()
    except OSError as e: print("cloud not reachable:", e); c.close(); continue
    for x in ((c, u), (u, c)): threading.Thread(target=pump, args=x, daemon=True).start()
P
