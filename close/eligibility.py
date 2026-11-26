from release.snapshots import ReleaseSnapshot, playable_entries
from show.display_log import DisplayFact
from show.session import ShowSession


def is_display_complete(session: ShowSession, snapshot: ReleaseSnapshot,
                        facts: tuple[DisplayFact, ...]) -> bool:
    playable = playable_entries(snapshot)
    if session.release != snapshot.release or session.position != len(playable):
        return False
    if len(facts) != len(playable):
        return False
    return all(fact.show == session.show and fact.display_seq == sequence and fact.entry == entry
               for sequence, (fact, entry) in enumerate(zip(facts, playable), start=1))
