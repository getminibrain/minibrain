import signal

from minibrain.worker import OUT_OF_MEMORY, failure_from


def test_a_job_the_system_kills_says_it_ran_out_of_memory_and_is_not_retried() -> None:
    assert failure_from([], -signal.SIGKILL) == (OUT_OF_MEMORY, False, None)


def test_any_other_exit_keeps_its_code_and_is_retried() -> None:
    assert failure_from([], 1) == ("exited with code 1", True, None)
