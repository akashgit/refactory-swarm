"""Swarm Refactory.

Pin native thread pools to one thread before numpy/scipy load. The run controller scores
candidates in-process (e.g. numpy.convolve on N up to 200k for C2), and an unpinned OpenBLAS starts
one busy-waiting thread per core: on a 140-core node nine controllers used all 140 cores, starving
the time-bounded candidate programs (2.6x less CPU each) and inflating machine load. Candidate
programs get the same limits from the sandbox environment.
"""

import os as _os

for _var in ("OPENBLAS_NUM_THREADS", "OMP_NUM_THREADS", "MKL_NUM_THREADS",
             "VECLIB_MAXIMUM_THREADS", "NUMEXPR_NUM_THREADS"):
    _os.environ.setdefault(_var, "1")


def hello() -> str:
    return "Hello from swarm!"
