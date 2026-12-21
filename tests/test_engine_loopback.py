import ipaddress
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import pytest

from minibrain.base_models import QWEN3_0_6B, BaseModelSpec
from minibrain.serve.openai_server import LOOPBACK_ENV
from minibrain.serve.sglang_backend import SglangBackend, StoreHosts
from minibrain.serve.vllm_backend import VllmBackend

RANK = """
import sys, time
import torch.distributed as dist
dist.init_process_group("gloo", init_method=sys.argv[1], rank=int(sys.argv[2]), world_size=2)
dist.barrier()
print("joined", flush=True)
time.sleep(30)
"""


def sglang_at(_spec: BaseModelSpec, port: int) -> list[str]:
    return ["sglang", str(port)]


def loopback(address: str) -> bool:
    return ipaddress.ip_address(address.split("%", 1)[0]).is_loopback


def listening(pid: int) -> list[str]:
    found = psutil.Process(pid).net_connections(kind="tcp")
    return [item.laddr.ip for item in found if item.status == psutil.CONN_LISTEN]


def test_sglang_starts_with_its_rendezvous_and_collective_sockets_on_loopback(tmp_path: Path) -> None:
    backend = SglangBackend(lambda _artifact: tmp_path, command=sglang_at)
    assert "--dist-init-addr" not in backend.launched(QWEN3_0_6B, 9000)
    assert backend.server_environment(9000) | LOOPBACK_ENV == backend.server_environment(9000)
    stores = StoreHosts()
    backend = SglangBackend(lambda _artifact: tmp_path, command=sglang_at, stores=stores)
    command = backend.launched(QWEN3_0_6B, 9000)
    address = command[command.index("--dist-init-addr") + 1]
    host, _, port = address.partition(":")
    environment = backend.server_environment(9000)
    assert host == "127.0.0.1" and stores.ports[9000] == ("sglang", int(port))
    assert {"NCCL_SOCKET_IFNAME": "lo", "GLOO_SOCKET_IFNAME": "lo"}.items() <= environment.items()
    assert {"TORCHELASTIC_USE_AGENT_STORE": "True", "MASTER_ADDR": "127.0.0.1", "MASTER_PORT": port}.items() <= (
        environment.items()
    )
    backend.close()


def test_vllm_is_told_to_use_loopback_for_its_own_sockets(tmp_path: Path) -> None:
    backend = VllmBackend(lambda _artifact: tmp_path)
    environment = backend.server_environment(tmp_path / "vllm.sock")
    backend.close()
    assert {"VLLM_HOST_IP": "127.0.0.1", "VLLM_LOOPBACK_IP": "127.0.0.1", "NCCL_SOCKET_IFNAME": "lo"}.items() <= (
        environment.items()
    )


@pytest.mark.skipif(sys.platform not in ("linux", "darwin"), reason="loopback interface names")
def test_the_ranks_of_a_tensor_parallel_engine_rendezvous_on_a_loopback_store_and_host_none(tmp_path: Path) -> None:
    stores = StoreHosts(seconds=60)
    port = stores.claim(1, sys.executable)
    stores.start(1)
    ranks: list[subprocess.Popen[str]] = []
    try:
        assert listening(stores.running[1].pid) == ["127.0.0.1"]
        interface = "lo" if sys.platform == "linux" else "lo0"
        environment = dict(os.environ) | stores.environment(1) | {"GLOO_SOCKET_IFNAME": interface}
        for rank in (0, 1):
            command = [sys.executable, "-c", RANK, f"tcp://127.0.0.1:{port}", str(rank)]
            ranks.append(subprocess.Popen(command, env=environment, stdout=subprocess.PIPE, text=True))
        for process in ranks:
            assert process.stdout is not None and process.stdout.readline().strip() == "joined"
        time.sleep(0.5)
        for process in ranks:
            assert all(loopback(address) for address in listening(process.pid))
    finally:
        for process in ranks:
            process.kill()
            process.wait()
        stores.close()
    assert stores.running == {}
