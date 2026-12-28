"""Paired deterministic threshold discovery, no network or persisted user state."""

from random import Random

from agh_cgk.exploration import adaptive_point, next_point, transitions


def cost(limits, mode, high=1024):
    histories = []
    for index, limit in enumerate(limits):
        points = {}
        while not transitions(points):
            if mode == "adaptive":
                result = adaptive_point(points, 1, high, histories)
            else:
                result = next_point(points, 1, high, histories if mode else ())
            if not result or result[0] in points:
                raise RuntimeError("stalled before finding the change")
            value = result[0]
            points[value] = value <= limit
        if transitions(points) != [limit]:
            raise RuntimeError("incorrect boundary")
        histories.append((str(index), points))
    return sum(len(history) for _, history in histories)


def compare(cases):
    rows = [tuple(cost(case, mode) for mode in (False, True, "adaptive")) for case in cases]
    return {
        "runs": len(rows),
        "calls": [sum(row[i] for row in rows) for i in range(3)],
        "worse_than_independent": [sum(row[i] > row[0] for row in rows) for i in (1, 2)],
    }


def held_out():
    rng = Random(20261230)
    for _ in range(100):
        independent = rng.sample(range(1, 1024), 6)
        repeated = rng.choices(independent[:2], k=6)
        mixed = [rng.choice(independent[:2]) if rng.random() < 0.5 else x for x in independent]
        yield independent, repeated, mixed


if __name__ == "__main__":
    for case in ((120, 460, 820), (256, 256, 256), (1, 2, 3)):
        print(case, compare([case]))
    distinct, shared, mixed = zip(*held_out(), strict=True)
    print("Distinct", compare(distinct))
    print("Shared", compare(shared))
    print("Mixed", compare(mixed))
