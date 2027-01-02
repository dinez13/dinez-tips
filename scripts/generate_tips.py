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

MAX_MATCHES = 8  # Tu peux changer entre 5 et 10


def get_today_local_date():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    now = datetime.datetime.now(tz)
    return now.strftime("%Y-%m-%d"), now.strftime("%d/%m/%Y — %H:%M")


def api_get(url: str, api_key: str):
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
            return status, json.loads(raw)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:300]
        print(f"[DINEZ] HTTPError {e.code} on {url}: {body}")
        return e.code, None
    except Exception as e:
        print(f"[DINEZ] Request error on {url}: {e}")
        return 0, None


def parse_percent(val):
    if not val:
        return 0
    try:
        return int(str(val).replace("%", "").strip())
    except ValueError:
        return 0


def fetch_prediction(fixture_id: int, api_key: str, home_name: str, away_name: str):
    url = f"https://v3.football.api-sports.io/predictions?fixture={fixture_id}"
    status, data = api_get(url, api_key)
    if status != 200 or not data:
        return "À analyser", "To analyze", None

    resp_list = data.get("response") or []
    if not resp_list:
        return "À analyser", "To analyze", None

    pred = (resp_list[0].get("predictions") or {})
    percent = pred.get("percent") or {}
    advice = pred.get("advice") or ""

    p_home = parse_percent(percent.get("home"))
    p_draw = parse_percent(percent.get("draw"))
    p_away = parse_percent(percent.get("away"))

    # Traduction simple & propre du pronostic le plus probable
    if p_home >= p_away and p_home >= p_draw:
        if p_home >= 55:
            pick_fr = f"Victoire {home_name}"
            pick_en = f"{home_name} Win"
            conf = p_home
        else:
            pick_fr = f"{home_name} ou Nul (1X)"
            pick_en = f"{home_name} or Draw (1X)"
            conf = p_home + p_draw
    elif p_away >= p_home and p_away >= p_draw:
        if p_away >= 55:
            pick_fr = f"Victoire {away_name}"
            pick_en = f"{away_name} Win"
            conf = p_away
        else:
            pick_fr = f"{away_name} ou Nul (X2)"
            pick_en = f"{away_name} or Draw (X2)"
            conf = p_away + p_draw
    else:
        pick_fr = advice if advice else "Match serré (Nul)"
        pick_en = advice if advice else "Close match (Draw)"
        conf = max(p_home, p_draw, p_away) or None

    return pick_fr, pick_en, conf


def fetch_matches(date_str: str, api_key: str):
    url = f"https://v3.football.api-sports.io/fixtures?date={date_str}&timezone=Africa/Tunis"
    status, data = api_get(url, api_key)
    print(f"[DINEZ] HTTP {status} for {date_str}")
    if status != 200 or not data:
        return []

    raw_matches = data.get("response", [])
    print(f"[DINEZ] API-Football total matches for {date_str}: {len(raw_matches)}")

    if data.get("errors"):
        print(f"[DINEZ] API-Football errors: {data['errors']}")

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

        fixture_id = fixture.get("id")
        home = (teams.get("home") or {}).get("name") or "TBD"
        away = (teams.get("away") or {}).get("name") or "TBD"
        league = league_info.get("name") or "Football"
        priority = TOP_LEAGUE_IDS.index(league_id)

        filtered.append((priority, time_str, fixture_id, league, home, away))

    # Tri par importance de la ligue puis par heure
    filtered.sort(key=lambda x: (x[0], x[1]))
    top_candidates = filtered[:MAX_MATCHES]

    matches = []
    for _, time_str, fixture_id, league, home, away in top_candidates:
        if fixture_id:
            pick_fr, pick_en, conf = fetch_prediction(fixture_id, api_key, home, away)
        else:
            pick_fr, pick_en, conf = "À analyser", "To analyze", None

        matches.append(
            {
                "league": league,
                "time": time_str,
                "home": home,
                "away": away,
                "pickFr": pick_fr,
                "pickEn": pick_en,
                "odd": None,
                "confidence": conf,
            }
        )

    # On met les pronostics les plus confiants en haut de la page
    matches.sort(key=lambda m: (m["confidence"] or 0), reverse=True)
    print(f"[DINEZ] Selected matches with predictions: {len(matches)}")
    return matches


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
