from release.snapshots import playable_entries
from show.display_log import DisplayFact
from show.session import ShowSession


def is_display_complete(session: ShowSession, snapshot,
                        facts: tuple[DisplayFact, ...]) -> bool:
    playable = playable_entries(snapshot)
    if session.release != snapshot.release or session.position != len(playable):
        return False
    if len(facts) != len(playable):
        return False
    expected = tuple(
        DisplayFact(session.show, sequence, entry)
        for sequence, entry in enumerate(playable, start=1)
    )
    return all(
        fact.show == session.show
        and fact.display_seq == wanted.display_seq
        and fact.entry == wanted.entry
        # Bilingual groups must check both actually adopted source routes.
        and fact.frozen_identity() == wanted.frozen_identity()
        for fact, wanted in zip(facts, expected)
    )
