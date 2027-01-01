"""Workflow-Engine von knowledge-workflows (Spec 01 und 02 in KRW-Workflows).

Python ab 3.9, nur Standardbibliothek. Aufruf über die Hülle commands/workflow:
    aibos --run workflow start|event|abort|status|tree|init|modes ...
"""

import argparse
import datetime
import json
import os
import re
import subprocess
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
    "step": {"lead", "description", "event", "guard", "steps", "when", "icon"},
    "decide": {"lead", "description", "events", "when", "icon"},
    "loop": {"description", "until", "do", "when", "icon"},
    "group": {"description", "do", "when", "icon"},
    "call": {"description", "workflow", "when", "icon"},
}
BRANCH_KEYS = {"do", "then"}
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
    raise Fail("%s: a move is next, exit, repeat, end, {exit|repeat|call: name} or {do: [...], then: move}" % where)


def is_branch(raw):
    """Zweig eines decide (Spec 01, Bausteine): {do: [...], then: <fortgang>}."""
    return isinstance(raw, dict) and "do" in raw


def event_move(raw, where):
    """Fortgang eines Events; bei einem Zweig der Fortgang nach seinen Kindern (then, Standard next)."""
    if is_branch(raw):
        return _move(raw.get("then", "next"), where)
    return _move(raw, where)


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
    if "icon" in node and (not isinstance(node["icon"], str) or not node["icon"].strip()):
        raise Fail("%s: icon must be a text" % where)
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
            if is_branch(raw):
                unknown = set(raw) - BRANCH_KEYS
                if unknown:
                    raise Fail("%s, event %s: unknown keys %s" % (where, ev, ", ".join(sorted(unknown))))
                _seq(raw["do"], "%s (%s)" % (where, ev), loops, info)
            art, target = event_move(raw, "%s, event %s" % (where, ev))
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
    unknown = set(defn) - {"workflow", "short", "title", "icon", "context", "do"}
    if unknown:
        raise Fail("%s: unknown keys %s" % (path, ", ".join(sorted(unknown))))
    if "icon" in defn and (not isinstance(defn["icon"], str) or not defn["icon"].strip()):
        raise Fail("%s: icon must be a text" % path)  # F44: Symbol des ganzen Workflows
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

def given_project(path):
    """F50: --project für tree und status; der Ordner muss @/ haben."""
    if not path:
        return project_dir()
    d = os.path.abspath(os.path.expanduser(path))
    if not os.path.isdir(os.path.join(d, "@")):
        raise Fail("--project %s is not a project (no @/)" % path)
    return d


def project_dir():
    """Projekt der Session: vom Arbeitsverzeichnis aufwärts der erste Ordner mit @/ (Spec 02, § 2).

    aibos --run setzt AIBOS_PROJECT auf den Masterspace, in dem das Paket geholt ist, etwa die
    Vault-Root; das ist nicht das Projekt der Session (Ticket 2026-12-20-0047). AIBOS_PROJECT gilt
    nur, wenn über dem Arbeitsverzeichnis kein Ordner mit @/ liegt."""
    d = os.path.abspath(os.getcwd())
    while True:
        if os.path.isdir(os.path.join(d, "@")):
            return d
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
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


# ---------------------------------------------------------------- Ausführung des Baums (Spec 02, §§ 6, 7)

MAX_ENTER = 100  # Knoten ohne Event hintereinander (Spec 02, § 6)


def kind_of(node):
    return next(iter(node))


def name_of(node):
    return node[kind_of(node)]


def frame_text(frame):
    if "n" in frame:
        return "%s[%d]" % (frame["node"], frame["n"])
    if "branch" in frame:
        return "%s (%s)" % (frame["node"], frame["branch"])
    return frame["node"]


def path_text(path):
    return " / ".join(frame_text(f) for f in path) if path else "done"


def locate(defn, path):
    """Zu jedem Element des Pfads: (Folge, Index, Knoten)."""
    seq, result = defn["do"], []
    for frame in path:
        for i, node in enumerate(seq):
            if name_of(node) == frame["node"]:
                break
        else:
            raise Fail("path %s does not fit the definition (changed during the run?)" % path_text(path))
        result.append((seq, i, node))
        if "branch" in frame:
            raw = (node.get("events") or {}).get(frame["branch"])
            if not is_branch(raw):
                raise Fail("path %s does not fit the definition (changed during the run?)" % path_text(path))
            seq = raw["do"]
        else:
            seq = node.get("do") or []
    return result


class Run:
    """Ein Schritt der Ausführung: Kontext und die Zeilen fürs Protokoll."""

    def __init__(self, defn, context, t, args):
        self.defn, self.context, self.t, self.args = defn, context, t, args
        self.lines = []
        self.budget = MAX_ENTER

    def log(self, **kw):
        line = {"t": self.t, "event": None, "from": None, "to": None, "move": None, "data": None,
                "actor": self.args.actor, "session": self.args.session}
        line.update(kw)
        self.lines.append(line)

    def tick(self):
        self.budget -= 1
        if self.budget < 0:
            raise Fail("more than %d nodes without event in a row (loop without event in the definition?)" % MAX_ENTER)

    def enter_from(self, seq, i, prefix):
        """Betritt seq ab Index i: ('wait', pfad) oder ('end',), wenn die Folge zu Ende ist."""
        for node in seq[i:]:
            self.tick()
            kind, name = kind_of(node), name_of(node)
            if not guard_ok(node.get("when"), self.context):
                self.log(**{"from": path_text(prefix + [{"node": name}]), "move": "skip"})
                continue
            if kind in ("step", "decide"):
                return ("wait", prefix + [{"node": name}])
            if kind == "call":
                path = prefix + [{"node": name}]
                self.log(**{"from": path_text(path), "to": path_text(path), "move": "call"})
                return ("call", path, node.get("workflow", name))
            if kind == "group":
                r = self.enter_from(node["do"], 0, prefix + [{"node": name}])
                if r[0] != "end":
                    return r
                continue
            n = 1  # loop: hinter dem letzten Kind beginnt sie neu
            while True:
                r = self.enter_from(node["do"], 0, prefix + [{"node": name, "n": n}])
                if r[0] != "end":
                    return r
                n += 1
                self.tick()
        return ("end",)

    def run_from(self, seq, i, prefix):
        """Wie enter_from; hinter dem Ende einer Folge geht es im Umschließenden weiter."""
        while True:
            r = self.enter_from(seq, i, prefix)
            if r[0] != "end":
                return r
            if not prefix:
                return ("done",)
            cseq, cidx, cnode = locate(self.defn, prefix)[-1]
            frame = prefix[-1]
            if kind_of(cnode) == "loop":
                prefix = prefix[:-1] + [{"node": frame["node"], "n": frame["n"] + 1}]
                seq, i = cnode["do"], 0
                self.tick()
            elif "branch" in frame:  # Zweig eines decide zu Ende: es gilt then (Spec 02, § 6)
                art, target = event_move(cnode["events"][frame["branch"]], "event %s" % frame["branch"])
                if art != "next":
                    return self.move(prefix[:-1] + [{"node": frame["node"]}], art, target)
                seq, i, prefix = cseq, cidx + 1, prefix[:-1]
            else:
                seq, i, prefix = cseq, cidx + 1, prefix[:-1]

    def branch(self, path, event):
        """Event mit Zweig am decide am Ende von path: erst die Kinder des Zweigs."""
        prefix = path[:-1] + [{"node": path[-1]["node"], "branch": event}]
        return self.run_from(locate(self.defn, prefix)[-1][2]["events"][event]["do"], 0, prefix)

    def after(self, path):
        """Nächster Knoten nach dem Knoten am Ende von path."""
        seq, idx, _ = locate(self.defn, path)[-1]
        return self.run_from(seq, idx + 1, path[:-1])

    def loop_index(self, path, target):
        levels = locate(self.defn, path)
        for k in range(len(path) - 1, -1, -1):
            node = levels[k][2]
            if kind_of(node) == "loop" and (target is None or name_of(node) == target):
                return k, levels[k]
        raise Fail("no enclosing loop %s at %s" % (target or "", path_text(path)))

    def move(self, path, art, target):
        """Fortgang (Spec 02, § 6) vom aktuellen Knoten aus."""
        if art == "next":
            return self.after(path)
        if art == "end":
            return ("done",)
        if art == "call":
            return ("call", path, target)
        k, (seq, idx, node) = self.loop_index(path, target)
        if art == "exit":
            return self.run_from(seq, idx + 1, path[:k])
        frame = path[k]  # repeat; innere Schleifen beginnen beim nächsten Betreten bei 1
        return self.run_from(node["do"], 0, path[:k] + [{"node": frame["node"], "n": frame["n"] + 1}])


def allowed_events(node):
    if kind_of(node) == "step":
        return [node["event"]]
    if kind_of(node) == "decide":
        return list(node["events"])
    return []


def apply_result(state, r):
    if r[0] == "done":
        state["path"], state["state"], state["status"] = [], "done", "done"
    else:
        state["path"], state["state"] = r[1], path_text(r[1])


def settle(project, state, r, run, out):
    """Ergebnis eines Schritts übernehmen; bei einem Aufruf warten oder zurückkehren (Spec 02, § 6)."""
    apply_result(state, r)
    if r[0] != "call":
        return
    workflow = r[2]
    parent_id = state.get("parent")
    if parent_id:
        pdir = inst_dir_of(project, parent_id)
        if os.path.isfile(os.path.join(pdir, "state.json")) and read_state(pdir)["workflow"] == workflow:
            run.log(**{"from": state["state"], "to": "done", "move": "return", "parent": parent_id})
            state["path"], state["state"], state["status"] = [], "done", "done"
            out.append("=> %s: done, back to %s" % (state["id"], parent_id))
            return
    state["status"] = "waiting"
    state["call"] = workflow
    out.append("=> %s waits; start the next run with: aibos --run workflow start %s --parent %s"
               % (state["id"], workflow, state["id"]))


def resume_parent(project, child, t, args, out):
    """Ein Kind-Lauf ist beendet: der wartende Eltern-Lauf läuft weiter (Spec 02, § 6, Aufruf)."""
    while child.get("parent") and child["status"] == "done":
        pdir = inst_dir_of(project, child["parent"])
        if not os.path.isfile(os.path.join(pdir, "state.json")):
            return
        parent = read_state(pdir)
        if parent["status"] != "waiting":
            return
        for c in parent.get("children", []):
            cdir = inst_dir_of(project, c)
            if c != child["id"] and os.path.isfile(os.path.join(cdir, "state.json")) \
                    and read_state(cdir)["status"] != "done":
                return
        before = parent["state"]
        parent["status"] = "active"
        run = Run(instance_definition(project, parent), parent["context"], t, args)
        if parent.pop("call", None):
            settle(project, parent, run.after(parent["path"]), run, out)
        append_event(pdir, {"t": t, "event": None, "from": before, "to": parent["state"], "move": "next",
                            "data": None, "actor": args.actor, "session": args.session, "child": child["id"]})
        for line in run.lines:
            append_event(pdir, line)
        parent["updated"] = t
        write_json(os.path.join(pdir, "state.json"), parent)
        if parent["status"] == "done":
            modes_on_done(project, parent)
        out.append("=> %s: active again at %s (child %s done)" % (parent["id"], parent["state"], child["id"]))
        child = parent


def check_format(state):
    if state.get("format") != 2:
        raise Fail("%s: run of format 1 (0.1.0); finish it with knowledge-workflows 0.1.0 or start a new run"
                   % state["id"])


def inst_dir_of(project, inst):
    return os.path.join(workflow_root(project), inst)


def instance_definition(project, state):
    path = state["definition"]
    if not os.path.isabs(path):
        path = os.path.join(project, path)
    return load_definition(path)


# ---------------------------------------------------------------- Unterbefehle

def cmd_start(args):
    project = project_dir()
    path = find_definition(project, args.workflow, args.definition)
    defn = load_definition(path)
    if defn["workflow"] != args.workflow:
        raise Fail("definition is for %s, not %s" % (defn["workflow"], args.workflow))
    data = parse_json_arg(args.input, "--input")
    base = parse_base(args.base) if args.base is not None else []  # Spec 02, § 17
    parent = None
    if args.parent:
        pdir = inst_dir_of(project, args.parent)
        if not os.path.isfile(os.path.join(pdir, "state.json")):
            raise Fail("no instance %s" % args.parent)
        parent = read_state(pdir)
        check_format(parent)
        if parent["status"] not in ("active", "waiting"):
            raise Fail("parent %s is %s" % (args.parent, parent["status"]))
    context = dict(defn.get("context") or {})
    context.update(data or {})
    chat = chat_id(None) if os.environ.get("AIBOS_CHAT") else None  # Spec 08, § 5
    t = now()
    run = Run(defn, context, t, args)
    r = run.run_from(defn["do"], 0, [])
    inst = new_id(project, defn["short"])
    inst_dir = os.path.join(workflow_root(project), inst)
    os.makedirs(inst_dir)
    state = {
        "id": inst,
        "format": 2,
        "workflow": defn["workflow"],
        "version": definition_version(path),
        "definition": rel(project, path),
        "path": [],
        "state": "",
        "status": "active",
        "context": context,
        "parent": args.parent,
        "children": [],
        "goals": [],  # Spec 02, § 17
        "base": base,
        "created": t,
        "updated": t,
    }
    if chat:
        state["chat"] = chat
    out = []
    settle(project, state, r, run, out)
    first = {"t": t, "event": "start", "from": None, "to": state["state"], "move": None,
             "data": data, "actor": args.actor, "session": args.session}
    if parent:
        first["parent"] = parent["id"]
    append_event(inst_dir, first)
    for line in run.lines:
        append_event(inst_dir, line)
    out.insert(0, "=> %s: %s" % (inst, state["state"]))
    if parent:
        pdir = inst_dir_of(project, parent["id"])
        parent["status"] = "waiting"
        parent["children"] = parent.get("children", []) + [inst]
        parent["updated"] = t
        append_event(pdir, {"t": t, "event": None, "from": parent["state"], "to": parent["state"], "move": None,
                            "data": None, "actor": args.actor, "session": args.session, "child": inst})
        write_json(os.path.join(pdir, "state.json"), parent)
        out.insert(1, "=> %s waits for %s" % (parent["id"], inst))
    write_json(os.path.join(inst_dir, "state.json"), state)
    if chat:
        line = modes_on_start(project, chat, inst, defn["workflow"])
        if line:
            out.append(line)
    if state["status"] == "done":
        modes_on_done(project, state)
        resume_parent(project, state, t, args, out)
    print("\n".join(out))
    return 0


def cmd_status(args):
    project = given_project(args.project)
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
        if state.get("format") == 2:
            state.setdefault("goals", [])  # Lauf von 0.6.0: leer (Spec 02, § 8)
            state.setdefault("base", [])
            out["definition"] = instance_definition(project, state)
        else:  # Lauf von 0.1.0 (Spec 02, § 13): Definition ungeprüft
            path = state["definition"] if os.path.isabs(state["definition"]) \
                else os.path.join(project, state["definition"])
            try:
                out["definition"] = load_yaml(path)
            except (OSError, Fail):
                out["definition"] = None
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


def cmd_event(args):
    project = project_dir()
    inst_dir = choose_instance(project, args.instance)
    state = read_state(inst_dir)
    check_format(state)
    data = parse_json_arg(args.data, "--data")
    t = now()
    current = state["state"]
    reason, node, defn = None, None, None
    if state["status"] != "active":
        reason = "instance %s is %s" % (state["id"], state["status"])
    else:
        defn = instance_definition(project, state)
        node = locate(defn, state["path"])[-1][2]
        allowed = allowed_events(node)
        merged = dict(state["context"], **(data or {}))
        if args.name not in allowed:
            reason = "event %s not allowed at %s (allowed: %s)" % (args.name, current, ", ".join(allowed) or "none")
        elif kind_of(node) == "step" and not guard_ok(node.get("guard"), merged):
            reason = "event %s at %s: guard %s not satisfied" % (args.name, current, node["guard"])
    if reason:
        append_event(inst_dir, {
            "t": t, "event": args.name, "from": current, "to": None, "move": None,
            "data": data, "actor": args.actor, "session": args.session,
            "rejected": True, "reason": reason,
        })
        raise Rejected("%s: %s" % (state["id"], reason))
    state["context"].update(data or {})
    run = Run(defn, state["context"], t, args)
    if kind_of(node) == "step":
        art, target = "next", None
        r = run.move(state["path"], art, target)
    elif is_branch(node["events"][args.name]):
        art = "branch"
        r = run.branch(state["path"], args.name)
    else:
        art, target = _move(node["events"][args.name], "event %s" % args.name)
        r = run.move(state["path"], art, target)
    out = []
    settle(project, state, r, run, out)
    append_event(inst_dir, {"t": t, "event": args.name, "from": current, "to": state["state"],
                            "move": art, "data": data, "actor": args.actor, "session": args.session})
    for line in run.lines:
        append_event(inst_dir, line)
    state["updated"] = t
    write_json(os.path.join(inst_dir, "state.json"), state)
    out.insert(0, "=> %s: %s --%s--> %s" % (state["id"], current, args.name, state["state"]))
    if state["status"] == "done":
        modes_on_done(project, state)
        resume_parent(project, state, t, args, out)
    print("\n".join(out))
    return 0


def abort_order(project, state):
    """Die Instanz und ihre nicht beendeten Kinder, die Kinder zuerst (Spec 02, § 4, abort)."""
    result = []
    for c in state.get("children", []):
        cdir = inst_dir_of(project, c)
        if os.path.isfile(os.path.join(cdir, "state.json")):
            child = read_state(cdir)
            if child.get("status") in ("active", "waiting"):
                result.extend(abort_order(project, child))
    result.append(state)
    return result


def cmd_abort(args):
    project = project_dir()
    inst_dir = inst_dir_of(project, args.instance)
    if not os.path.isfile(os.path.join(inst_dir, "state.json")):
        raise Fail("no instance %s" % args.instance)
    state = read_state(inst_dir)
    check_format(state)
    if state["status"] not in ("active", "waiting"):
        raise Fail("instance %s is %s; only active or waiting runs can be aborted" % (state["id"], state["status"]))
    order = abort_order(project, state)
    reason = args.reason or None
    if not args.confirm:  # ohne --confirm nur die Vorschau; --plan/--yes nimmt der Kernel weg (Befund B8)
        for s in order:
            print("=> plan: abort %s at %s (%s)" % (s["id"], s["state"], s["status"]))
            for e in base_of(s):  # Spec 02, § 17: was der Assistent zurückrollen kann
                print("=> plan: base %s at %s" % (e["repo"], e["commit"]))
                for tag in e.get("tags") or []:
                    print("=> plan: tag %s in %s since base" % (tag, e["repo"]))
        if state.get("parent"):
            print("=> plan: parent %s gets its child back as done" % state["parent"])
        print("=> nothing changed; run again with --confirm")
        return 0
    t = now()
    out = []
    for s in order:
        sdir = inst_dir_of(project, s["id"])
        before = s["state"]
        append_event(sdir, {"t": t, "event": "abort", "from": before, "to": "done", "move": "abort",
                            "data": {"reason": reason}, "actor": args.actor, "session": args.session})
        s.pop("call", None)
        s["path"], s["state"], s["status"] = [], "done", "done"
        s["aborted"], s["reason"], s["updated"] = True, reason, t
        s["goals"] = []  # wie goal reset; base bleibt für das Zurückrollen (Spec 02, § 17)
        s.setdefault("base", [])
        write_json(os.path.join(sdir, "state.json"), s)
        modes_on_done(project, s)
        out.append("=> %s: %s --abort--> done" % (s["id"], before))
    resume_parent(project, state, t, args, out)
    print("\n".join(out))
    return 0


# ---------------------------------------------------------------- Ziele (Spec 02, § 17)

def goals_of(state):
    """Zielstapel eines Laufs, das oberste Ziel zuerst; fehlt er (Lauf von 0.6.0), ist er leer."""
    return list(state.get("goals") or [])


def base_of(state):
    return list(state.get("base") or [])


COMMIT_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def norm_repo(path):
    """Repo der Basis: relativ zum Projekt der Session, ohne .. und nicht absolut (Spec 02, § 17)."""
    if not isinstance(path, str) or not path.strip() or os.path.isabs(path) or path.startswith("~") \
            or ".." in path.replace("\\", "/").split("/"):
        raise Fail("repo %s is not valid" % path)
    return os.path.normpath(path)


def parse_base(value, option="--base"):
    """--base als JSON-Liste [{repo, commit}, …]; Tags sind danach leer."""
    try:
        data = json.loads(value)
    except ValueError:
        raise Fail("%s is not valid JSON" % option)
    if not isinstance(data, list):
        raise Fail("%s must be a JSON list of {repo, commit}" % option)
    result, seen = [], set()
    for entry in data:
        if not isinstance(entry, dict):
            raise Fail("%s must be a JSON list of {repo, commit}" % option)
        repo = norm_repo(entry.get("repo"))
        commit = entry.get("commit")
        if not isinstance(commit, str) or not COMMIT_RE.match(commit):
            raise Fail("commit %s is not valid" % commit)
        if repo in seen:
            raise Fail("repo %s appears twice in %s" % (repo, option))
        seen.add(repo)
        result.append({"repo": repo, "commit": commit, "tags": []})
    return result


def cmd_base(args):
    project = project_dir()
    inst_dir = choose_instance(project, args.instance)
    state = read_state(inst_dir)
    check_format(state)
    if state["status"] == "done":
        raise Fail("instance %s is done" % state["id"])
    base = base_of(state)
    if args.base_cmd == "tag":
        repo = norm_repo(args.repo)
        entry = next((e for e in base if e["repo"] == repo), None)
        if entry is None:
            raise Fail("%s: repo %s is not in the base" % (state["id"], repo))
        tag = (args.tag or "").strip()
        if not tag:
            raise Fail("tag is empty")
        if tag not in entry["tags"]:
            entry["tags"].append(tag)
        data = {"repo": repo, "tag": tag}
        lines = ["=> %s: tag %s in %s" % (state["id"], tag, repo)]
    else:  # advance: die neue Liste ersetzt die alte ganz, die Tags sind leer
        base = parse_base(args.base)
        data = {"base": [{"repo": e["repo"], "commit": e["commit"]} for e in base]}
        lines = ["=> %s: base %s at %s" % (state["id"], e["repo"], e["commit"]) for e in base] \
            or ["=> %s: base empty" % state["id"]]
    t = now()
    append_event(inst_dir, {"t": t, "event": "base-" + args.base_cmd, "from": state["state"], "to": state["state"],
                            "move": "base", "data": data, "actor": args.actor, "session": args.session})
    state["base"], state["updated"] = base, t
    state.setdefault("goals", [])
    write_json(os.path.join(inst_dir, "state.json"), state)
    print("\n".join(lines))
    return 0


def cmd_goal(args):
    op = args.goal_cmd
    project = given_project(args.project) if op == "get" else project_dir()
    inst_dir = choose_instance(project, args.instance)
    state = read_state(inst_dir)
    check_format(state)
    goals = goals_of(state)
    if op == "get":  # liest nur (Spec 02, § 17)
        if args.json:
            print(json.dumps({"id": state["id"], "state": state["state"], "status": state["status"],
                              "goals": goals, "base": base_of(state)}, ensure_ascii=False, indent=2))
        elif not goals:
            print("=> %s: no goal" % state["id"])
        else:
            for n, g in enumerate(goals, 1):
                print("%d. %s%s" % (n, g["text"], " [%s]" % g["kind"] if g.get("kind") else ""))
        return 0
    if state["status"] == "done":
        raise Fail("instance %s is done" % state["id"])
    if op in ("pop", "replace") and not goals:
        raise Fail("%s: no goal" % state["id"])
    t = now()
    data = None
    if op in ("push", "replace"):
        text = (args.text or "").strip()
        if not text:
            raise Fail("goal text is empty")
        goal = {"text": text, "kind": args.kind, "ref": args.ref, "t": t}
        if op == "push":
            goals.insert(0, goal)
        else:
            goals[0] = goal
        data = {"text": text, "kind": args.kind, "ref": args.ref}
        line = "=> %s: goal %d: %s" % (state["id"], len(goals), text)
    elif op == "pop":
        data = {"text": goals.pop(0)["text"]}
        line = "=> %s: goals %d" % (state["id"], len(goals))
    else:  # reset
        goals = []
        line = "=> %s: goals 0" % state["id"]
    append_event(inst_dir, {"t": t, "event": "goal-" + op, "from": state["state"], "to": state["state"],
                            "move": "goal", "data": data, "actor": args.actor, "session": args.session})
    state["goals"], state["updated"] = goals, t
    state.setdefault("base", [])
    write_json(os.path.join(inst_dir, "state.json"), state)
    print(line)
    return 0


# ---------------------------------------------------------------- tree (Spec 02, § 9)

LOOP_MARK = "🟢 loop: "


def _join(prefix, part):
    return "%s / %s" % (prefix, part) if prefix else part


class History:
    """Stand und Verlauf eines Laufs aus state.json und events.jsonl."""

    def __init__(self, state, lines):
        self.current = state.get("state") if state and state.get("status") != "done" else None
        self.done, self.skipped, self.paths, self.leaving = set(), set(), set(), []
        for line in lines:
            if line.get("rejected") or line.get("move") in ("goal", "base"):  # Ziele und Basis: kein Fortgang (§ 17)
                continue
            src, dst = line.get("from"), line.get("to")
            for p in (src, dst):
                if p and p != "done":
                    self.paths.add(p)
            if line.get("move") == "skip":
                self.skipped.add(src)
            elif line.get("event") not in (None, "start") and src:
                self.done.add(src)
                self.leaving.append((src, dst or "", line["event"]))
            elif line.get("move") == "call" and src:
                self.done.add(src)
        if self.current:
            self.paths.add(self.current)

    def under(self, prefix):
        return any(p == prefix or p.startswith(prefix + " / ") for p in self.paths)

    def is_current(self, full):
        return bool(self.current) and (self.current == full or self.current.startswith(full + " / "))

    def mark(self, full, leaf):
        if self.is_current(full):
            return "current"
        if full in self.skipped:
            return "skipped"
        if (full in self.done) if leaf else self.under(full):
            return "done"
        return "pending"

    def runs_of(self, prefix, name):
        pat = re.compile("^" + re.escape(_join(prefix, name)) + r"\[(\d+)\](?: / |$)")
        return sorted({int(m.group(1)) for m in (pat.match(p) for p in self.paths) if m})

    def exit_of(self, run_prefix):
        event = None
        for src, dst, ev in self.leaving:
            inside = src.startswith(run_prefix + " / ") or src == run_prefix
            if inside and not (dst == run_prefix or dst.startswith(run_prefix + " / ")):
                event = ev
        return event


def tree_nodes(seq, prefix, hist):
    result = []
    for node in seq:
        kind, name = kind_of(node), name_of(node)
        item = {"kind": kind, "name": name}
        for key in ("icon", "lead", "description", "when", "until", "steps", "event", "workflow"):
            if key in node and node[key] is not None:
                item[key] = node[key]
        if kind == "decide":  # bei einem Zweig steht unter events nur then; die Kinder unter branches
            item["events"] = {ev: ({"then": raw.get("then", "next")} if is_branch(raw) else raw)
                              for ev, raw in node["events"].items()}
        if kind in ("step", "decide") and "lead" not in item:
            item["lead"] = "assistant" if kind == "step" else "user"
        full = _join(prefix, name)
        if kind == "loop":
            seen = hist.runs_of(prefix, name) if hist else []
            cur = None
            if hist and hist.current:
                m = re.match("^" + re.escape(full) + r"\[(\d+)\](?: / |$)", hist.current)
                cur = int(m.group(1)) if m else None
            item["runs"] = []
            for n in seen:
                if n != cur:
                    rp = "%s[%d]" % (full, n)
                    item["runs"].append({"n": n, "exit": hist.exit_of(rp),
                                         "children": tree_nodes(node["do"], rp, hist)})
            if cur is not None:
                item["current_n"] = cur
                item["mark"] = "current"
            else:
                item["mark"] = "done" if seen else (
                    "skipped" if hist and full in hist.skipped else "pending")
            nxt = cur if cur is not None else (max(seen) + 1 if seen else 1)
            item["children"] = tree_nodes(node["do"], "%s[%d]" % (full, nxt), hist if cur is not None else None)
        elif kind == "group":
            item["mark"] = hist.mark(full, False) if hist else "pending"
            item["children"] = tree_nodes(node["do"], full, hist)
        else:
            item["mark"] = hist.mark(full, True) if hist else "pending"
            branches = [(ev, raw) for ev, raw in (node.get("events") or {}).items() if is_branch(raw)]
            if branches:
                item["branches"] = []
                for ev, raw in branches:
                    bp = "%s (%s)" % (full, ev)
                    item["branches"].append({
                        "event": ev, "then": raw.get("then", "next"),
                        "mark": hist.mark(bp, False) if hist else "pending",
                        "children": tree_nodes(raw["do"], bp, hist)})
                if any(b["mark"] == "current" for b in item["branches"]):
                    item["mark"] = "done"
        result.append(item)
    return result


MARK_SIGN = {"done": "✓ ", "current": "▶ ", "skipped": "– ", "pending": ""}


def tree_lines(items, indent, out):
    for i, item in enumerate(items):
        last = i == len(items) - 1
        branch, cont = ("└─ ", "   ") if last else ("├─ ", "│  ")
        if item.get("icon"):  # F41: das Symbol ersetzt die Marke der Schleife
            label = MARK_SIGN[item["mark"]] + item["icon"] + " " + item["name"]
        else:
            label = MARK_SIGN[item["mark"]] + (LOOP_MARK if item["kind"] == "loop" else "") + item["name"]
        if item.get("current_n"):
            label += "[%d]" % item["current_n"]
        current = item["mark"] == "current" and item["kind"] in ("step", "decide", "call")
        parts = ["<- %s" % item.get("lead", "assistant")] if current else []
        branches = item.get("branches") or []
        if item.get("description"):  # F45: die description ersetzt den abgeleiteten Kommentar
            parts.append(str(item["description"]))
        else:
            if not current and item.get("until"):
                parts.append("bis %s" % item["until"])
            elif not current and item.get("when"):
                parts.append("nur wenn %s" % item["when"])
            if len(branches) == 1:  # F43: ein Zweig hängt direkt unter der Frage; rechts „bei <event>“
                b = branches[0]
                then = "" if b["then"] == "next" else ", dann %s" % _then_text(b["then"])
                parts.append("bei %s%s" % (b["event"], then))
        hint = " · ".join(parts)
        out.append((indent + branch + label, hint))
        sub = indent + cont
        runs = item.get("runs") or []
        for j, run_ in enumerate(runs):
            more = j < len(runs) - 1 or (item["mark"] != "done" and item.get("children"))
            out.append((sub + ("├─ " if more else "└─ ") + "✓ %s[%d]" % (item["name"], run_["n"]),
                        run_["exit"] or ""))
        if item.get("children") and not (item["kind"] == "loop" and item["mark"] == "done"):
            tree_lines(item["children"], sub, out)
        if len(branches) == 1:
            tree_lines(branches[0]["children"], sub, out)
            continue
        for j, b in enumerate(branches):  # F41: bei mehreren Zweigen je Zweig eine Zeile „(event)“
            blast = j == len(branches) - 1
            bhint = "" if b["then"] == "next" else "dann %s" % _then_text(b["then"])
            out.append((sub + ("└─ " if blast else "├─ ") + MARK_SIGN[b["mark"]] + "(%s)" % b["event"], bhint))
            tree_lines(b["children"], sub + ("   " if blast else "│  "), out)


def _then_text(then):
    return then if isinstance(then, str) else "%s %s" % next(iter(then.items()))


def render_tree(title, items):
    out = []
    tree_lines(items, "", out)
    width = max([len(a) for a, _ in out] + [0]) + 3
    lines = [title] + [(a.ljust(width) + b).rstrip() for a, b in out]
    return "\n".join(lines)


# ---------------------------------------------------------------- Workflows des Assistenten (Spec 02, § 9, available)

AVAILABLE_KEYS = ("title", "icon", "start", "workflow", "description")


def _is_vault_root(d):
    if os.path.isfile(os.path.join(d, ".aibos", "workspace.yaml")):
        return True
    try:
        with open(os.path.join(d, ".aibos", "config.yaml"), encoding="utf-8") as f:
            return any(re.match(r"^aibos:", line) for line in f)
    except OSError:
        return False


def chain_dirs(project):
    """Masterspaces vom Projekt aufwärts bis zur Vault-Root (Ordner mit @/)."""
    result, d = [], os.path.abspath(project)
    while True:
        if os.path.isdir(os.path.join(d, "@")):
            result.append(d)
        if _is_vault_root(d):
            break
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return result


def _config_assistant(d):
    try:
        with open(os.path.join(d, ".aibos", "config.yaml"), encoding="utf-8") as f:
            for line in f:
                m = re.match(r"^assistant:\s*(.*?)\s*(#.*)?$", line.rstrip("\n"))
                if m:
                    return m.group(1).strip("\"'") or None
    except OSError:
        pass
    return None


def project_assistant(chain):
    """F48: assistant: der Kette (Spec 03 des Kernels, Zuordnung); fehlt der Schlüssel, gilt inherit."""
    for d in chain:
        value = _config_assistant(d)
        if value in (None, "inherit"):
            continue
        return None if value == "none" else value
    return None


def assistant_file(chain, name):
    for d in chain:  # nächstgelegener Masterspace, darin der lokale Assistent vor dem Paket
        local = os.path.join(d, "@", "@!Assistant", name, "ASSISTANT.md")
        if os.path.isfile(local):
            return local
        pkgs = os.path.join(d, "@", "@!Package")
        if os.path.isdir(pkgs):
            for pkg in sorted(os.listdir(pkgs)):
                cand = os.path.join(pkgs, pkg, "assistants", name, "ASSISTANT.md")
                if os.path.isfile(cand):
                    return cand
    return None


def _frontmatter(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if not text.startswith("---\n"):
        return []
    end = text.find("\n---", 3)
    return text[4:end if end >= 0 else len(text)].splitlines()


def read_available(path):
    """F46: workflows: im Frontmatter, je Eintrag `<id>: {title, icon, start, workflow, description}`.

    Gelesen wird nur dieser Block (das übrige Frontmatter darf Blocktexte haben)."""
    lines = _frontmatter(path)
    title = next((m.group(1).strip("\"'") for m in (re.match(r"^title:\s*(.+?)\s*$", l) for l in lines) if m), None)
    block, inside = [], False
    for line in lines:
        if re.match(r"^workflows:\s*$", line):
            inside = True
            continue
        if inside:
            if line.strip() and not line[0].isspace():
                break
            block.append(line)
    if not inside:
        return title, []
    data = parse_yaml("workflows:\n" + "\n".join(block) + "\n").get("workflows") or {}
    if not isinstance(data, dict):
        raise Fail("%s: workflows must be a mapping id: {title: …}" % path)
    result = []
    for wid, entry in data.items():
        if not isinstance(entry, dict) or not isinstance(entry.get("title"), str) or not entry["title"]:
            raise Fail("%s: workflows / %s needs a title" % (path, wid))
        unknown = set(entry) - set(AVAILABLE_KEYS)
        if unknown:
            raise Fail("%s: workflows / %s: unknown keys %s" % (path, wid, ", ".join(sorted(unknown))))
        item = {"id": str(wid)}
        item.update({k: str(entry[k]) for k in AVAILABLE_KEYS if entry.get(k) not in (None, "")})
        result.append(item)
    return title, result


def available(project, name=None):
    """(Name, Titel, Liste) des Assistenten; ohne Assistent oder ohne Liste eine leere Liste."""
    chain = chain_dirs(project)
    name = name or project_assistant(chain)
    if not name:
        return None, None, []
    path = assistant_file(chain, name)
    if not path:
        raise Fail("assistant %s not found in the chain of %s" % (name, project))
    title, items = read_available(path)
    return name, title or name, items


def render_available(name, title, items):
    head = "%s: kein laufender Workflow" % title if name else "Kein laufender Workflow"
    out = []
    for i, it in enumerate(items):
        label = ("%s %s" % (it["icon"], it["title"])) if it.get("icon") else it["title"]
        out.append((("└─ " if i == len(items) - 1 else "├─ ") + label,
                    it.get("description") or ("„%s“" % it["start"] if it.get("start") else "")))
    if not out:
        return head
    width = max(len(a) for a, _ in out) + 3
    return "\n".join([head] + [(a.ljust(width) + b).rstrip() for a, b in out])


def read_events(inst_dir):
    path = os.path.join(inst_dir, "events.jsonl")
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


# ---------------------------------------------------------------- Arbeitsweisen (Spec 08)

CHAT_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
MODE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
MODE_KINDS = ("workflow", "skill", "none")
MODE_KEYS = {"id", "title", "kind", "workflow", "skill", "default", "click", "menu", "enabled", "hint"}
FREE_MODES = [{"id": "free", "title": "Freier Chat", "kind": "none", "default": True}]  # F64


def chat_id(given):
    """Spec 08, § 2: --chat, sonst AIBOS_CHAT; Teil eines Dateinamens."""
    k = given or os.environ.get("AIBOS_CHAT")
    if not k:
        raise Fail("no chat; set AIBOS_CHAT or use --chat")
    if not CHAT_RE.match(k) or set(k) == {"."}:
        raise Fail("chat id %s is not valid" % k)
    return k


def modes_assistant(project, given):
    """(Name, Titel, Ordner der ASSISTANT.md, Logo) wie bei init; ohne Assistentin (None, …)."""
    chain = chain_dirs(project)
    name = os.environ.get("AIBOS_ASSISTANT") or given or project_assistant(chain)
    if not name:
        return None, None, None, None
    path = assistant_file(chain, name)
    if not path:
        raise Fail("assistant %s not found in the chain of %s" % (name, project))
    title, _ = read_available(path)
    adir = os.path.dirname(path)
    logo = os.path.join(os.path.dirname(os.path.dirname(adir)), "logo", "logo.png")
    if os.path.basename(os.path.dirname(adir)) != "assistants" or not os.path.isfile(logo):
        logo = None
    return name, title or name, adir, logo


def _mode_click(raw, where, adir):
    if not isinstance(raw, dict) or len(raw) != 1 or next(iter(raw)) not in ("chat", "command"):
        raise Fail("modes.yaml: %s: click needs exactly one of chat, command" % where)
    key, value = next(iter(raw.items()))
    if not isinstance(value, str) or not value:
        raise Fail("modes.yaml: %s: %s must be a text" % (where, key))
    if key == "command":
        target = os.path.realpath(os.path.join(adir, value))
        if os.path.isabs(value) or not target.startswith(os.path.realpath(adir) + os.sep):
            raise Fail("modes.yaml: %s: command %s is outside the assistant" % (where, value))
        if not os.path.isfile(target):
            raise Fail("modes.yaml: %s: command %s not found" % (where, value))
    return {key: value}


def load_modes(path, adir):
    """Spec 08, § 3: modes.yaml lesen und prüfen; Fehler mit Exit 2."""
    data = load_yaml(path)
    if not isinstance(data, dict):
        raise Fail("modes.yaml: top: must be a mapping")
    for key in data:
        if key not in ("format", "modes"):
            raise Fail("modes.yaml: top: key %s is unknown" % key)
    if data.get("format") != 1:
        raise Fail("modes.yaml: top: format must be 1")
    modes = data.get("modes")
    if not isinstance(modes, list) or not modes:
        raise Fail("modes.yaml: top: modes must be a non-empty list")
    seen, defaults, result = set(), 0, []
    for i, m in enumerate(modes, 1):
        where = "modes[%d]" % i
        if not isinstance(m, dict):
            raise Fail("modes.yaml: %s: must be a mapping" % where)
        for key in m:
            if key not in MODE_KEYS:
                raise Fail("modes.yaml: %s: key %s is unknown" % (where, key))
        mid = m.get("id")
        if not isinstance(mid, str) or not MODE_ID_RE.match(mid):
            raise Fail("modes.yaml: %s: id %s is not valid" % (where, mid))
        if mid in seen:
            raise Fail("modes.yaml: %s: id %s twice" % (where, mid))
        seen.add(mid)
        where = "modes[%d] %s" % (i, mid)
        if not isinstance(m.get("title"), str) or not m["title"]:
            raise Fail("modes.yaml: %s: title must be a text" % where)
        if m.get("kind") not in MODE_KINDS:
            raise Fail("modes.yaml: %s: kind %s is unknown" % (where, m.get("kind")))
        for kind in ("workflow", "skill"):
            if m["kind"] == kind and (not isinstance(m.get(kind), str) or not m[kind]):
                raise Fail("modes.yaml: %s: %s missing" % (where, kind))
        for key in ("default", "enabled"):
            if key in m and not isinstance(m[key], bool):
                raise Fail("modes.yaml: %s: %s must be true or false" % (where, key))
        if m.get("default"):
            defaults += 1
        item = {k: m[k] for k in ("id", "title", "kind", "workflow", "skill", "default", "enabled", "hint")
                if k in m}
        if m.get("enabled") is False:
            if not isinstance(m.get("hint"), str) or not m["hint"]:
                raise Fail("modes.yaml: %s: hint missing" % where)
        if "click" in m and m.get("enabled") is not False:
            item["click"] = _mode_click(m["click"], where, adir)
        menu = m.get("menu") or []
        if not isinstance(menu, list):
            raise Fail("modes.yaml: %s: menu must be a list" % where)
        item["menu"] = []
        for j, entry in enumerate(menu, 1):
            mw = "%s / menu[%d]" % (where, j)
            if not isinstance(entry, dict):
                raise Fail("modes.yaml: %s: must be a mapping" % mw)
            for key in entry:
                if key not in ("title", "click"):
                    raise Fail("modes.yaml: %s: key %s is unknown" % (mw, key))
            if not isinstance(entry.get("title"), str) or not entry["title"]:
                raise Fail("modes.yaml: %s: title missing" % mw)
            if "click" not in entry:
                raise Fail("modes.yaml: %s: click missing" % mw)
            item["menu"].append({"title": entry["title"], "click": _mode_click(entry["click"], mw, adir)})
        result.append(item)
    if defaults != 1:
        raise Fail("modes.yaml: top: exactly one default")
    return result


def modes_dir(project):
    return os.path.join(project, ".aibos", "modes")


def default_mode(state):
    return next(m["id"] for m in state["modes"] if m.get("default"))


def modes_state(project, chat, given_assistant):
    """Spec 08, § 4: Zustand des Chats laden, beim ersten Aufruf bzw. nach einer neuen modes.yaml schreiben."""
    name, title, adir, logo = modes_assistant(project, given_assistant)
    src = os.path.join(adir, "modes.yaml") if adir else None
    if src and not os.path.isfile(src):
        src = None
    mtime = os.path.getmtime(src) if src else None
    path = os.path.join(modes_dir(project), chat + ".json")
    state = None
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            state = json.load(f)
    source = rel(project, src) if src else None
    if state and state.get("source") == source and state.get("source_mtime") == mtime \
            and state.get("assistant") == name:
        return state, (name, title, logo)
    modes = load_modes(src, adir) if src else [dict(m, menu=[]) for m in FREE_MODES]
    ids = [m["id"] for m in modes]
    new = {"format": 1, "chat": chat, "assistant": name, "source": source, "source_mtime": mtime,
           "modes": modes, "active": None, "run": None, "updated": now()}
    keep = state.get("active") if state else None
    new["active"] = keep if keep in ids else default_mode(new)
    new["run"] = state.get("run") if state and keep in ids else None
    write_modes(project, new)
    return new, (name, title, logo)


def write_modes(project, state):
    d = modes_dir(project)
    os.makedirs(d, exist_ok=True)
    ignore = os.path.join(d, ".gitignore")
    if not os.path.isfile(ignore):
        with open(ignore, "w", encoding="utf-8") as f:
            f.write("*\n")
    write_json(os.path.join(d, state["chat"] + ".json"), state)


def modes_view(state, who):
    name, title, logo = who
    out = {"chat": state["chat"],
           "assistant": {"name": name, "title": title, "logo": logo} if name else None,
           "active": state["active"], "run": state.get("run"), "modes": []}
    for m in state["modes"]:
        item = {k: m[k] for k in ("id", "title", "kind", "workflow", "skill") if k in m}
        if m.get("default"):
            item["default"] = True
        item.update({"active": m["id"] == state["active"], "enabled": m.get("enabled") is not False,
                     "locked": False, "reason": None, "menu": [{"title": e["title"]} for e in m.get("menu", [])]})
        if m.get("enabled") is False:
            item["hint"] = m["hint"]
        out["modes"].append(item)
    return out


def read_modes_file(project, chat):
    path = os.path.join(modes_dir(project), chat + ".json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def modes_on_start(project, chat, inst, workflow):
    """Spec 08, § 5: der Start eines Laufs im Chat macht die passende Arbeitsweise aktiv.

    Ein Fehler in modes.yaml hält den Start nicht auf; er kommt als Zeile in die Ausgabe."""
    try:
        state, _ = modes_state(project, chat, None)
    except Fail as e:
        return "=> modes: %s" % e
    mode = next((m for m in state["modes"] if m["kind"] == "workflow" and m.get("workflow") == workflow), None)
    if not mode:
        return None
    state.update(active=mode["id"], run=inst, updated=now())
    write_modes(project, state)
    return "=> %s: active %s" % (chat, mode["id"])


def modes_on_done(project, run_state):
    """Spec 08, § 5: endet der Lauf, mit dem die aktive Arbeitsweise begann, gilt die Vorgabe."""
    chat = run_state.get("chat")
    if not chat:
        return
    state = read_modes_file(project, chat)
    if state and state.get("run") == run_state["id"]:
        state.update(active=default_mode(state), run=None, updated=now())
        write_modes(project, state)


def modes_reconcile(project, state):
    """modes show gleicht ab: Ist der Lauf aus run nicht mehr active oder waiting, gilt die Vorgabe."""
    run = state.get("run")
    if not run:
        return state
    p = os.path.join(inst_dir_of(project, run), "state.json")
    if os.path.isfile(p) and read_state(os.path.dirname(p)).get("status") in ("active", "waiting"):
        return state
    state.update(active=default_mode(state), run=None, updated=now())
    write_modes(project, state)
    return state


def cmd_modes_set(args):
    project = project_dir()
    chat = chat_id(args.chat)
    state, _ = modes_state(project, chat, None)
    mode = next((m for m in state["modes"] if m["id"] == args.id), None)
    if not mode:
        raise Fail("mode %s is unknown" % args.id)
    if args.active:
        if mode.get("enabled") is False:
            raise Rejected("mode %s is not enabled: %s" % (mode["id"], mode["hint"]))
        state.update(active=mode["id"], run=None, updated=now())
    elif state["active"] != mode["id"]:
        print("=> %s is not active" % mode["id"])
        return 0
    else:
        state.update(active=default_mode(state), run=None, updated=now())
    write_modes(project, state)
    print("=> %s: active %s" % (chat, state["active"]))
    return 0


COMMAND_TIMEOUT = 60      # F66
COMMAND_OUTPUT = 20000


def run_mode_command(project, chat, mode_id, adir, rel_path):
    """Spec 08, § 6: Skript aus dem Ordner der Assistentin, ohne Shell, mit festen Argumenten."""
    target = os.path.realpath(os.path.join(adir, rel_path))
    if os.path.isabs(rel_path) or not target.startswith(os.path.realpath(adir) + os.sep) or not os.path.isfile(target):
        raise Fail("command %s is outside the assistant or missing" % rel_path)
    argv = [target] if os.access(target, os.X_OK) else ["bash", target]
    argv += ["--project", project, "--chat", chat, "--mode", mode_id]
    try:
        r = subprocess.run(argv, cwd=project, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                           timeout=COMMAND_TIMEOUT, env=dict(os.environ, AIBOS_CHAT=chat))
    except subprocess.TimeoutExpired:
        raise Rejected("command of %s timed out after %d s" % (mode_id, COMMAND_TIMEOUT))
    output = (r.stdout or "") + (r.stderr or "")
    if len(output) > COMMAND_OUTPUT:
        output = output[:COMMAND_OUTPUT] + "…"
    return r.returncode, output


def running_other(project, chat, workflow):
    """F63: ein Lauf eines anderen Workflows, der im Chat noch läuft."""
    for s in all_instances(project):
        if s.get("chat") == chat and s.get("status") in ("active", "waiting") and s.get("workflow") != workflow:
            return {"id": s["id"], "workflow": s.get("workflow")}
    return None


def cmd_modes_click(args):
    project = given_project(args.project)
    chat = chat_id(args.chat)
    state, _ = modes_state(project, chat, args.assistant)
    state = modes_reconcile(project, state)
    mode = next((m for m in state["modes"] if m["id"] == args.id), None)
    if not mode:
        raise Fail("mode %s is unknown" % args.id)
    if mode.get("enabled") is False:
        raise Rejected("mode %s is not enabled: %s" % (mode["id"], mode["hint"]))
    if args.menu is not None:
        menu = mode.get("menu") or []
        if not 1 <= args.menu <= len(menu):
            raise Fail("menu %d of %s is unknown" % (args.menu, mode["id"]))
        click = menu[args.menu - 1]["click"]
    else:
        click = mode.get("click")
    if not click:  # F78: ohne Callback wird die Arbeitsweise aktiv, wie mit modes set --active
        state.update(active=mode["id"], run=None, updated=now())
        write_modes(project, state)
        result, text = {"active": mode["id"]}, "=> %s: active %s" % (chat, mode["id"])
    elif "chat" in click:
        result, text = {"chat": click["chat"]}, click["chat"]
        if mode["kind"] == "workflow" and args.menu is None:
            other = running_other(project, chat, mode.get("workflow"))
            if other:
                result["running"] = other
    else:
        adir = modes_assistant(project, args.assistant)[2]
        code, output = run_mode_command(project, chat, mode["id"], adir, click["command"])
        result, text = {"command": {"exit": code, "output": output}}, output
        if code == 0 and args.menu is None:  # F65
            state.update(active=mode["id"], run=None, updated=now())
            write_modes(project, state)
    print(json.dumps(result, ensure_ascii=False) if args.json else text.rstrip("\n"))
    return 0


def cmd_modes_show(args):
    project = given_project(args.project)
    chat = chat_id(args.chat)
    state, who = modes_state(project, chat, args.assistant)
    state = modes_reconcile(project, state)
    view = modes_view(state, who)
    if args.json:
        print(json.dumps(view, ensure_ascii=False, indent=2))
        return 0
    for m in view["modes"]:
        line = "%s %s" % ("▶" if m["active"] else "·", m["title"])
        if not m["enabled"]:
            line += " (aus: %s)" % m["hint"]
        print(line)
    return 0


# ---------------------------------------------------------------- init (Startbefehl eines Assistenten)

INIT_LIMIT = 3800  # unter den 4000 Zeichen, die AIBOS vom Startbefehl übernimmt (AA, Spec V0.13/01, O3)


def cmd_init(args):
    """F51–F54: kurzer Stand für den Kontext der Session; liest nur."""
    project = given_project(args.project)
    source = os.environ.get("AIBOS_SESSION_SOURCE") or "-"
    name = os.environ.get("AIBOS_ASSISTANT") or args.assistant
    lines, code = [], 0
    lines.append("knowledge-workflows %s, Projekt %s, Anlass %s" % (
        definition_version(os.path.abspath(__file__)), os.path.basename(project), source))
    try:
        name, title, items = available(project, name)
    except Fail as e:
        name, title, items, code = name, name, [], 1
        lines.append("Fehler beim Lesen der Workflows des Assistenten: %s" % e)
    running = [s for s in all_instances(project) if s.get("status") in ("active", "waiting")]
    if running:
        lines.append("Laufende Workflows:")
        for s in running:
            lines.append("- %s (%s): %s, %s" % (s["id"], s.get("workflow", "?"), s.get("state", "?"), s["status"]))
    else:
        lines.append("Kein laufender Workflow.")
    if name:
        if items:
            lines.append("Workflows von %s:" % title)
            for it in items:
                label = ("%s %s" % (it["icon"], it["title"])) if it.get("icon") else it["title"]
                start = " — Start: „%s“" % it["start"] if it.get("start") else ""
                lines.append("- %s%s" % (label, start))
        elif code == 0:
            lines.append("Assistent %s nennt keine Workflows." % title)
    else:
        lines.append("Kein Assistent.")
    if args.json:
        out = json.dumps({"project": project, "source": source, "assistant": name, "title": title,
                          "running": [{"id": s["id"], "workflow": s.get("workflow"), "state": s.get("state"),
                                       "status": s["status"]} for s in running],
                          "available": items}, ensure_ascii=False)
    else:
        out = "\n".join(lines)
    if len(out) > INIT_LIMIT:
        out = out[:INIT_LIMIT].rsplit("\n", 1)[0] + "\n…"
    print(out)
    return code


def cmd_tree(args):
    project = given_project(args.project)
    state, lines = None, []
    if args.definition or args.workflow:
        path = find_definition(project, args.workflow or "", args.definition)
        defn = load_definition(path)
    else:
        running = [s for s in all_instances(project) if s.get("status") in ("active", "waiting")]
        if not args.instance and not running:  # F47: kein Lauf, also die Workflows des Assistenten
            name, title, items = available(project, args.assistant)
            if args.json:
                print(json.dumps({"status": "idle", "assistant": name, "title": title, "available": items},
                                 ensure_ascii=False, indent=2))
            else:
                print(render_available(name, title, items))
            return 0
        try:
            inst_dir = choose_instance(project, args.instance)
        except Fail as e:
            raise Fail("%s; or name a definition with --definition or --workflow" % e)
        state = read_state(inst_dir)
        if state.get("format") != 2:  # Lauf von 0.1.0 (Spec 02, § 13)
            if args.json:
                print(json.dumps({"id": state["id"], "format": 1, "state": state["state"],
                                  "status": state["status"]}, ensure_ascii=False, indent=2))
            else:
                print("=> %s: %s (run of format 1, no tree)" % (state["id"], state["state"]))
            return 0
        defn = instance_definition(project, state)
        lines = read_events(inst_dir)
    hist = History(state, lines) if state else None
    items = tree_nodes(defn["do"], "", hist)
    title = defn.get("title") or defn["workflow"]
    if args.json:
        out = {"workflow": defn["workflow"], "title": title, "children": items}
        if defn.get("icon"):
            out["icon"] = defn["icon"]
        if state:
            out.update({"id": state["id"], "state": state["state"], "status": state["status"],
                        "goals": goals_of(state), "base": base_of(state)})  # Spec 02, § 17
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        head = "%s %s" % (defn["icon"], title) if defn.get("icon") else title
        goals = goals_of(state) if state else []
        if goals:  # F84: das oberste Ziel in der Kopfzeile
            head += " — Ziel: %s" % goals[0]["text"]
        print(render_tree(head, items))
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
    p.add_argument("--base")
    p.add_argument("--parent")
    p.add_argument("--definition")
    common(p)
    p = sub.add_parser("event")
    p.add_argument("name")
    p.add_argument("--data")
    p.add_argument("--instance")
    common(p)
    p = sub.add_parser("abort")
    p.add_argument("--instance", required=True)
    p.add_argument("--reason")
    p.add_argument("--confirm", action="store_true")
    common(p)
    p = sub.add_parser("status")
    p.add_argument("--instance")
    p.add_argument("--json", action="store_true")
    p.add_argument("--project")
    p = sub.add_parser("tree")
    p.add_argument("--instance")
    p.add_argument("--json", action="store_true")
    p.add_argument("--definition")
    p.add_argument("--workflow")
    p.add_argument("--assistant")
    p.add_argument("--project")

    p = sub.add_parser("init")
    p.add_argument("--json", action="store_true")
    p.add_argument("--assistant")
    p.add_argument("--project")

    p = sub.add_parser("modes")  # Spec 08
    msub = p.add_subparsers(dest="modes_cmd")
    q = msub.add_parser("show")
    q.add_argument("--chat")
    q.add_argument("--json", action="store_true")
    q.add_argument("--assistant")
    q.add_argument("--project")
    q = msub.add_parser("click")
    q.add_argument("id")
    q.add_argument("--menu", type=int)
    q.add_argument("--chat")
    q.add_argument("--json", action="store_true")
    q.add_argument("--assistant")
    q.add_argument("--project")
    q = msub.add_parser("set")
    q.add_argument("id")
    q.add_argument("--chat")
    which = q.add_mutually_exclusive_group(required=True)
    which.add_argument("--active", action="store_true")
    which.add_argument("--done", action="store_true")

    p = sub.add_parser("goal")  # Spec 02, § 17
    gsub = p.add_subparsers(dest="goal_cmd")
    for name in ("push", "replace"):
        q = gsub.add_parser(name)
        q.add_argument("text")
        q.add_argument("--kind")
        q.add_argument("--ref")
        q.add_argument("--instance")
        common(q)
        q.set_defaults(project=None)
    for name in ("pop", "reset"):
        q = gsub.add_parser(name)
        q.add_argument("--instance")
        common(q)
        q.set_defaults(project=None)
    q = gsub.add_parser("get")
    q.add_argument("--instance")
    q.add_argument("--json", action="store_true")
    q.add_argument("--project")

    p = sub.add_parser("base")  # Spec 02, § 17
    bsub = p.add_subparsers(dest="base_cmd")
    q = bsub.add_parser("tag")
    q.add_argument("tag")
    q.add_argument("--repo", required=True)
    q.add_argument("--instance")
    common(q)
    q = bsub.add_parser("advance")
    q.add_argument("--base", required=True)
    q.add_argument("--instance")
    common(q)

    args = parser.parse_args(argv)
    if args.cmd == "base":
        if not args.base_cmd:
            print("usage: aibos --run workflow base tag|advance …", file=sys.stderr)
            return 2
        try:
            return cmd_base(args)
        except Fail as e:
            print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
            return 2
    if args.cmd == "goal":
        if not args.goal_cmd:
            print("usage: aibos --run workflow goal push|replace|pop|reset|get …", file=sys.stderr)
            return 2
        try:
            return cmd_goal(args)
        except Fail as e:
            print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
            return 2
    if args.cmd == "modes":
        if not args.modes_cmd:
            print("usage: aibos --run workflow modes show …", file=sys.stderr)
            return 2
        try:
            return {"show": cmd_modes_show, "click": cmd_modes_click, "set": cmd_modes_set}[args.modes_cmd](args)
        except Rejected as e:
            print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
            return 1
        except Fail as e:
            print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
            return 2
    if not args.cmd:
        parser.print_usage(sys.stderr)
        return 2
    try:
        return {"start": cmd_start, "event": cmd_event, "abort": cmd_abort, "status": cmd_status,
                "tree": cmd_tree, "init": cmd_init}[args.cmd](args)
    except Rejected as e:
        print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
        return 1
    except Fail as e:
        print("*** %s: %s" % (ENGINE, e), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
