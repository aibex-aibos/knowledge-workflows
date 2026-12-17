# Workflow-Engine

Das Paket `knowledge-workflows` führt Workflows als Zustandsmaschinen aus. Aufruf, jeweils allein als ein Bash-Befehl, ohne `cd`, `;`, `&&`, `|`:

- `~/.aibos/bin/aibos --run workflow start <workflow> [--definition <pfad>] [--input <json>]`
- `~/.aibos/bin/aibos --run workflow event <name> [--data <json>] [--instance <kennung>] [--actor user|assistant]`
- `~/.aibos/bin/aibos --run workflow status [--json]`

Lehnt die Engine ein Event ab (Exit 1), nenne die Ablehnung in einem Satz. Die vollständige Regel folgt mit einem späteren Kandidaten.
