"""Workflow-Engine von knowledge-workflows (Spec 01 und 02 in KRW-Workflows).

Python ab 3.9, nur Standardbibliothek. Aufruf über die Hülle commands/workflow:
    aibos --run workflow start|event|status ...
"""

import argparse
import datetime
import json
import os
import re
import sys

ENGINE = "workflow"
NAME_RE = re.compile(r"^[\w-]+$")
SHORT_RE = re.compile(r"^[a-z]{1,8}$")
YAML11_BOOLS = ("yes", "no", "on", "off")  # PyYAML liest sie als Wahrheitswerte (Spec 01)


class Fail(Exception):
    """Aufruf falsch oder Definition ungültig: Exit 2."""


class Rejected(Exception):
    """Event abgelehnt: Exit 1."""


# ---------------------------------------------------------------- YAML-Untermenge (Spec 01)

def _strip_comment(text):
    quote = None
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "\"'":
            quote = ch
        elif ch == "#" and (i == 0 or text[i - 1] in " \t"):
            return text[:i].rstrip()
    return text.rstrip()


def _split_key(text):
    """Teilt 'key: rest' außerhalb von Anführungszeichen und Klammern; None, wenn kein Paar."""
    quote = None
    depth = 0
    for i, ch in enumerate(text):
        if quote:
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "[{":
            depth += 1
        elif ch in "]}":
            depth -= 1
        elif ch == ":" and depth == 0 and (i + 1 == len(text) or text[i + 1] == " "):
            return text[:i].strip(), text[i + 1:].strip()
    return None


def _split_flow(body, lineno):
    items, cur, quote = [], "", None
    for ch in body:
        if quote:
            cur += ch
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
            cur += ch
        elif ch in "[]{}":
            raise Fail("line %d: nested flow collections are not allowed" % lineno)
        elif ch == ",":
            items.append(cur.strip())
            cur = ""
        else:
            cur += ch
    if cur.strip():
        items.append(cur.strip())
    return items


def _scalar(text, lineno):
    if text == "":
        return None
    if text[0] in "\"'":
        if len(text) < 2 or text[-1] != text[0]:
            raise Fail("line %d: unterminated quote" % lineno)
        inner = text[1:-1]
        if text[0] == '"':
            return inner.replace('\\"', '"').replace("\\\\", "\\")
        return inner.replace("''", "'")
    if text.lower() in YAML11_BOOLS:
        raise Fail("line %d: %s must be quoted (YAML 1.1 reads it as a boolean)" % (lineno, text))
    if text in ("true", "True"):
        return True
    if text in ("false", "False"):
        return False
    if text in ("null", "~", "Null"):
        return None
    if re.match(r"^-?\d+$", text):
        return int(text)
    if text[0] in "&*!|>%@`":
        raise Fail("line %d: not in the YAML subset: %s" % (lineno, text))
    return text


def _inline(text, lineno):
    if text.startswith("["):
        if not text.endswith("]"):
            raise Fail("line %d: unterminated [" % lineno)
        items = _split_flow(text[1:-1], lineno)
        for x in items:
            if "?" in x and x[:1] not in "\"'":
                raise Fail("line %d: %s must be quoted in a flow collection" % (lineno, x))
        return [_scalar(x, lineno) for x in items]
    if text.startswith("{"):
        if not text.endswith("}"):
            raise Fail("line %d: unterminated {" % lineno)
        result = {}
        for part in _split_flow(text[1:-1], lineno):
            pair = _split_key(part)
            if pair is None:
                raise Fail("line %d: expected key: value in {…}" % lineno)
            result[_scalar(pair[0], lineno)] = _scalar(pair[1], lineno)
        return result
    return _scalar(text, lineno)


def parse_yaml(source):
    """Liest die YAML-Untermenge aus Spec 01; mit PyYAML, wenn vorhanden."""
    lines = []
    for n, raw in enumerate(source.splitlines(), 1):
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise Fail("line %d: tab in indentation" % n)
        if raw.strip() == "---":
            raise Fail("line %d: several documents are not allowed" % n)
        text = _strip_comment(raw)
        if text.strip():
            lines.append([n, len(text) - len(text.lstrip()), text.strip()])
    if not lines:
        return None
    pos = [0]

    def block(indent):
        n, ind, text = lines[pos[0]]
        if text == "-" or text.startswith("- "):
            return seq(indent)
        return mapping(indent)

    def mapping(indent):
        result = {}
        while pos[0] < len(lines):
            n, ind, text = lines[pos[0]]
            if ind < indent:
                break
            if ind > indent:
                raise Fail("line %d: unexpected indentation" % n)
            if text == "-" or text.startswith("- "):
                break
            pair = _split_key(text)
            if pair is None:
                raise Fail("line %d: expected key: value" % n)
            key = _scalar(pair[0], n)
            if key in result:
                raise Fail("line %d: duplicate key %s" % (n, key))
            pos[0] += 1
            if pair[1]:
                result[key] = _inline(pair[1], n)
            elif pos[0] < len(lines) and lines[pos[0]][1] > indent:
                result[key] = block(lines[pos[0]][1])
            elif pos[0] < len(lines) and lines[pos[0]][1] == indent and (
                lines[pos[0]][2] == "-" or lines[pos[0]][2].startswith("- ")
            ):
                result[key] = seq(indent)
            else:
                result[key] = None
        return result

    def seq(indent):
        result = []
        while pos[0] < len(lines):
            n, ind, text = lines[pos[0]]
            if ind != indent or not (text == "-" or text.startswith("- ")):
                if ind > indent:
                    raise Fail("line %d: unexpected indentation" % n)
                break
            rest = text[1:].strip()
            if not rest:
                pos[0] += 1
                if pos[0] < len(lines) and lines[pos[0]][1] > indent:
                    result.append(block(lines[pos[0]][1]))
                else:
                    result.append(None)
            elif not rest.startswith(("[", "{", "\"", "'")) and _split_key(rest) is not None:
                inner = indent + (len(text) - len(rest))
                lines[pos[0]] = [n, inner, rest]
                result.append(mapping(inner))
            else:
                pos[0] += 1
                result.append(_inline(rest, n))
        return result

    value = block(lines[0][1])
    if pos[0] < len(lines):
        raise Fail("line %d: unexpected content" % lines[pos[0]][0])
    return value


def load_yaml(path):
    with open(path, encoding="utf-8") as f:
        source = f.read()
    try:
        import yaml  # noqa: F401  (PyYAML, wenn vorhanden)
    except ImportError:
        return parse_yaml(source)
    parse_yaml(source)  # die Untermenge gilt auch mit PyYAML
    return yaml.safe_load(source)


# ---------------------------------------------------------------- Definition (Spec 01)

KINDS = ("step", "decide", "loop", "group", "call")
NODE_KEYS = {
    "step": {"lead", "description", "event", "guard", "steps", "when"},
    "decide": {"lead", "description", "events", "when"},
    "loop": {"description", "until", "do", "when"},
    "group": {"description", "do", "when"},
    "call": {"description", "workflow", "when"},
}
NODE_LEADS = ("user", "assistant")
MOVES = ("next", "exit", "repeat", "end")
MOVE_KEYS = ("exit", "repeat", "call")


def _event_name(name, where):
    name = str(name)
    if not NAME_RE.match(name) or name != name.lower():
        raise Fail("%s: invalid event name %s (lowercase letters, digits and -)" % (where, name))
    return name


def _guard(value, where, key):
    if value is None:
        return
    if not isinstance(value, str) or not value.lstrip("!"):
        raise Fail("%s: %s must be the name of a context key" % (where, key))


def _move(raw, where):
    """Fortgang eines Events (Spec 01, Fortgang) als (art, ziel)."""
    if isinstance(raw, str) and raw in MOVES:
        return raw, None
    if isinstance(raw, dict) and len(raw) == 1:
        (key, value), = raw.items()
        if key in MOVE_KEYS and isinstance(value, str) and value:
            return key, value
    raise Fail("%s: a move is next, exit, repeat, end or {exit|repeat|call: name}" % where)


def _node(node, where, loops, info):
    if not isinstance(node, dict) or not node:
        raise Fail("%s: a node is a mapping" % where)
    kind = next(iter(node))
    if kind not in KINDS:
        raise Fail("%s: the first key of a node is its kind (%s), not %s" % (where, ", ".join(KINDS), kind))
    name = node[kind]
    if name is None or isinstance(name, (dict, list)) or str(name) == "":
        raise Fail("%s: %s needs a name" % (where, kind))
    name = str(name)
    node[kind] = name
    where = "%s / %s" % (where, name)
    unknown = set(node) - {kind} - NODE_KEYS[kind]
    if unknown:
        raise Fail("%s: unknown keys %s" % (where, ", ".join(sorted(unknown))))
    _guard(node.get("when"), where, "when")
    if "lead" in node and node["lead"] not in NODE_LEADS:
        raise Fail("%s: lead must be user or assistant" % where)
    if kind == "step":
        if not node.get("event"):
            raise Fail("%s: a step needs an event" % where)
        node["event"] = _event_name(node["event"], where)
        _guard(node.get("guard"), where, "guard")
        steps = node.get("steps")
        if steps is not None and (not isinstance(steps, list) or not all(isinstance(x, str) for x in steps)):
            raise Fail("%s: steps is a list of texts" % where)
    elif kind == "decide":
        events = node.get("events")
        if not isinstance(events, dict) or not events:
            raise Fail("%s: a decide needs events" % where)
        for event, raw in events.items():
            ev = _event_name(event, where)
            art, target = _move(raw, "%s, event %s" % (where, ev))
            if art in ("exit", "repeat"):
                if not loops:
                    raise Fail("%s, event %s: %s outside of a loop" % (where, ev, art))
                if target is None:
                    loop = loops[-1]
                else:
                    found = [l for l in loops if l["loop"] == target]
                    if not found:
                        raise Fail("%s, event %s: loop %s does not enclose this node" % (where, ev, target))
                    loop = found[-1]
                    info["referenced"].add(target)
                if art == "exit":
                    info["exits"].setdefault(id(loop), set()).add(ev)
    elif kind == "call":
        target = node.get("workflow", name)
        if not isinstance(target, str) or not target:
            raise Fail("%s: workflow must be a name" % where)
    if kind in ("loop", "group"):
        if kind == "loop":
            info["loop_names"].append(name)
        _seq(node.get("do"), where, loops + [node] if kind == "loop" else loops, info)
        if kind == "loop" and node.get("until") is not None:
            until = _event_name(node["until"], where)
            if until not in info["exits"].get(id(node), set()):
                raise Fail("%s: until %s is not an exit of this loop" % (where, until))
    return name


def _seq(nodes, where, loops, info):
    if not isinstance(nodes, list) or not nodes:
        raise Fail("%s: do must be a non-empty list" % where)
    names = set()
    for i, node in enumerate(nodes, 1):
        name = _node(node, "%s [%d]" % (where, i), loops, info)
        if name in names:
            raise Fail("%s: two siblings are named %s" % (where, name))
        names.add(name)


def validate(defn, path):
    """Prüft eine Definition im Baumformat (Spec 01; Spec 02, § 3)."""
    if not isinstance(defn, dict):
        raise Fail("%s: not a mapping" % path)
    if "states" in defn or "initial" in defn:
        raise Fail("%s: flat state machine (0.1.0); write the definition as a tree (Spec 01)" % path)
    for key in ("workflow", "short", "do"):
        if key not in defn:
            raise Fail("%s: missing key %s" % (path, key))
    unknown = set(defn) - {"workflow", "short", "title", "context", "do"}
    if unknown:
        raise Fail("%s: unknown keys %s" % (path, ", ".join(sorted(unknown))))
    if not SHORT_RE.match(str(defn["short"])):
        raise Fail("%s: short must be 1-8 lowercase letters" % path)
    if defn.get("context") is not None and not isinstance(defn["context"], dict):
        raise Fail("%s: context must be a mapping" % path)
    info = {"exits": {}, "referenced": set(), "loop_names": []}
    _seq(defn["do"], path, [], info)
    for name in sorted(info["referenced"]):
        if info["loop_names"].count(name) > 1:
            raise Fail("%s: loop %s is referenced by name but not unique" % (path, name))
    return defn


# ---------------------------------------------------------------- Projekt und Dateien (Spec 02)

def project_dir():
    return os.path.abspath(os.environ.get("AIBOS_PROJECT") or os.getcwd())


def workflow_root(project):
    return os.path.join(project, ".aibos", "workflow")


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def find_definition(project, name, given):
    if given:
        path = given if os.path.isabs(given) else os.path.join(project, given)
        if not os.path.isfile(path):
            raise Fail("definition not found: %s" % given)
        return os.path.abspath(path)
    d = project
    while True:
        cand = os.path.join(d, "@", "@!Package", name, "workflow.yaml")
        if os.path.isfile(cand):
            return cand
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    raise Fail("no workflow.yaml for %s in the chain of %s" % (name, project))


def load_definition(path):
    return validate(load_yaml(path), path)


def definition_version(path):
    manifest = os.path.join(os.path.dirname(path), "manifest.yaml")
    try:
        data = load_yaml(manifest)
    except (OSError, Fail):
        return "dev"
    version = data.get("version") if isinstance(data, dict) else None
    return str(version) if version is not None else "dev"


def rel(project, path):
    path = os.path.abspath(path)
    if path.startswith(project + os.sep):
        return os.path.relpath(path, project)
    return path


def write_json(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def append_event(inst_dir, line):
    with open(os.path.join(inst_dir, "events.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")


def read_state(inst_dir):
    with open(os.path.join(inst_dir, "state.json"), encoding="utf-8") as f:
        return json.load(f)


def all_instances(project):
    root = workflow_root(project)
    result = []
    if os.path.isdir(root):
        for name in sorted(os.listdir(root)):
            p = os.path.join(root, name, "state.json")
            if os.path.isfile(p):
                result.append(read_state(os.path.join(root, name)))
    return result


def new_id(project, short):
    day = datetime.date.today().isoformat()
    root = workflow_root(project)
    n = 1
    while os.path.exists(os.path.join(root, "%s-%s-%02d" % (short, day, n))):
        n += 1
    return "%s-%s-%02d" % (short, day, n)


def parse_json_arg(value, option):
    if value is None:
        return None
    try:
        data = json.loads(value)
    except ValueError:
        raise Fail("%s is not valid JSON" % option)
    if not isinstance(data, dict):
        raise Fail("%s must be a JSON object" % option)
    return data


def choose_instance(project, given):
    if given:
        d = os.path.join(workflow_root(project), given)
        if not os.path.isfile(os.path.join(d, "state.json")):
            raise Fail("no instance %s" % given)
        return d
    active = [s["id"] for s in all_instances(project) if s.get("status") == "active"]
    if len(active) == 1:
        return os.path.join(workflow_root(project), active[0])
    if not active:
        raise Fail("no active instance; use --instance")
    raise Fail("several active instances: %s; use --instance" % ", ".join(active))


def guard_ok(guard, context):
    if not guard:
        return True
    negate = guard.startswith("!")
    key = guard[1:] if negate else guard
    value = context.get(key)
    present = value not in (None, "", False, 0, [], {})
    return not present if negate else present


def enter(defn, state, target):
    state["state"] = target
    if defn["states"][target].get("final"):
        state["status"] = "done"


def run_always(defn, state, inst_dir, args, t, lines):
    """Übergänge ohne Event (Spec 02, § 6); höchstens 20 hintereinander."""
    for _ in range(20):
        if state["status"] != "active":
            return
        current = state["state"]
        for tr in defn["states"][current].get("always", []):
            if guard_ok(tr.get("guard"), state["context"]):
                if tr["target"].startswith("workflow:"):
                    raise Fail("always to another workflow is not supported in this candidate")
                enter(defn, state, tr["target"])
                append_event(inst_dir, {
                    "t": t, "event": None, "from": current, "to": tr["target"],
                    "action": tr.get("action"), "data": None,
                    "actor": args.actor, "session": args.session,
                })
                lines.append("=> %s: %s --(always)--> %s" % (state["id"], current, tr["target"]))
                break
        else:
            return
    raise Fail("more than 20 transitions without event in a row (loop in the definition?)")


def inst_dir_of(project, inst):
    return os.path.join(workflow_root(project), inst)


def resume_parent(project, child, t, args, lines):
    """Ein Kind-Lauf ist beendet: der wartende Eltern-Lauf läuft weiter (Spec 02, § 5)."""
    parent_id = child.get("parent")
    if not parent_id:
        return
    pdir = inst_dir_of(project, parent_id)
    if not os.path.isfile(os.path.join(pdir, "state.json")):
        return
    parent = read_state(pdir)
    if parent["status"] != "waiting":
        return
    others = [c for c in parent.get("children", []) if c != child["id"]]
    for c in others:
        cdir = inst_dir_of(project, c)
        if os.path.isfile(os.path.join(cdir, "state.json")) and read_state(cdir)["status"] != "done":
            return
    parent["status"] = "active"
    parent["updated"] = t
    append_event(pdir, {
        "t": t, "event": None, "from": parent["state"], "to": parent["state"], "action": None,
        "data": None, "actor": args.actor, "session": args.session, "child": child["id"],
    })
    write_json(os.path.join(pdir, "state.json"), parent)
    lines.append("=> %s: active again in %s (child %s done)" % (parent_id, parent["state"], child["id"]))


def switch(project, state, target, t, args, lines):
    """Übergang workflow:<name> (Spec 01, Wechsel): Rückkehr zum Eltern-Lauf oder Warten."""
    name = target[len("workflow:"):]
    parent_id = state.get("parent")
    if parent_id:
        pdir = inst_dir_of(project, parent_id)
        if os.path.isfile(os.path.join(pdir, "state.json")) and read_state(pdir)["workflow"] == name:
            state["status"] = "done"
            lines.append("=> %s: done, back to %s" % (state["id"], parent_id))
            return
    state["status"] = "waiting"
    lines.append("=> %s waits; start the next run with: aibos --run workflow start %s --parent %s"
                 % (state["id"], name, state["id"]))


def instance_definition(project, state):
    path = state["definition"]
    if not os.path.isabs(path):
        path = os.path.join(project, path)
    return load_definition(path)


# ---------------------------------------------------------------- Unterbefehle

# 0.2.0 T1: Definitionen im Baumformat werden gelesen und geprüft; die Ausführung folgt mit T2 (KRW Memo 23).
NOT_YET = "executing a tree follows in knowledge-workflows 0.2.0 T2; this candidate validates definitions only"

def cmd_start(args):
    project = project_dir()
    path = find_definition(project, args.workflow, args.definition)
    defn = load_definition(path)
    if defn["workflow"] != args.workflow:
        raise Fail("definition is for %s, not %s" % (defn["workflow"], args.workflow))
    raise Fail(NOT_YET)
    data = parse_json_arg(args.input, "--input")
    parent = None
    if args.parent:
        pdir = inst_dir_of(project, args.parent)
        if not os.path.isfile(os.path.join(pdir, "state.json")):
            raise Fail("no instance %s" % args.parent)
        parent = read_state(pdir)
        if parent["status"] not in ("active", "waiting"):
            raise Fail("parent %s is %s" % (args.parent, parent["status"]))
    context = dict(defn.get("context") or {})
    context.update(data or {})
    inst = new_id(project, defn["short"])
    inst_dir = os.path.join(workflow_root(project), inst)
    os.makedirs(inst_dir)
    t = now()
    state = {
        "id": inst,
        "workflow": defn["workflow"],
        "version": definition_version(path),
        "definition": rel(project, path),
        "state": defn["initial"],
        "status": "active",
        "context": context,
        "parent": args.parent,
        "children": [],
        "created": t,
        "updated": t,
    }
    first = {
        "t": t, "event": "start", "from": None, "to": defn["initial"], "action": None,
        "data": data, "actor": args.actor, "session": args.session,
    }
    if parent:
        first["parent"] = parent["id"]
    append_event(inst_dir, first)
    lines = ["=> %s: %s" % (inst, defn["initial"])]
    if parent:
        pdir = inst_dir_of(project, parent["id"])
        parent["status"] = "waiting"
        parent["children"] = parent.get("children", []) + [inst]
        parent["updated"] = t
        append_event(pdir, {
            "t": t, "event": None, "from": parent["state"], "to": parent["state"], "action": None,
            "data": None, "actor": args.actor, "session": args.session, "child": inst,
        })
        write_json(os.path.join(pdir, "state.json"), parent)
        lines.append("=> %s waits for %s" % (parent["id"], inst))
    run_always(defn, state, inst_dir, args, t, lines)
    write_json(os.path.join(inst_dir, "state.json"), state)
    if state["status"] == "done":
        resume_parent(project, state, t, args, lines)
    print("\n".join(lines))
    return 0


def cmd_status(args):
    project = project_dir()
    instances = all_instances(project)
    chosen = None
    try:
        chosen = choose_instance(project, args.instance)
    except Fail:
        if args.instance:
            raise
    if not args.json:
        if not instances:
            print("=> no instances in %s" % rel(project, workflow_root(project)))
        for s in instances:
            print("%s  %s  %s  %s" % (s["id"], s["workflow"], s["state"], s["status"]))
        return 0
    out = {"instances": [
        {k: s.get(k) for k in ("id", "workflow", "state", "status")} for s in instances
    ]}
    if chosen:
        state = read_state(chosen)
        state["dir"] = chosen
        out["instance"] = state
        out["definition"] = instance_definition(project, state)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_event(args):
    project = project_dir()
    inst_dir = choose_instance(project, args.instance)
    raise Fail(NOT_YET)
    state = read_state(inst_dir)
    defn = instance_definition(project, state)
    data = parse_json_arg(args.data, "--data")
    current = state["state"]
    t = now()
    transitions = defn["states"][current].get("events", {})
    tr = transitions.get(args.name)
    reason = None
    if state["status"] != "active":
        reason = "instance %s is %s" % (state["id"], state["status"])
    elif tr is None:
        allowed = ", ".join(sorted(transitions)) or "none"
        reason = "event %s not allowed in %s (allowed: %s)" % (args.name, current, allowed)
    elif not guard_ok(tr.get("guard"), dict(state["context"], **(data or {}))):
        reason = "event %s in %s: guard %s not satisfied" % (args.name, current, tr["guard"])
    if reason:
        append_event(inst_dir, {
            "t": t, "event": args.name, "from": current, "to": None, "action": None,
            "data": data, "actor": args.actor, "session": args.session,
            "rejected": True, "reason": reason,
        })
        raise Rejected("%s: %s" % (state["id"], reason))
    state["context"].update(data or {})
    lines = ["=> %s: %s --%s--> %s" % (state["id"], current, args.name, tr["target"])]
    if tr["target"].startswith("workflow:"):
        switch(project, state, tr["target"], t, args, lines)
    else:
        enter(defn, state, tr["target"])
    append_event(inst_dir, {
        "t": t, "event": args.name, "from": current, "to": tr["target"],
        "action": tr.get("action"), "data": data,
        "actor": args.actor, "session": args.session,
    })
    run_always(defn, state, inst_dir, args, t, lines)
    state["updated"] = t
    write_json(os.path.join(inst_dir, "state.json"), state)
    if state["status"] == "done":
        resume_parent(project, state, t, args, lines)
    print("\n".join(lines))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="aibos --run workflow")
    sub = parser.add_subparsers(dest="cmd")

    def common(p):
        p.add_argument("--actor", choices=["user", "assistant"])
        p.add_argument("--session")

    p = sub.add_parser("start")
    p.add_argument("workflow")
    p.add_argument("--input")
    p.add_argument("--parent")
    p.add_argument("--definition")
    common(p)
    p = sub.add_parser("event")
    p.add_argument("name")
    p.add_argument("--data")
    p.add_argument("--instance")
    common(p)
    p = sub.add_parser("status")
    p.add_argument("--instance")
    p.add_argument("--json", action="store_true")

    args = parser.parse_args(argv)
    if not args.cmd:
        parser.print_usage(sys.stderr)
        return 2
    try:
        return {"start": cmd_start, "event": cmd_event, "status": cmd_status}[args.cmd](args)
    except Rejected as e:
        print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
        return 1
    except Fail as e:
        print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
