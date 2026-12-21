# This file is part of the CARTA Image Viewer: https://github.com/CARTAvis/carta-tools
# Copyright 2026- Academia Sinica Institute of Astronomy and Astrophysics (ASIAA),
# Associated Universities, Inc. (AUI) and the Inter-University Institute for Data Intensive Astronomy (IDIA)
# SPDX-License-Identifier: GPL-3.0-or-later

"""Stands in for a backend in the tests: listens on a port, holds some memory and keeps one core busy."""

import argparse
import os
import socket
import time
from datetime import UTC, datetime

parser = argparse.ArgumentParser()
parser.add_argument("--port", type=int, required=True)
parser.add_argument("--mb", type=int, default=0, help="memory to hold, in MB")
parser.add_argument("--read", help="read this file over and over")
parser.add_argument("--exit-after", type=float, default=float("inf"), help="crash after this many seconds")
args = parser.parse_args()

held = bytearray(args.mb * 2**20)
for offset in range(0, len(held), 4096):
    held[offset] = 1  # touch every page, so that it is resident
server = socket.create_server(("127.0.0.1", args.port))
start = time.monotonic()
if args.read:
    time.sleep(1)  # let the recording start
    # The lines of a CARTA backend with --log_protocol_messages, --log_performance and --verbosity 5
    now = f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S.%f}"[:-3]
    print(f"[{now}Z] [CARTA] [debug] [protocol] <== OPEN_FILE")
    print(
        f"[{now}Z] [debug] [performance] Load 4096x4096 image Z 0 pol. 0 to cache in 12.500 ms at 1342.2 MPix/s",
        flush=True,
    )
while True:
    if args.read:
        with open(args.read, "rb", buffering=0) as file:
            while file.read(2**20):
                pass
    end = time.monotonic() + 0.05
    while time.monotonic() < end:
        pass
    if time.monotonic() - start > args.exit_after:
        os._exit(9)
    time.sleep(0.001)
