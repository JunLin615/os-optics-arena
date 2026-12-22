"""OS Eval: the official, reproducible evaluator of OS Optics Arena.

OS Eval reads a native OS Optics Project and a versioned challenge, recomputes every physical quantity with the
pinned OS Optics Engine, applies the challenge's OSDES scoring recipe and writes a structured result. It never reads a
score, metric or target that a submission states about itself.

Layers (kept separate so Gym can reuse the lower ones without competition policy):

* ``intake`` / ``geometry``: read and check a submitted Project, extract its lens geometry;
* ``engine`` / ``optics``: Engine ray traces and the optical metrics computed from them;
* ``cost``, ``tolerance``, ``dfx``: engineering models;
* ``scoring``: hard constraints, component utilities and the weighted total;
* ``evaluate``: the result document and its readable form.
"""

__version__ = "0.1.0.dev0"
EVALUATOR_NAME = "os-eval"
