#!/bin/bash
OUT="bundle.txt"
: > "$OUT"
for f in $(ls -1 *.py items.json prompt.md docker-compose.yml Dockerfile 2>/dev/null | sort); do
    echo -e "\n==================== FILE: $f ====================\n" >> "$OUT"
    cat "$f" >> "$OUT"
done

python3 - << 'PY' >> "$OUT"
import json, os

path = "data/state.json"
print("\n==================== FILE: data/state.json (SCHEMA) ====================\n")
if not os.path.exists(path):
    print("(brak pliku data/state.json)")
else:
    with open(path, encoding="utf-8") as f:
        s = json.load(f)

    def skeleton(obj, depth=0):
        if depth > 3:
            return f"<{type(obj).__name__}>"
        if isinstance(obj, dict):
            return {k: skeleton(v, depth + 1) for k, v in obj.items()}
        if isinstance(obj, list):
            return [skeleton(obj[0], depth + 1)] if obj else []
        return f"<{type(obj).__name__}>"

    clean = {k: v for k, v in s.items() if k not in ("history", "archive", "chronicle")}
    if "players" in clean and isinstance(clean["players"], dict):
        for uid, p in clean["players"].items():
            if isinstance(p, dict) and "backstory_secrets" in p:
                p = dict(p)
                p["backstory_secrets"] = f"<ukryto: {len(p['backstory_secrets'])} wpisów>"
                clean["players"][uid] = p

    print(json.dumps(skeleton(clean), ensure_ascii=False, indent=2))
    print(f"\n# Liczba wpisów: history={len(s.get('history', []))}, archive={len(s.get('archive', []))}, chronicle={len(s.get('chronicle', []))}")
PY

echo "Gotowe: $OUT ($(wc -l < "$OUT") linii, $(du -h "$OUT" | cut -f1))"
