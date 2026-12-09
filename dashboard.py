from pathlib import Path

import pandas as pd
import requests
import streamlit as st

api = "http://api:5000"
st.set_page_config(page_title="MSOE | Soccer analytics", layout="wide")
st.sidebar.title("MSOE Raiders")
st.title("Men’s soccer analytics")
page = st.sidebar.radio("Page", ["Season overview", "Match center", "Players", "Demo", "Usage"])
if page == "Usage":
    st.header("API usage")
    key = st.text_input("Admin key", type="password")
    if key:
        st.button("Refresh counts")
        try:
            usage = requests.get(f"{api}/admin/usage", headers={"X-Admin-Key": key}, timeout=5)
            if usage.status_code == 403:
                st.error("The admin key was rejected.")
            else:
                usage.raise_for_status()
                counts = pd.DataFrame(usage.json(), columns=["route", "status", "calls"])
                st.metric("Recorded requests", int(counts["calls"].sum()))
                st.dataframe(counts.rename(columns={"route": "Endpoint", "status": "HTTP status",
                                                    "calls": "Requests"}), hide_index=True)
                st.caption("Counts include requests completed before this refresh.")
        except requests.RequestException:
            st.error("Live request counts are unavailable.")
    st.subheader("Recorded load-test latency")
    st.caption("60-second Locust runs on the GCP VM. Times are in milliseconds.")
    samples = []
    for users in (1, 10, 30):
        path = Path(__file__).parent / "results" / f"api-{users}_stats.csv"
        if path.is_file():
            report = pd.read_csv(path)
            row = report.loc[report["Name"] == "Aggregated"].iloc[0]
            samples.append({"Users": users, "Median (ms)": int(row["50%"]), "p95 (ms)": int(row["95%"])})
    if samples:
        st.dataframe(samples, hide_index=True)
    else:
        st.info("The load-test results are unavailable.")
    st.stop()

try:
    response = requests.get(api + "/matches", timeout=5)
    response.raise_for_status()
    matches = response.json()
except requests.RequestException:
    st.error("Match data is unavailable.")
    st.stop()

years = sorted({m["season"] for m in matches}, reverse=True)
def record(games):
    wins = sum(m["gf"] > m["ga"] for m in games)
    losses = sum(m["gf"] < m["ga"] for m in games)
    return f"{wins}–{losses}–{len(games)-wins-losses}"


def season_stats(year):
    try:
        response = requests.get(f"{api}/seasons/{year}/statistics", timeout=5)
        response.raise_for_status()
        return response.json()
    except requests.RequestException:
        st.error("Season statistics are unavailable.")
        st.stop()


if page != "Demo":
    year = st.sidebar.selectbox("Season", years)
    other = next(y for y in years if y != year)
    games = [m for m in matches if m["season"] == year]
    details = season_stats(year)
    st.header(f"{year} · {page}")
    if page == "Season overview":
        previous = [m for m in matches if m["season"] == other]
        cards = st.columns(4)
        cards[0].metric("Record · W–L–D", record(games), border=True)
        for card, label, key in zip(cards[1:3], ["Goals scored", "Goals conceded"], ["gf", "ga"]):
            value = sum(m[key] for m in games)
            change = value - sum(m[key] for m in previous)
            card.metric(label, value, f"{change:+d} vs {other}", border=True,
                        delta_color="inverse" if key == "ga" else "normal")
        cards[3].metric("Clean sheets", sum(m["ga"] == 0 for m in games), border=True)
        left, right = st.columns([3, 2])
        with left:
            st.subheader("Match trends")
            metric = st.radio("Measure", ["Goals", "Shots", "Corners"], horizontal=True)
            trend = pd.DataFrame([details["matches"][m["match_id"]]["stats"][metric] for m in games],
                                 columns=["MSOE", "Opponent"], index=[m["match_id"] for m in games])
            st.line_chart(trend, color=["#b32340", "#42697d"], x_label="Match date", y_label=metric)
        with right:
            st.subheader("Season totals")
            totals = {field:[sum(m["stats"][field][i] for m in details["matches"].values())
                             for i in range(2)] for field in ["Shots","On target","Corners","Yellow cards","Red cards"]}
            totals["Fouls"] = details["season_fouls"]
            st.table(pd.DataFrame.from_dict(totals, orient="index", columns=["MSOE","Opponents"]))
        st.subheader("Results")
        st.dataframe(pd.DataFrame(games)[["match_id","opponent","venue","gf","ga"]].rename(columns={
            "match_id":"Date","opponent":"Opponent","venue":"Site","gf":"MSOE goals","ga":"Opponent goals"}),
            hide_index=True, use_container_width=True)
    elif page == "Match center":
        match = st.selectbox("Fixture", games, format_func=lambda m:f"{m['match_id']} · {m['opponent']}")
        box = details["matches"][match["match_id"]]
        st.subheader(f"MSOE  {match['gf']} – {match['ga']}  {match['opponent']}")
        st.caption(f"{match['match_id']} · {match['venue']}")
        left, right = st.columns(2)
        left.table(pd.DataFrame.from_dict(box["stats"], orient="index", columns=["MSOE","Opponent"]))
        right.subheader("MSOE goals")
        for goal in box["scoring"]:
            right.write(goal)
        if not box["scoring"]:
            right.write("No MSOE goals recorded.")
        right.caption("Scoring entries and assists as listed by MSOE Athletics.")
    else:
        frame = pd.DataFrame(details["players"])
        comparison = pd.DataFrame(season_stats(other)["players"])
        stat = st.selectbox("Rank players by", ["Goals","Assists","Points","Shots","On target","Minutes"])
        ranked = frame.sort_values([stat,"Player"], ascending=[False,True])
        st.subheader(f"Leaders in {stat.lower()}")
        st.bar_chart(ranked.head(6).set_index("Player")[stat], horizontal=True, sort=False, color="#a92239")
        st.subheader("Compare player seasons")
        options = sorted(set(frame.Player) | set(comparison.Player))
        selected = st.multiselect("Players", options, default=ranked.Player.head(2).tolist())
        both = pd.concat([frame.assign(Season=year), comparison.assign(Season=other)])
        st.dataframe(both[both.Player.isin(selected)].sort_values(["Player","Season"]), hide_index=True)
        st.subheader("Season roster statistics")
        st.dataframe(ranked, hide_index=True, use_container_width=True)
    st.caption(f"Source: [MSOE Athletics · {year} statistics]({details['source']})")
else:
    st.header("Match Win Prediction")
    st.caption(f"Retrospective prediction using only pre-match information. Held-out season {years[0]}.")
    m = st.selectbox("Historical match", [m for m in matches if m["season"] == years[0]],
                     format_func=lambda m: f"{m['match_id']} · {m['opponent']}")
    if st.button("Predict"):
        try:
            response = requests.get(f"{api}/matches/{m['match_id']}/prediction", timeout=35)
            response.raise_for_status()
            probability = response.json()["win_probability"]
            left, right = st.columns(2)
            left.metric("Estimated MSOE win probability", f"{probability:.1%}")
            result = "Win" if m["gf"] > m["ga"] else "Loss" if m["gf"] < m["ga"] else "Draw"
            right.metric("Actual MSOE result", f"{result} {m['gf']}–{m['ga']}")
        except requests.RequestException:
            st.warning("Prediction unavailable. Match results are still available on the dashboard.")
