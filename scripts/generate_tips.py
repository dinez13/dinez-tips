import datetime
import json
import os
import time
import urllib.error
import urllib.request

# Championnats majeurs et fiables (Europe + quelques grandes ligues mondiales)
TOP_LEAGUE_IDS = [
    39,   # Premier League (Angleterre)
    140,  # La Liga (Espagne)
    135,  # Serie A (Italie)
    78,   # Bundesliga (Allemagne)
    61,   # Ligue 1 (France)
    2,    # UEFA Champions League
    3,    # UEFA Europa League
    848,  # UEFA Conference League
    88,   # Eredivisie (Pays-Bas)
    94,   # Primeira Liga (Portugal)
    203,  # Süper Lig (Turquie)
    144,  # Jupiler Pro League (Belgique)
    179,  # Premiership (Écosse)
    40,   # Championship (Angleterre)
    45,   # FA Cup
    48,   # EFL Cup
    143,  # Copa del Rey
    137,  # Coppa Italia
    81,   # DFB Pokal
    66,   # Coupe de France
    307,  # Saudi Pro League (Arabie Saoudite)
    71,   # Serie A (Brésil)
    128,  # Liga Profesional (Argentine)
    253,  # MLS (USA)
]

CANDIDATES_TO_SCAN = 10  # Matchs analysés (répartis dans des ligues différentes)
MAX_PER_LEAGUE = 1       # 1 match max par championnat (passe à 2 si tu veux)
FINAL_PICKS = 5          # Nombre de matchs gardés pour le combiné (4 ou 5)
MIN_ODD = 1.35           # Cote minimale par match
MAX_ODD = 2.25           # Cote maximale par match
REQUEST_DELAY = 7.0      # Pause anti-429 entre chaque appel API-Football


def get_today_local_date():
    tz = datetime.timezone(datetime.timedelta(hours=1))
    now = datetime.datetime.now(tz)
    return now.strftime("%Y-%m-%d"), now.strftime("%d/%m/%Y — %H:%M")


def api_get(url: str, api_key: str, retries: int = 2):
    req = urllib.request.Request(
        url,
        headers={
            "x-apisports-key": api_key,
            "User-Agent": "dinez-tips-bot/1.0",
        },
    )
    for attempt in range(retries + 1):
        time.sleep(REQUEST_DELAY)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                status = getattr(resp, "status", 200)
                raw = resp.read().decode("utf-8")
                return status, json.loads(raw)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:300]
            if e.code == 429 and attempt < retries:
                print(f"[DINEZ] 429 rate limit, waiting 15s (retry {attempt + 1}/{retries})...")
                time.sleep(15)
                continue
            print(f"[DINEZ] HTTPError {e.code} on {url}: {body}")
            return e.code, None
        except Exception as e:
            print(f"[DINEZ] Request error on {url}: {e}")
            return 0, None
    return 429, None


def parse_percent(val):
    if not val:
        return 0
    try:
        return int(str(val).replace("%", "").strip())
    except ValueError:
        return 0


def parse_float(val):
    try:
        return float(str(val).replace(",", ".").strip())
    except (ValueError, TypeError):
        return None


def extract_odds_map(fixture_id: int, api_key: str):
    url = f"https://v3.football.api-sports.io/odds?fixture={fixture_id}"
    status, data = api_get(url, api_key)
    odds_map = {"1": None, "X": None, "2": None, "1X": None, "X2": None, "over_25": None, "gg_yes": None}
    if status != 200 or not data:
        return odds_map

    resp_list = data.get("response") or []
    if not resp_list:
        return odds_map

    bookmakers = resp_list[0].get("bookmakers") or []
    bookmakers.sort(key=lambda b: 0 if "bet365" in (b.get("name") or "").lower() else 1)

    for chosen in bookmakers:
        for bet in chosen.get("bets") or []:
            name = (bet.get("name") or "").lower()
            values = bet.get("values") or []

            if "match winner" in name:
                for v in values:
                    val = str(v.get("value"))
                    odd = parse_float(v.get("odd"))
                    if val in ("Home", "1") and odds_map["1"] is None:
                        odds_map["1"] = odd
                    elif val in ("Draw", "X") and odds_map["X"] is None:
                        odds_map["X"] = odd
                    elif val in ("Away", "2") and odds_map["2"] is None:
                        odds_map["2"] = odd

            elif "double chance" in name:
                for v in values:
                    val = str(v.get("value")).lower()
                    odd = parse_float(v.get("odd"))
                    if val in ("home/draw", "1x") and odds_map["1X"] is None:
                        odds_map["1X"] = odd
                    elif val in ("draw/away", "x2") and odds_map["X2"] is None:
                        odds_map["X2"] = odd

            elif "goals over/under" in name:
                for v in values:
                    if str(v.get("value")).lower() == "over 2.5" and odds_map["over_25"] is None:
                        odds_map["over_25"] = parse_float(v.get("odd"))

            elif "both teams score" in name:
                for v in values:
                    if str(v.get("value")).lower() == "yes" and odds_map["gg_yes"] is None:
                        odds_map["gg_yes"] = parse_float(v.get("odd"))

    return odds_map


def build_value_pick(fixture_id: int, api_key: str, home: str, away: str):
    url = f"https://v3.football.api-sports.io/predictions?fixture={fixture_id}"
    status, data = api_get(url, api_key)
    odds_map = extract_odds_map(fixture_id, api_key)

    p_home = p_draw = p_away = 0
    under_over = ""

    if status == 200 and data and (data.get("response") or []):
        item = data["response"][0]
        pred = item.get("predictions") or {}
        percent = pred.get("percent") or {}
        under_over = (pred.get("under_over") or "").strip()
        p_home = parse_percent(percent.get("home"))
        p_draw = parse_percent(percent.get("draw"))
        p_away = parse_percent(percent.get("away"))

    all_options = [
        ("1X2", f"Victoire {home}", f"{home} Win", odds_map["1"], p_home),
        ("1X2", f"Victoire {away}", f"{away} Win", odds_map["2"], p_away),
        ("Double chance", f"{home} ou Nul (1X)", f"{home} or Draw (1X)", odds_map["1X"], p_home + p_draw),
        ("Double chance", f"{away} ou Nul (X2)", f"{away} or Draw (X2)", odds_map["X2"], p_away + p_draw),
        ("Buts", "+2.5 buts", "Over 2.5 Goals", odds_map["over_25"], 68 if ("+2.5" in under_over or "+3.5" in under_over) else 52),
        ("GG / BTTS", "Les 2 équipes marquent (GG)", "Both Teams to Score", odds_map["gg_yes"], 66 if (p_home >= 30 and p_away >= 30) else 50),
    ]

    with_odds = [opt for opt in all_options if opt[3] is not None]
    if not with_odds:
        return "À analyser", "To analyze", "1X2", None, None

    in_zone = [opt for opt in with_odds if MIN_ODD <= opt[3] <= MAX_ODD]

    if in_zone:
        in_zone.sort(key=lambda o: (o[4], o[3]), reverse=True)
        market, pick_fr, pick_en, odd, conf = in_zone[0]
        return pick_fr, pick_en, market, odd, conf

    with_odds.sort(key=lambda o: abs(o[3] - 1.50))
    market, pick_fr, pick_en, odd, conf = with_odds[0]
    return pick_fr, pick_en, market, odd, conf


def fetch_matches(date_str: str, api_key: str):
    url = f"https://v3.football.api-sports.io/fixtures?date={date_str}&timezone=Africa/Tunis"
    status, data = api_get(url, api_key)
    print(f"[DINEZ] HTTP {status} for {date_str}")
    if status != 200 or not data:
        return []

    raw_matches = data.get("response", [])
    print(f"[DINEZ] API-Football total matches for {date_str}: {len(raw_matches)}")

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

        filtered.append((priority, time_str, fixture_id, league_id, league, home, away))

    filtered.sort(key=lambda x: (x[0], x[1]))

    # Passe 1 : 1 match maximum par championnat pour varier partout
    top_candidates = []
    league_counts = {}
    for row in filtered:
        lid = row[3]
        if league_counts.get(lid, 0) < MAX_PER_LEAGUE:
            top_candidates.append(row)
            league_counts[lid] = league_counts.get(lid, 0) + 1
            if len(top_candidates) >= CANDIDATES_TO_SCAN:
                break

    # Passe 2 : s'il n'y a pas assez de ligues différentes aujourd'hui, on complète
    if len(top_candidates) < CANDIDATES_TO_SCAN:
        chosen_ids = {r[2] for r in top_candidates}
        for row in filtered:
            if row[2] not in chosen_ids:
                top_candidates.append(row)
                chosen_ids.add(row[2])
                if len(top_candidates) >= CANDIDATES_TO_SCAN:
                    break

    print(f"[DINEZ] Scanning {len(top_candidates)} diversified matches across {len(league_counts)} leagues")

    matches = []
    for _, time_str, fixture_id, _, league, home, away in top_candidates:
        if fixture_id:
            pick_fr, pick_en, market, odd, conf = build_value_pick(fixture_id, api_key, home, away)
        else:
            pick_fr, pick_en, market, odd, conf = "À analyser", "To analyze", "1X2", None, None

        if odd is not None:
            matches.append(
                {
                    "league": league,
                    "time": time_str,
                    "home": home,
                    "away": away,
                    "market": market,
                    "pickFr": pick_fr,
                    "pickEn": pick_en,
                    "odd": odd,
                    "confidence": conf,
                }
            )

    matches.sort(
        key=lambda m: (
            1 if (MIN_ODD <= m["odd"] <= MAX_ODD) else 0,
            m["confidence"] or 0,
            m["odd"],
        ),
        reverse=True,
    )
    selected = matches[:FINAL_PICKS]

    total_odd = 1.0
    for m in selected:
        total_odd *= m["odd"]

    print(
        f"[DINEZ] Done: {len(selected)} picks selected | Combined odd: {total_odd:.2f}"
    )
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
