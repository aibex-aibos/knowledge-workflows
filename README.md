# knowledge-workflows

Workflow-Engine für AIbex AIBOS: Workflows als Zustandsmaschinen starten, Events gegen die Definition prüfen, ungültige ablehnen und alles protokollieren. Clients wie AIBOS-Studio lesen Struktur und Zustand und zeichnen den Workflow. Prototyp der künftigen Kernel-Funktion `aibos --workflow`.

## Voraussetzung

AIBOS 0.9 oder neuer unter 1.0, Vault gebunden; `python3` ab 3.9 (nur Standardbibliothek).

## Holen

```bash
~/.aibos/bin/aibos --fetch knowledge-workflows
```

## Aufruf

```bash
~/.aibos/bin/aibos --run workflow start <workflow> [--input <json>] [--parent <kennung>] [--definition <pfad>]
~/.aibos/bin/aibos --run workflow event <name> [--data <json>] [--instance <kennung>] [--actor user|assistant] [--session <id>]
~/.aibos/bin/aibos --run workflow status [--instance <kennung>] [--json]
```

Instanzen liegen in `<projekt>/.aibos/workflow/<kennung>/` (`state.json`, `events.jsonl`). Beispiele für Definitionen stehen in `examples/`.

## Lizenz

Apache-2.0, siehe `LICENSE` und `NOTICE`.
