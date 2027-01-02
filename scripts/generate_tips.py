import datetime
import json
import os
import urllib.error
import urllib.request

# IDs officiels des grandes ligues/coupes sur API-Football (triées par priorité)
TOP_LEAGUE_IDS = [
    39,   # Premier League (Angleterre)
    140,  # La Liga (Espagne)
    135,  # Serie A (Italie)
    78,   # Bundesliga (Allemagne)
    61,   # Ligue 1 (France)
    2,    # UEFA Champions League
    3,    # UEFA Europa League
    848,  # UEFA Conference League
    40,   # Championship (Angleterre)
    45,   # FA Cup
    48,   # EFL Cup
    143,  # Copa del Rey
    137,  # Coppa Italia
    81,   # DFB Pokal
    66,   # Coupe de France
    88,   # Eredivisie (Pays-Bas)
    94,   # Primeira Liga (Portugal)
    203,  # Süper Lig (Turquie)
    179,  # Premiership (Écosse)
    144,  # Jupiler Pro League (Belgique)
]

MAX_MATCHES = 8  # Tu peux changer entre 5 et 10 si tu veux


def get_today_local_date():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    now = datetime.datetime.now(tz)
    return now.strftime("%Y-%m-%d"), now.strftime("%d/%m/%Y — %H:%M")


def fetch_matches(date_str: str, api_key: str):
    url = f"https://v3.football.api-sports.io/fixtures?date={date_str}&timezone=Africa/Tunis"
    req = urllib.request.Request(
        url,
        headers={
            "x-apisports-key": api_key,
            "User-Agent": "dinez-tips-bot/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            status = getattr(resp, "status", 200)
            raw = resp.read().decode("utf-8")
            data = json.loads(raw)
            print(f"[DINEZ] HTTP {status} for {date_str}")
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        print(f"[DINEZ] HTTPError {e.code} for {date_str}: {body}")
        return []
    except Exception as e:
        print(f"[DINEZ] Request error for {date_str}: {e}")
        return []

    raw_matches = data.get("response", [])
    print(f"[DINEZ] API-Football total matches for {date_str}: {len(raw_matches)}")

    if data.get("errors"):
        print(f"[DINEZ] API-Football errors: {data['errors']}")

    # On garde uniquement les grandes ligues
    filtered = []
    for item in raw_matches:
        league_info = item.get("league") or {}
        league_id = league_info.get("id")
        if league_id not in TOP_LEAGUE_IDS:
            continue

        fixture = item.get("fixture") or {}
        teams = item.get("teams") or {}

        utc_date = fixture.get("date", "")
        time_str = ""
        if "T" in utc_date:
            dt = datetime.datetime.fromisoformat(utc_date.replace("Z", "+00:00"))
            dt_local = dt.astimezone(datetime.timezone(datetime.timedelta(hours=1)))
            time_str = dt_local.strftime("%H:%M")

        home = (teams.get("home") or {}).get("name") or "TBD"
        away = (teams.get("away") or {}).get("name") or "TBD"
        league = league_info.get("name") or "Football"

        priority = TOP_LEAGUE_IDS.index(league_id)

        filtered.append(
            (
                priority,
                time_str,
                {
                    "league": league,
                    "time": time_str,
                    "home": home,
                    "away": away,
                    "pickFr": "À analyser",
                    "pickEn": "To analyze",
                    "odd": None,
                    "confidence": None,
                },
            )
        )

    # Tri par importance de la ligue, puis par heure
    filtered.sort(key=lambda x: (x[0], x[1]))

    # On garde au maximum MAX_MATCHES matchs
    selected = [m[2] for m in filtered[:MAX_MATCHES]]
    print(f"[DINEZ] Selected top matches for {date_str}: {len(selected)}")
    return selected


def main():
    api_key = os.environ.get("API_FOOTBALL_KEY", "").strip()
    if not api_key:
        raise RuntimeError("Missing API_FOOTBALL_KEY secret in GitHub Actions.")

    today_iso, label = get_today_local_date()
    matches = fetch_matches(today_iso, api_key)

    payload = {
        "matchDate": today_iso,
        "updatedLabel": label,
        "source": "api-football",
        "matches": matches,
    }

    with open("tips.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
