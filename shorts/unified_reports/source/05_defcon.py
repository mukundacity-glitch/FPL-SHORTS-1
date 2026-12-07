# DEFCON · one full-page 20-team report

def defcon_team_data(boot):
    players = pd.DataFrame(boot["elements"]).copy()
    if "element_type" not in players or "minutes" not in players:
        raise ValueError("Required FPL player fields are missing")
    outfield = players[players["element_type"].isin((2, 3, 4))].copy()
    explicit = pd.to_numeric(outfield.get("defensive_contribution", pd.Series(dtype=float)), errors="coerce")
    if len(explicit) == len(outfield) and explicit.notna().any():
        outfield["defcon_actions"] = explicit.fillna(0)
        provenance = "FPL defensive_contribution season actions"
    else:
        needed = {"clearances_blocks_interceptions", "tackles", "recoveries"}
        if not needed.issubset(outfield.columns):
            raise ValueError("No FPL DEFCON action data in bootstrap. Check API fields before publishing.")
        cbi = pd.to_numeric(outfield["clearances_blocks_interceptions"], errors="coerce").fillna(0)
        tackles = pd.to_numeric(outfield["tackles"], errors="coerce").fillna(0)
        recoveries = pd.to_numeric(outfield["recoveries"], errors="coerce").fillna(0)
        outfield["defcon_actions"] = cbi + tackles + np.where(outfield["element_type"].isin([3, 4]), recoveries, 0)
        provenance = "FPL CBI + tackles (+ recoveries for MID/FWD)"
    outfield["mins"] = pd.to_numeric(outfield["minutes"], errors="coerce").fillna(0)
    position_names = {2: "defenders", 3: "midfielders", 4: "forwards"}
    outfield["category"] = outfield["element_type"].map(position_names)
    totals = outfield.pivot_table(index="team", columns="category", values="defcon_actions", aggfunc="sum", fill_value=0)
    for position in position_names.values():
        if position not in totals:
            totals[position] = 0.0
    totals = totals[list(position_names.values())].copy()
    totals["actions"] = totals.sum(axis=1)
    totals["minutes"] = outfield.groupby("team")["mins"].sum()
    totals["actions90"] = (totals["actions"] * 90 / totals["minutes"].replace(0, np.nan)).fillna(0)
    names = teams_table(boot).set_index("id")["name"]
    totals.insert(0, "team", names.reindex(totals.index).values)
    team_players = {}
    sorted_players = outfield.sort_values(["defcon_actions", "id"], ascending=[False, True])
    for team_id, group in sorted_players.groupby("team", sort=False):
        team_players[names.loc[team_id]] = [
            {"id": int(rec.id), "name": str(rec.web_name), "price": getattr(rec, "now_cost", None), "own": getattr(rec, "selected_by_percent", None), "value": float(rec.defcon_actions),
             "code": str(getattr(rec, "code", "")), "photo": str(getattr(rec, "photo", "")),
             "role": position_names[int(rec.element_type)]}
            for rec in group.head(3).itertuples(index=False)
        ]
    columns = [("defenders", "DEF", "#27AE60"), ("midfielders", "MID", "#3B82F6"), ("forwards", "FWD", "#F28C38")]
    return totals.reset_index(drop=True), columns, team_players, provenance


def defcon_main(argv=None):
    args = parse(argv)
    root_dir = resolve_out_dir(args.out_dir)
    out_dir = root_dir / "DEFCON"
    asset_dir = root_dir / "_assets"
    clear_report_folder(out_dir)

    boot = fpl_bootstrap()
    period = reporting_period(boot, fpl_fixtures())
    gw = period["gameweek"]
    if gw == 0:
        print("No completed gameweek; DEFCON not generated.")
        return None

    period_boot = cumulative_player_bootstrap(
        boot, period, ("minutes", "defensive_contribution", "goals_scored"), asset_dir / "fpl_event_data")
    stats, categories, top_players, provenance = defcon_team_data(period_boot)
    shares, cats = prepare(stats, categories, sort="share")
    shares = shares.sort_values("actions", ascending=False).reset_index(drop=True)
    if len(shares) != len(boot["teams"]) or shares["team"].nunique() != len(boot["teams"]):
        raise ValueError("DEFCON must contain every Premier League club exactly once")

    team_info = teams_table(boot)
    short = dict(zip(team_info["name"], team_info["short_name"]))
    badges = {} if args.no_logos else load_logos(boot, asset_dir / "badges")
    pictures = {}  # Player portraits intentionally disabled
    load_fonts(asset_dir / "fonts")
    logo = resolve_logo(args.logo, asset_dir)

    season = period["season"]
    subtitle_base = f"Cumulative team defensive actions by position | Premier League {season} | GW1–GW{gw}"
    footer = f"FPL action data | {period['range']} | {period['status']} | {dt.date.today():%d.%m.%Y}"
    subtitle_base += " | Provisional" if period["provisional"] else ""
    note = "DEFCON actions, not FPL points. /90 uses summed outfield player-minutes; actions credited to current clubs."

    outputs = _output_paths(out_dir)
    texts = _text_paths(out_dir)

    _draw_ranked_chart(shares, cats, "THE DEFCON REPORT", subtitle_base, footer, str(outputs['1']),
                       badges, short, args.channel, logo, note, top_players, pictures,
                       mode="defcon", layout="1", rank_offset=0)
    _save_text(texts['1'], _defcon_post_for_section(
        shares, gw, args.channel, "All 20 teams", season, top_players, period["provisional"]))
    _save_report_metadata(out_dir / "1.metadata.json", period, {
        "report": "DEFCON", "total_actions": float(shares["actions"].sum()),
        "total_player_minutes": float(shares["minutes"].sum()),
        "team_count": len(shares), "method": provenance,
    })
    clear_report_folder(out_dir)
    print(f"DEFCON: {period['range']}, {period['fixture_count']} fixtures; {period['status']}.")
    if in_colab():
        display(IPImage(str(outputs['1'])))
    return outputs
