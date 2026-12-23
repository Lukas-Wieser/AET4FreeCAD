#!/usr/bin/env bash
# Startpruefung (Kopie + Verknuepfung im Mod-Ordner) und Funktionstests mit FreeCAD.
# Aufruf: freecad_tests.sh <FreeCAD-Version z.B. 26.3> <Fasteners-Ordner>
# Schreibt "summary=..." nach $GITHUB_OUTPUT (falls gesetzt), Exit-Code != 0 bei Fehlern.
set -uo pipefail
FC="$1"
FST="$2"
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
TMP="${RUNNER_TEMP:-/tmp}"
MOD="$HOME/.local/share/FreeCAD/v${FC//./-}/Mod"
export QT_QPA_PLATFORM=offscreen AET_LANG=de LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONUTF8=1
mkdir -p "$MOD"
ln -sfn "$FST" "$MOD/fasteners"
rm -rf "$MOD/Advanced-Engineering-Tools" "$MOD/AET4FreeCAD"
status=0

startup() { # <Bezeichnung> <Skript>
  local out="$TMP/startup-$1.log"
  AET_EXPECT_FASTENERS=1 AET_STARTUP_OUT="$out" timeout 300 freecadcmd "$2" > /dev/null 2>&1
  cat "$out" 2>/dev/null || echo "FEHLER keine Ausgabe der Startpruefung ($1)"
  grep -q "^0 Fehler" "$out" 2>/dev/null || { echo "::error::Startpruefung ($1) fehlgeschlagen"; status=1; }
}

# 1. Kopie (wie Addon Manager / ZIP)
mkdir "$MOD/Advanced-Engineering-Tools"
git -C "$ROOT" ls-files -z | (cd "$ROOT" && xargs -0 cp --parents -t "$MOD/Advanced-Engineering-Tools")
startup copy "$MOD/Advanced-Engineering-Tools/tests/test_startup.py"
rm -rf "$MOD/Advanced-Engineering-Tools"

# 2. Verknuepfung (wie Entwicklung / Junction)
ln -sfn "$ROOT" "$MOD/Advanced-Engineering-Tools"
startup link "$ROOT/tests/test_startup.py"

# 3. Funktionstests
timeout 1200 freecadcmd "$ROOT/tests/test_garnitur.py" > "$TMP/test.log" 2>&1
cat "$TMP/test.log"
summary=$(grep -E "^[0-9]+ von [0-9]+ Prüfungen bestanden" "$TMP/test.log" || true)
fails=$(grep -c "^FEHLER" "$TMP/test.log" || true)
echo "summary=${summary:-keine Zusammenfassung (Abbruch)}" >> "${GITHUB_OUTPUT:-/dev/null}"
if [ -z "$summary" ] || [ "$fails" != 0 ]; then
  echo "::error::Funktionstest fehlgeschlagen: ${summary:-Abbruch} ($fails FEHLER)"; status=1
fi

# 4. Zeichnungen
timeout 600 freecadcmd "$ROOT/tests/test_drawings.py" > "$TMP/drawings.log" 2>&1
grep -E "^(OK|FEHLER)|Prüfungen bestanden" "$TMP/drawings.log" || cat "$TMP/drawings.log"
if ! grep -qE "^[0-9]+ von [0-9]+ Prüfungen bestanden" "$TMP/drawings.log" || grep -q "^FEHLER" "$TMP/drawings.log"; then
  echo "::error::Zeichnungstest fehlgeschlagen"; status=1
fi
rm -f "$MOD/Advanced-Engineering-Tools"
exit $status
