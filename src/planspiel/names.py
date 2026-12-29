"""
Task names of a world's graph - one rule for every role, used by the builders and the readers alike.

Gleitzeit names a task by `^[A-Za-z0-9_][A-Za-z0-9_-]*$` and requires explicit names to be unique in the graph;
it adds the loop iteration and the map index itself (`advance#3`, `model-s7-patient#3[0]`). Per moment:

    due / due-<tok>                  the due items of a role (a single-role world keeps `due`)
    decide / decide_<role>           a scripted role's map: the 0.5.4 name, wherever it is valid for Gleitzeit
    scripted-<tok>                   ... otherwise (a dot, a space, non-ASCII text in the role)
    model-<tok>                      a model role's map; in its body, per item:
      prompt-<tok>, form-<tok>       the request text and the item's answer form
      agent-<tok>                    gz.model_decision - its steps agent-<tok>_request, _model, _read, _check
      bind-<tok>                     the decision as the engine receives it
    advance                          the engine (unchanged)

The role token is injective: `s<len>-<role>` for a role of [A-Za-z0-9_] only, else `h<len>-<hex of its UTF-8
bytes>`. The family letter separates the forms, and the length fixes where the role ends, so no suffix can be
read as part of another role (`red` and `red_model` never collide). No name holds an index or a counter: a role
inserted earlier changes no other role's names, in initial and restored worlds and in replays.

A role's name is at most MAX_ROLE_BYTES (64) UTF-8 bytes - a stated limit, refused before anything is built.

Readers accept both generations: the 0.5.4 names (a model map `decide` with `agent#k[i]` and `read_action#k[i]`,
records the 0.5.4 decision form made - historical, never made again) and these. Historical records are never
rewritten.
"""
import re
from typing import Optional

GLEITZEIT_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_-]*$")    # Gleitzeit's task-name rule
WORD = re.compile(r"[A-Za-z0-9_]+")
MAX_ROLE_BYTES = 64

# the readers: an instance is <name>#<iteration>[<item>]
MODEL_CALL_0_5_4 = re.compile(r"^agent#\d+\[\d+\]$")                                   # 0.5.4: gz.ollama
DECISION_FORM_0_5_4 = re.compile(r"^(agent|read_action)#\d+\[\d+\]$")                 # the 0.5.4 decision form
_INSTANCE = re.compile(r"^(?P<name>.+)#\d+\[\d+\]$")
_TOKEN = re.compile(r"^(?P<family>[a-z]+)-(?P<form>[sh])(?P<length>\d+)-(?P<rest>.*)$")


def _token_family(name: str):
    """(family, step suffix) of a name built from a role token, read by the token's length - so `agent-s9-red_model`
    (role red_model's decision) and `agent-s3-red_model` (role red's model step) are told apart - or None."""
    m = _TOKEN.match(name)
    if not m:
        return None
    n, rest = int(m["length"]), m["rest"]
    return (m["family"], rest[n:]) if len(rest) >= n else None


def decision_instance(task: str) -> Optional[str]:
    """The kind of decision a task instance is - 'model' (0.5.5: agent-<tok>#k[i]; 0.5.4: agent#k[i]) or
    'scripted' (decide#k[i], decide_<role>#k[i], scripted-<tok>#k[i]) - or None: an intermediate step of a model
    decision (_request, _model, _read, _check, prompt, form, bind, 0.5.4's read_action), a map's collector, or
    another task. Exactly one task per logical decision is a decision instance."""
    m = _INSTANCE.match(task)
    if not m:
        return None
    name = m["name"]
    if name == "agent":
        return "model"
    if name == "decide" or (name.startswith("decide_") and GLEITZEIT_NAME.fullmatch(name)):
        return "scripted"
    parsed = _token_family(name)
    if parsed == ("agent", ""):
        return "model"
    if parsed == ("scripted", ""):
        return "scripted"
    return None


def role_problem(role: str) -> Optional[str]:
    if not isinstance(role, str) or not role:
        return f"role {role!r}: a role needs a name"
    size = len(role.encode("utf-8"))
    if size > MAX_ROLE_BYTES:
        return (f"role {role!r}: {size} UTF-8 bytes - a role's name is at most {MAX_ROLE_BYTES} UTF-8 bytes "
                "(its task names derive from it)")
    return None


def deciding_roles_problem(engine) -> Optional[str]:
    """The stated limit over a scenario's deciding roles (informants, which do not decide, are not limited)."""
    from .scenarios import deciding
    for role in deciding(engine):
        problem = role_problem(role)
        if problem:
            return problem
    return None


def tok(role: str) -> str:
    problem = role_problem(role)
    if problem:
        raise ValueError(problem)
    if WORD.fullmatch(role):
        return f"s{len(role)}-{role}"
    raw = role.encode("utf-8").hex()
    return f"h{len(raw)}-{raw}"


def due(role: str, cast: bool) -> str:
    return f"due-{tok(role)}" if cast else "due"


def scripted_map(role: str, cast: bool) -> str:
    """`decide` (one role) or `decide_<role>` (a cast) where Gleitzeit accepts it - the 0.5.4 names, hyphenated
    roles included - else the encoded family `scripted-<tok>`."""
    if not cast:
        return "decide"
    tok(role)                                          # the role limit applies to every role
    old = f"decide_{role}"
    return old if GLEITZEIT_NAME.fullmatch(old) else f"scripted-{tok(role)}"


def model_map(role: str) -> str:
    return f"model-{tok(role)}"


def prompt(role: str) -> str:
    return f"prompt-{tok(role)}"


def form(role: str) -> str:
    return f"form-{tok(role)}"


def decision(role: str) -> str:
    """gz.model_decision's name: its five steps are <this>_request, _model, _read, _check and <this>."""
    return f"agent-{tok(role)}"


def bind(role: str) -> str:
    return f"bind-{tok(role)}"
