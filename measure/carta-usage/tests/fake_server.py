# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Stands in for a backend in the tests: listens on a port, holds some memory and keeps one core busy."""

import argparse
import socket
import time

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, required=True)
parser.add_argument("--mb", type=int, default=0, help="memory to hold, in MB")
args = parser.parse_args()

held = bytearray(args.mb * 2**20)
for offset in range(0, len(held), 4096):
    held[offset] = 1  # touch every page, so that it is resident
server = socket.create_server(("127.0.0.1", args.port))
while True:
    end = time.monotonic() + 0.05
    while time.monotonic() < end:
        pass
    time.sleep(0.001)
