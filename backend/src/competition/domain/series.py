"""One cyclic series. Every entrant plays once at each starting position."""

from collections import Counter
import random

from competition.domain.model import Competition, CompetitionMatch, CompetitionMatchStatus


def series_groups(team_ids: list[str], size: int, seed: str) -> list[tuple[str, ...]]:
    teams = sorted(team_ids)
    rng = random.Random(seed)
    rng.shuffle(teams)
    n = len(teams)
    width = min(n, size)
    # Choose cyclic offsets spreading pair meetings over different opponents.
    # A shift of this block preserves equal appearances and seat counts.
    offsets = [0]
    distances: Counter[int] = Counter()
    while len(offsets) < width:

        def cost(i: int) -> int:
            extra = Counter(min(abs(i - j), n - abs(i - j)) for j in offsets)
            return sum(
                (2 * distances[d] + count) * count * (2 if d * 2 == n else 1) for d, count in extra.items()
            )

        new = min((i for i in range(n) if i not in offsets), key=cost)
        distances.update(min(abs(new - j), n - abs(new - j)) for j in offsets)
        offsets.append(new)
    return [tuple(teams[(i + offset) % n] for offset in offsets) for i in range(n)]


def match_points(match: CompetitionMatch) -> dict[str, float]:
    """One point per defeated opponent, half a point for each tied opponent."""
    if match.status is not CompetitionMatchStatus.FINISHED:
        return {}
    return {
        team: sum(1 if value > place else 0.5 if value == place else 0
                  for other, value in match.placements_by_team.items() if other != team)
        for team, place in match.placements_by_team.items()
    }


def standings(competition: Competition, *, before_match: str | None = None) -> list[dict]:
    rows: dict[str, dict] = {}
    for round_ in competition.rounds:
        for match in round_.matches:
            points = match_points(match) if before_match is None or match.match_id != before_match else {}
            for team_id in match.team_ids:
                row = rows.setdefault(team_id, dict(team_id=team_id, played=0, points=0.0, score=0.0))
                if team_id not in points:
                    continue
                row["points"] += points[team_id]
                row["played"] += 1
                row["score"] += match.scores_by_team[team_id]
    ordered = sorted(rows.values(), key=lambda r: (-r["points"], -r["score"], r["team_id"]))
    last = None
    for i, row in enumerate(ordered, 1):
        key = row["points"], row["score"]
        if key != last:
            rank = i
            last = key
        row["rank"] = rank
    return ordered
