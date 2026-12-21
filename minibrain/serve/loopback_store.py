import os
import socket
import sys
import time

from torch.distributed import TCPStore

PARENT_POLL_SECONDS = 1.0


def main() -> None:
    port = int(sys.argv[1])
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.bind(("127.0.0.1", port))
    listener.listen(128)
    store = TCPStore(
        "127.0.0.1", port, None, True, wait_for_workers=False, multi_tenant=False, master_listen_fd=listener.fileno()
    )
    print("ready", flush=True)
    parent = os.getppid()
    while os.getppid() == parent:
        time.sleep(PARENT_POLL_SECONDS)
    del store
    listener.close()


if __name__ == "__main__":
    main()
