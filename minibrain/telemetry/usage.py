import os

from minibrain.policy import offline_install

TELEMETRY_ENV = "MINIBRAIN_TELEMETRY"
OFF_VALUES = frozenset({"0", "false", "no", "off"})


def usage_statistics_on() -> bool:
    if offline_install():
        return False
    return os.environ.get(TELEMETRY_ENV, "").strip().lower() not in OFF_VALUES
