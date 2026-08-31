from __future__ import annotations

import json
import sys
import urllib.request
from pathlib import Path

URL = sys.argv[1]
OUT = Path(sys.argv[2])
SUCCESS = {
    "fm26_get_data_status": {"probeLive": False},
    "fm26_get_recruitment_board": {},
    "fm26_compare_players": {"playerUniqueIds": [1001, 1002]},
    "fm26_refresh_data": {},
    "fm26_create_shortlist_file": {"shortlistName": "parity-audit", "playerUniqueIds": [1001, 1002]},
    "fm26_get_club_context": {"clubName": "Parity FC", "squadLimit": 3},
    "fm26_update_recruitment_case": {
        "playerUniqueId": 2001,
        "interestStatus": "interested",
        "dealStage": "monitoring",
        "note": "parity",
    },
    "fm26_find_replacements": {
        "referencePlayerUniqueId": 1001,
        "managingClub": "Parity FC",
        "actualPosition": "ST",
        "limit": 2,
    },
    "fm26_plan_squad_moves": {
        "managingClub": "Parity FC",
        "incomingPlayerUniqueIds": [2001, 2002],
        "outgoingPlayerUniqueIds": [1001, 1002],
    },
    "fm26_get_role_attributes": {"roleName": "Advanced Forward", "limit": 2},
    "fm26_get_staff_details": {"staffUniqueId": 3001},
    "fm26_find_players": {
        "name": "Parity Player",
        "position": "ST",
        "minimumPositionScore": 15,
        "detailLevel": "compact",
        "limit": 2,
    },
    "fm26_optimize_lineup": {"managingClub": "Parity FC", "alternativeLimit": 1},
    "fm26_transfer_shortlist": {"managingClub": "Parity FC", "position": "ST", "minimumPositionScore": 15, "limit": 2},
    "fm26_recruit_for_tactic_slot": {
        "tacticSlot": 1,
        "managingClub": "Parity FC",
        "minimumPositionScore": 1,
        "limit": 2,
    },
    "fm26_get_staff_coaching_roles": {},
    "fm26_find_clubs": {"name": "Parity", "limit": 2},
    "fm26_analyze_squad": {"managingClub": "Parity FC", "minimumPositionScore": 15},
    "fm26_find_staff": {"name": "Parity", "limit": 2},
    "fm26_get_player_details": {"playerUniqueId": 1001, "limit": 1},
}
INVALID = {
    "fm26_get_data_status": {"probeLive": "bad"},
    "fm26_get_recruitment_board": {"unknown": 1},
    "fm26_compare_players": {"playerUniqueIds": [1001]},
    "fm26_refresh_data": {"unknown": 1},
    "fm26_create_shortlist_file": {"shortlistName": "x"},
    "fm26_get_club_context": {},
    "fm26_update_recruitment_case": {},
    "fm26_find_replacements": {"referencePlayerUniqueId": 1001, "managingClub": "Parity FC"},
    "fm26_plan_squad_moves": {"quotes": "bad"},
    "fm26_get_role_attributes": {"limit": "bad"},
    "fm26_get_staff_details": {},
    "fm26_find_players": {"position": "INVALID"},
    "fm26_optimize_lineup": {"lockedAssignments": "bad"},
    "fm26_transfer_shortlist": {},
    "fm26_recruit_for_tactic_slot": {"tacticSlot": 0, "managingClub": "Parity FC"},
    "fm26_get_staff_coaching_roles": {"unknown": 1},
    "fm26_find_clubs": {"limit": "bad"},
    "fm26_analyze_squad": {},
    "fm26_find_staff": {"coachingRole": "invalid"},
    "fm26_get_player_details": {},
}


def call(name, args, i):
    payload = {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": args}}
    req = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            body = json.load(r)
    except Exception as e:
        return {"transport_error": str(e)}
    result = body.get("result", body.get("error"))
    if isinstance(result, dict) and "content" in result:
        text = "\n".join(x.get("text", "") for x in result["content"] if x.get("type") == "text")
        try:
            content = json.loads(text)
        except Exception:
            content = text
        return {"isError": bool(result.get("isError", False)), "content": content}
    return result


out = {"success": {}, "invalid": {}}
i = 1
for kind, cases in [("success", SUCCESS), ("invalid", INVALID)]:
    for name, args in cases.items():
        print(kind, name, flush=True)
        out[kind][name] = {"arguments": args, "response": call(name, args, i)}
        i += 1
OUT.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n")
