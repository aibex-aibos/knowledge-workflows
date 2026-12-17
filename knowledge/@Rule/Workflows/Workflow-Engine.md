# Workflow-Engine

Das Paket `knowledge-workflows` führt Workflows als Zustandsmaschinen aus. Aufruf, jeweils allein als ein Bash-Befehl, ohne `cd`, `;`, `&&`, `|`:

- `~/.aibos/bin/aibos --run workflow start <workflow> [--definition <pfad>] [--input <json>]`
- `~/.aibos/bin/aibos --run workflow status [--json]`

Dieser Kandidat kann noch keine Events annehmen; die vollständige Regel folgt mit `event`.
