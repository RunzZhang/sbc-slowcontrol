"""Length-prefixed messages between the daemon and the GUI.

Messages are pickled. Unpickling runs code chosen by the sender, so this
protocol must only be used on the loopback interface.
"""

import pickle
import struct

HEADER = struct.Struct("!I")


def encode(message):
    payload = pickle.dumps(message)
    return HEADER.pack(len(payload)) + payload


def send(connection, message):
    connection.sendall(encode(message))


def receive(connection):
    (length,) = HEADER.unpack(_receive_exactly(connection, HEADER.size))
    return pickle.loads(_receive_exactly(connection, length))


def _receive_exactly(connection, length):
    data = bytearray()
    while len(data) < length:
        chunk = connection.recv(length - len(data))
        if not chunk:
            raise ConnectionError("Connection closed by the other side")
        data += chunk
    return bytes(data)
