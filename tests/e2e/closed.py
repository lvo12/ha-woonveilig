"""A gateway with its web interface switched off that still accepts the connection.

It closes every connection without an answer, like curl's "Empty reply from server".
"""

import socket

server = socket.socket()
server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
server.bind(("0.0.0.0", 81))
server.listen()
while True:
    conn, _ = server.accept()
    try:
        conn.recv(4096)
    finally:
        conn.close()
