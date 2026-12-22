#!/usr/bin/env python3
"""Finite independent scan of witness equations; bounds are explicit, not inferred."""
from itertools import product


sets = {'LG': [(14,2,4),(23,4,3),(24,4,4)],
        'MX': [(44,8,4),(24,4,4),(58,11,3)]}
bounds = (range(1, 21), range(-100, 101), range(1, 51)) # stride, offset, width
for country, rows in sets.items():
    fits = [[] for _ in range(4)]
    for s, d, w in product(*bounds):
        ok = [i*s+d == j*w+k and k < w for i,j,k in rows]
        if all(ok): fits[0].append((s,d,w))
        for omitted in range(3):
            if all(ok[n] for n in range(3) if n != omitted):
                fits[omitted+1].append((s,d,w))
    assert fits[0] == [(1,0,5)]
    print(country, 'all', fits[0])
    for n, alternatives in enumerate(fits[1:]):
        print(' omit', n+1, 'count', len(alternatives), 'examples', alternatives[:4])
