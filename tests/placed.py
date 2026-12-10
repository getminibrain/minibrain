from minibrain.models.trial_placements import place
from tests.conftest import Harness


def place_trial(harness: Harness, key: str, pool: str) -> None:
    with harness.sessions() as session:
        place(session, key, pool)
        session.commit()
