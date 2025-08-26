import streamlit as st
import pandas as pd
from pathlib import Path
import re
from urllib.parse import quote, unquote

st.set_page_config(page_title="Athlete Performance Filters", layout="wide")

st.markdown(
    """
    <style>
    /* -------- st.dataframe (AG Grid) -------- */
    [data-testid="stDataFrame"] .st-ag-theme .ag-cell,
    [data-testid="stDataFrame"] .st-ag-theme .ag-header-cell,
    [data-testid="stDataFrame"] .st-ag-theme .ag-header-group-cell {
        display: flex;
        align-items: center;
        justify-content: center;   /* horizontal center */
        text-align: center !important;
    }

    /* -------- st.table (static HTML table) -------- */
    [data-testid="stTable"] table th,
    [data-testid="stTable"] table td {
        text-align: center !important;
    }

    /* Keep top-left nav buttons visually tight */
    .top-left-actions .element-container {
        margin-bottom: 0.25rem;
    }
    </style>
    """,
    unsafe_allow_html=True
)

# Fixed "today" for reproducibility (America/New_York; Aug 15, 2025)
TODAY = pd.Timestamp("2025-08-15").date()

# --- Load data ---
DEFAULT_FILES = ["2025-top500.csv", "race_data.csv"]
dfs = []
race_df = None
top_df = None
for fname in DEFAULT_FILES:
    p = Path(fname)
    if p.exists():
        tmp = pd.read_csv(p)
        tmp.columns = tmp.columns.str.strip()
        dfs.append(tmp)
        name_lower = p.name.lower()
        if name_lower == "race_data.csv":
            race_df = tmp.copy()
        elif name_lower == "2025-top500.csv":
            top_df = tmp.copy()

if not dfs:
    uploaded = st.file_uploader("Upload CSV(s)", type="csv", accept_multiple_files=True)
    if uploaded:
        for f in uploaded:
            tmp = pd.read_csv(f)
            tmp.columns = tmp.columns.str.strip()
            dfs.append(tmp)
            name_lower = getattr(f, "name", "").lower()
            if name_lower == "race_data.csv":
                race_df = tmp.copy()
            elif name_lower == "2025-top500.csv":
                top_df = tmp.copy()
    else:
        st.stop()

df = pd.concat(dfs, ignore_index=True)
df.columns = df.columns.str.strip()

# --- Prepare olympics/nation/DOB/Instagram from top_df (if available) ---
if top_df is not None:
    top_df.columns = top_df.columns.str.strip()
    for c in ["Olympics_Participation", "Nation", "DOB", "AthleteID",
              "Instagram Username", "Instagram Followers", "Instagram URL"]:
        if c not in top_df.columns:
            top_df[c] = pd.NA

    top_df["Olympics_Participation"] = (
        top_df["Olympics_Participation"].astype(str).str.strip().str.title()
    )

    top_df["DOB"] = pd.to_datetime(top_df["DOB"], errors="coerce").dt.date
    top_df["Instagram Followers"] = pd.to_numeric(top_df["Instagram Followers"], errors="coerce")

    def _mk_ig_url(u):
        if pd.isna(u) or str(u).strip() == "":
            return pd.NA
        u = str(u).strip()
        return f"https://www.instagram.com/{u}/?hl=en"

    if "Instagram Username" in top_df.columns:
        need_url = top_df["Instagram URL"].isna() | (top_df["Instagram URL"].astype(str).str.strip() == "")
        top_df.loc[need_url, "Instagram URL"] = top_df.loc[need_url, "Instagram Username"].apply(_mk_ig_url)

# --- Types for full df (PB computation) ---
if "Mark" in df.columns:
    df["Mark"] = pd.to_numeric(df["Mark"], errors="coerce")
if "Year" in df.columns:
    df["Year"] = pd.to_numeric(df["Year"], errors="coerce").astype("Int64")
else:
    df["Year"] = pd.NA

# --- Normalize disciplines to 100m/200m/400m for PB computation ---
def normalize_event(x: str):
    if not isinstance(x, str):
        return None
    s = x.strip().lower()
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s)
    s = s.replace("metres", "m").replace("meters", "m")
    m = re.search(r"\b(100|200|400)\s*m\b", s)
    if m:
        return f"{m.group(1)}m"
    return None

if "Discipline" in df.columns:
    df["disc_norm"] = df["Discipline"].apply(normalize_event)
else:
    df["disc_norm"] = None

df_norm = df[df["disc_norm"].isin(["100m", "200m", "400m"])] \
            .dropna(subset=["Athlete", "Mark"], how="any").copy()

# ---- PB rows per athlete/event ----
if not df_norm.empty:
    df_norm_sorted = df_norm.sort_values(["Athlete", "disc_norm", "Mark", "Year"],
                                         ascending=[True, True, True, True])
    pb_rows = df_norm_sorted.groupby(["Athlete", "disc_norm"], as_index=False).head(1)
else:
    pb_rows = pd.DataFrame(columns=["Athlete", "disc_norm", "Mark", "Year"])

# Pivot for marks and years (PBs)
if not pb_rows.empty:
    pb_marks = pb_rows.pivot(index="Athlete", columns="disc_norm", values="Mark")
    pb_years = pb_rows.pivot(index="Athlete", columns="disc_norm", values="Year")
else:
    pb_marks = pd.DataFrame()
    pb_years = pd.DataFrame()

EVENTS = ["100m", "200m", "400m"]
existing_events = [e for e in EVENTS if e in pb_marks.columns]

# Aggregate PB table
pb_agg = pd.DataFrame(index=pb_marks.index)
for e in existing_events:
    pb_agg[e] = pb_marks[e]
    pb_agg[f"{e} Year"] = pb_years[e]
pb_agg = pb_agg.reset_index()  # "Athlete" column

# --- Build roster (keep Instagram cols here) ---
if top_df is not None and "Athlete" in top_df.columns:
    roster_cols = [
        "Athlete", "Nation", "DOB", "Olympics_Participation", "AthleteID",
        "Instagram Username", "Instagram Followers", "Instagram URL"
    ]
    for c in roster_cols:
        if c not in top_df.columns:
            top_df[c] = pd.NA
    roster = (top_df[roster_cols]
              .dropna(subset=["Athlete"])
              .drop_duplicates(subset=["Athlete"]))
else:
    roster = pb_agg[["Athlete"]].copy()
    roster["Nation"] = pd.NA
    roster["DOB"] = pd.NaT
    roster["Olympics_Participation"] = pd.NA
    roster["AthleteID"] = pd.NA
    roster["Instagram Username"] = pd.NA
    roster["Instagram Followers"] = pd.NA
    roster["Instagram URL"] = pd.NA

# Fill missing AthleteID from df if available
if {"Athlete", "AthleteID"}.issubset(df.columns):
    id_map = (df[["Athlete", "AthleteID"]]
              .dropna(subset=["Athlete"])
              .drop_duplicates(subset=["Athlete"]))
    roster = roster.merge(id_map, on="Athlete", how="left", suffixes=("", "_fromdf"))
    if "AthleteID_fromdf" in roster.columns:
        roster["AthleteID"] = roster["AthleteID"].fillna(roster["AthleteID_fromdf"])
        roster.drop(columns=["AthleteID_fromdf"], inplace=True)

# Compute Age
def compute_age(d):
    if pd.isna(d):
        return pd.NA
    try:
        return int((pd.Timestamp(TODAY) - pd.Timestamp(d)).days // 365.25)
    except Exception:
        return pd.NA

roster["Age"] = pd.to_datetime(roster["DOB"], errors="coerce").dt.date.apply(compute_age).astype("Int64")

# Merge PBs into roster
combined = roster.merge(pb_agg, on="Athlete", how="left")

# --- Representatives CSV (optional) ---
reps_df = None
for _p in [Path("top500_athletes_reps.csv"), Path("/mnt/data/top500_athletes_reps.csv")]:
    if _p.exists():
        reps_df = pd.read_csv(_p)
        break

if reps_df is None:
    st.sidebar.markdown("### Representatives CSV")
    _upload_reps = st.sidebar.file_uploader(
        "Upload representatives CSV (optional)", type="csv", key="reps_csv"
    )
    if _upload_reps is not None:
        reps_df = pd.read_csv(_upload_reps)

# Merge representatives
REP_COLS_ORDER = [
    "Representative Name",
    "Representative Email",
    "Representative Phone",
    "Representative Mobile",
    "Representative Website",
    "Representative Country",
    "Representative Country Code",
]

if reps_df is not None and "Athlete" in reps_df.columns:
    reps_df.columns = reps_df.columns.str.strip()
    if "Athlete ID" in reps_df.columns and "AthleteID" not in reps_df.columns:
        reps_df = reps_df.rename(columns={"Athlete ID": "AthleteID"})

    keep = ["Athlete", "AthleteID"] + [c for c in REP_COLS_ORDER if c in reps_df.columns]
    reps_df = reps_df[[c for c in keep if c in reps_df.columns]].copy()
    reps_df["Athlete"] = reps_df["Athlete"].astype(str).str.strip()

    dedup_keys = [c for c in ["Athlete", "AthleteID"] if c in reps_df.columns]
    reps_dedup = reps_df.drop_duplicates(subset=dedup_keys if dedup_keys else ["Athlete"])

    if {"Athlete", "AthleteID"}.issubset(reps_dedup.columns):
        combined = combined.merge(
            reps_dedup,
            on=["Athlete", "AthleteID"],
            how="left",
            suffixes=("", "_repdup")
        )
    else:
        combined = combined.merge(
            reps_dedup,
            on=["Athlete"],
            how="left",
            suffixes=("", "_repdup")
        )

    missing_mask = pd.Series(False, index=combined.index)
    if any(c in combined.columns for c in REP_COLS_ORDER):
        base_col = next((c for c in REP_COLS_ORDER if c in combined.columns), None)
        if base_col is not None:
            missing_mask = combined[base_col].isna()

    reps_by_name = reps_dedup.drop(columns=["AthleteID"], errors="ignore")
    if not reps_by_name.empty and missing_mask.any():
        fallback = combined.loc[missing_mask, ["Athlete"]].merge(
            reps_by_name, on="Athlete", how="left", suffixes=("", "_byname")
        )
        for col in REP_COLS_ORDER:
            if col in combined.columns and f"{col}_byname" in fallback.columns:
                combined.loc[missing_mask, col] = combined.loc[missing_mask, col].fillna(
                    fallback[f"{col}_byname"].values
                )

    drop_extras = [c for c in combined.columns if c.endswith("_repdup") or c.endswith("_byname")]
    if drop_extras:
        combined.drop(columns=drop_extras, inplace=True)

# --- World Records CSV (optional) ---
wr_df = None
for _p in [Path("world_records.csv"), Path("/mnt/data/world_records.csv")]:
    if _p.exists():
        wr_df = pd.read_csv(_p)
        break

if wr_df is not None:
    wr_df.columns = wr_df.columns.str.strip()  # fixed typo
    rename_map = {
        "discipline": "Discipline",
        "athlete": "Athlete",
        "athleteid": "AthleteID",
        "world record time": "World Record Time",
        "competition": "Competition",
        "venue": "Venue",
        "wind": "Wind",
        "date": "Date",
        "year": "Year",
        "place": "Place",
        "event": "Event",
    }
    wr_df = wr_df.rename(columns={k: v for k, v in rename_map.items() if k in wr_df.columns})

    if "Year" not in wr_df.columns and "Date" in wr_df.columns:
        wr_df["Date"] = pd.to_datetime(wr_df["Date"], errors="coerce")
        wr_df["Year"] = wr_df["Date"].dt.year
    if "Year" in wr_df.columns:
        wr_df["Year"] = pd.to_numeric(wr_df["Year"], errors="coerce").astype("Int64")
else:
    st.sidebar.info("`world_records.csv` not found. WR sections will be hidden.")

# ---------------------------
# URL / Navigation helpers (ONLY st.query_params)
# ---------------------------
def back_to_list(*remove_keys: str):
    """
    Remove selected query params (e.g., 'athlete' or 'rep') and keep others.
    Ensures URL no longer has ?athlete=... or ?rep=... after clicking.
    """
    # Read current params
    curr = dict(st.query_params)
    # Drop keys we want to remove
    for k in remove_keys:
        curr.pop(k, None)
    # Rewrite query params atomically
    st.query_params.clear()
    if curr:
        st.query_params.update(curr)
    # Force rerun so the list view renders immediately
    st.rerun()

# ---------------------------
# Read query params (ONLY st.query_params)
# ---------------------------
qp = st.query_params
athlete_param = qp.get("athlete", None)
rep_param = qp.get("rep", None)

# ---------------------------
# REPRESENTATIVE PROFILE VIEW
# ---------------------------
if rep_param:
    # --- Top-left actions (Back / Full list) ---
    with st.container():
        cols_nav = st.columns([1, 8, 1])
        with cols_nav[0]:
            with st.container():
                st.markdown('<div class="top-left-actions">', unsafe_allow_html=True)
                if st.button("← Back to list", key="back_from_rep_top"):
                    back_to_list("rep")
                st.markdown("[Open full list](/)")
                st.markdown("</div>", unsafe_allow_html=True)

    # Header
    rep_name = unquote(rep_param)
    st.title(rep_name)

    REP_INFO_COLS = [
        "Representative Name",
        "Representative Email",
        "Representative Phone",
        "Representative Mobile",
        "Representative Website",
        "Representative Country",
        "Representative Country Code",
    ]
    avail_cols = [c for c in REP_INFO_COLS if c in combined.columns]

    if not avail_cols:
        st.warning("No representative details available in the current dataset.")
    else:
        rep_rows = combined[
            (combined.get("Representative Name", pd.Series(dtype=str)) == rep_name)
        ].copy()

        if rep_rows.empty:
            st.warning("No representative details found for this name.")
        else:
            rep_info = rep_rows[avail_cols].drop_duplicates().head(1)
            st.subheader("Details")
            st.dataframe(rep_info, use_container_width=True, hide_index=True)

            if "Athlete" in rep_rows.columns:
                athletes_list = rep_rows[["Athlete"]].drop_duplicates().sort_values("Athlete")
                athletes_list = athletes_list.assign(
                    Athlete=athletes_list["Athlete"].apply(
                        lambda a: f'<a href="/?athlete={quote(str(a))}">{a}</a>'
                    )
                )
                st.subheader("Athletes Represented (in this list)")
                st.markdown(athletes_list.to_html(index=False, escape=False), unsafe_allow_html=True)
    st.stop()

# ---------------------------
# ATHLETE PROFILE VIEW
# ---------------------------
if athlete_param:
    athlete_name = unquote(athlete_param)

    # --- Top-left actions (Back / Full list) ---
    with st.container():
        cols_nav = st.columns([1, 8, 1])
        with cols_nav[0]:
            with st.container():
                st.markdown('<div class="top-left-actions">', unsafe_allow_html=True)
                if st.button("← Back to list", key="back_from_athlete_top"):
                    back_to_list("athlete")
                st.markdown("[Open full list](/)")
                st.markdown("</div>", unsafe_allow_html=True)

    # Main header: just name
    st.title(athlete_name)

    # ---- DOB + Age + Instagram box at top ----
    profile_row = combined.loc[combined["Athlete"] == athlete_name].head(1)
    dob_val = None
    age_val = None
    ig_url = None
    if not profile_row.empty:
        dob_val = profile_row["DOB"].iloc[0] if "DOB" in profile_row.columns else None
        age_val = profile_row["Age"].iloc[0] if "Age" in profile_row.columns else None
        ig_url = profile_row["Instagram URL"].iloc[0] if "Instagram URL" in profile_row.columns else None

    info_cols = st.columns(3)
    with info_cols[0]:
        st.metric("Birthday", value=str(dob_val) if pd.notna(dob_val) else "—")
    with info_cols[1]:
        st.metric("Age (today)", value=str(int(age_val)) if pd.notna(age_val) else "—")
    with info_cols[2]:
        st.markdown("**Instagram**")
        if pd.notna(ig_url) and str(ig_url).strip():
            st.link_button("Open", url=str(ig_url))
        else:
            st.link_button("Open", url="https://www.instagram.com/", disabled=True)

    # Representative details (if present)
    REP_INFO_COLS = [
        "Representative Name",
        "Representative Email",
        "Representative Phone",
        "Representative Mobile",
        "Representative Website",
        "Representative Country",
        "Representative Country Code",
    ]
    rep_cols_avail = [c for c in REP_INFO_COLS if c in combined.columns]
    if rep_cols_avail:
        reps_for_athlete = (
            combined.loc[combined["Athlete"] == athlete_name, rep_cols_avail]
            .dropna(how="all")           # remove rows where all rep fields are NA
            .drop_duplicates()
        )

    if not reps_for_athlete.empty:
        st.subheader("Representative Details")
        st.dataframe(reps_for_athlete, use_container_width=True, hide_index=True)



    # ---- Race history ----
    # Header same size as "Representative Details"
    st.subheader("Race History")

    src = race_df.copy() if race_df is not None else df.copy()
    src.columns = src.columns.str.strip()

    if "Athlete" not in src.columns:
        st.error("The data source does not include an 'Athlete' column.")
        st.stop()

    hist_all = src[src["Athlete"] == athlete_name].copy()

    if "Year" in hist_all.columns:
        hist_all["Year"] = pd.to_numeric(hist_all["Year"], errors="coerce").astype("Int64")
    if "Mark" in hist_all.columns:
        hist_all["Mark"] = pd.to_numeric(hist_all["Mark"], errors="coerce")

    year_opts = []
    if "Year" in hist_all.columns:
        year_opts = sorted([int(y) for y in hist_all["Year"].dropna().unique().tolist()])
    disc_opts = []
    if "Discipline" in hist_all.columns:
        disc_opts = sorted([str(d) for d in hist_all["Discipline"].dropna().astype(str).unique().tolist()])

    with st.container():
        c1, c2, _ = st.columns([2, 2, 3])
        with c1:
            years_sel = st.multiselect("Filter by Year", options=year_opts, default=[])
        with c2:
            discs_sel = st.multiselect("Filter by Discipline", options=disc_opts, default=[])

    hist = hist_all.copy()
    if years_sel and "Year" in hist.columns:
        hist = hist[hist["Year"].isin(years_sel)]
    if discs_sel and "Discipline" in hist.columns:
        hist = hist[hist["Discipline"].astype(str).isin(discs_sel)]

    if "Year" in hist.columns and hist["Year"].notna().any():
        sort_cols = ["Year"]
        sort_asc = [False]
        if "Mark" in hist.columns:
            sort_cols.append("Mark")
            sort_asc.append(True)
        hist = hist.sort_values(sort_cols, ascending=sort_asc)
    elif "Mark" in hist.columns:
        hist = hist.sort_values(["Mark"], ascending=True)

    selected_cols = ["Discipline", "Year", "Mark", "Wind", "Place", "Competition"]
    table_cols = [c for c in selected_cols if c in hist.columns]

    col_config = {}
    for col in table_cols:
        if pd.api.types.is_numeric_dtype(hist[col]):
            if pd.api.types.is_integer_dtype(hist[col]):
                col_config[col] = st.column_config.NumberColumn(col, width="small", step=1)
            else:
                col_config[col] = st.column_config.NumberColumn(col, width="small", format="%.2f", step=0.01)

    st.write(f"**Races found:** {len(hist)}")
    st.dataframe(hist[table_cols], use_container_width=True, hide_index=True, column_config=col_config)

    # ---- Per-year stats + WR snippet ----
    if {"Year", "Mark", "Discipline"}.issubset(hist_all.columns):
        st.markdown("---")
        st.subheader("Per-Year Event Stats")

        apply_filters_to_stats = st.checkbox(
            "Apply current filters (Year/Discipline) to stats",
            value=False,
            help="Uncheck to compute stats from all of this athlete’s races."
        )

        stats_source = hist.copy() if apply_filters_to_stats else hist_all.copy()

        if not stats_source.empty:
            years_sorted = []
            if "Year" in stats_source.columns:
                years_sorted = sorted([int(y) for y in stats_source["Year"].dropna().unique()], reverse=True)

            ev_list = []
            if "Discipline" in stats_source.columns:
                ev_list = sorted([str(d) for d in stats_source["Discipline"].dropna().astype(str).unique()])

            for event in ev_list:
                ev_data = stats_source[stats_source["Discipline"] == event].copy()
                if ev_data.empty or "Mark" not in ev_data.columns:
                    continue

                stats = pd.DataFrame(
                    index=["Best Time/Year", "Avg Time/Year", "Worst Time/Year", "Standard Deviation"]
                )

                for yr in years_sorted:
                    year_rows = ev_data[ev_data["Year"] == yr]
                    marks = year_rows["Mark"].dropna() if "Mark" in year_rows.columns else pd.Series(dtype=float)
                    if not marks.empty:
                        stats[yr] = [
                            marks.min(),
                            marks.mean(),
                            marks.max(),
                            marks.std(ddof=0)
                        ]
                    else:
                        stats[yr] = [pd.NA, pd.NA, pd.NA, pd.NA]

                stats = stats.astype(float, errors="ignore").round(2)

                st.markdown(f"**{event} — Best/Avg/Worst/Std Dev by Year**")
                st.dataframe(stats, use_container_width=True)

                if wr_df is not None and "Discipline" in wr_df.columns:
                    wr_match = wr_df[wr_df["Discipline"] == event].copy()
                    if not wr_match.empty:
                        wr_disp = wr_match.copy()
                        show_cols = ["Athlete", "World Record Time", "Year", "Competition", "Wind"]
                        wr_disp = wr_disp[[c for c in show_cols if c in wr_disp.columns]].head(1)
                        st.caption("World Record")
                        st.dataframe(
                            wr_disp,
                            use_container_width=True,
                            hide_index=True,
                            column_config={
                                "Athlete": st.column_config.TextColumn("Athlete", width="medium"),
                                "World Record Time": st.column_config.NumberColumn("World Record Time", width="small", format="%.2f"),
                                "Year": st.column_config.NumberColumn("Year", width="small", step=1),
                                "Competition": st.column_config.TextColumn("Competition", width="medium"),
                                "Wind": st.column_config.TextColumn("Wind", width="small"),
                            }
                        )
                    else:
                        st.caption("World Record: not available in world_records.csv for this event.")
                else:
                    st.caption("World Record: world_records.csv not loaded.")

    st.stop()

# ---------------------------
# MAIN LIST VIEW
# ---------------------------

# === SIDEBAR FILTERS WITH SECTION HEADERS (Olympians last) ===
st.sidebar.header("Multi-Event PB Filters (AND)")

# Athlete search
st.sidebar.markdown("### Athlete")
athlete_query_raw = st.sidebar.text_input(
    "Search athlete", value="", placeholder="e.g., noah ly", key="athlete_search"
).strip()

# PB cutoff filters
st.sidebar.markdown("### Personal Best Cutoffs")
st.sidebar.write("Enter a cutoff (seconds) to filter; leave blank to ignore that event.")
def parse_float_or_none(s: str):
    s = s.strip()
    if s == "":
        return None
    try:
        return float(s)
    except ValueError:
        return None

cut_inputs = {
    "100m": st.sidebar.text_input("100m PB cutoff (s)", value=""),
    "200m": st.sidebar.text_input("200m PB cutoff (s)", value=""),
    "400m": st.sidebar.text_input("400m PB cutoff (s)", value=""),
}
cuts = {k: parse_float_or_none(v) for k, v in cut_inputs.items()}

# Age filter
st.sidebar.markdown("### Age")
age_col = pd.to_numeric(combined["Age"], errors="coerce")
age_min_available = int(age_col.min()) if age_col.notna().any() else 15
age_max_available = int(age_col.max()) if age_col.notna().any() else 50
age_range = st.sidebar.slider(
    "Age range",
    min_value=age_min_available,
    max_value=age_max_available,
    value=(age_min_available, age_max_available),
    step=1,
    help="Calculated from DOB as of Aug 15, 2025"
)

# Instagram followers (typeable)
st.sidebar.markdown("### Instagram Followers")
ig_followers_col = pd.to_numeric(combined.get("Instagram Followers", pd.Series(dtype=float)), errors="coerce")
ig_data_min = int(ig_followers_col.min()) if ig_followers_col.notna().any() else 0
ig_data_max = int(ig_followers_col.max()) if ig_followers_col.notna().any() else 0

ig_min_input = st.sidebar.number_input(
    "Min followers", min_value=0, max_value=max(ig_data_max, 0),
    value=max(0, ig_data_min), step=1
)
ig_max_input = st.sidebar.number_input(
    "Max followers", min_value=ig_min_input, max_value=max(ig_data_max, ig_min_input),
    value=max(ig_data_max, ig_min_input), step=1
)

# Olympians (shown last)
st.sidebar.markdown("### Other")
only_olympians = st.sidebar.checkbox(
    "Only show Olympians",
    value=False,
    help="Filters to athletes with Olympics_Participation = 'Yes' in 2025-top500.csv"
)

# --- Build mask & caption in the same order as UI (Olympians last) ---
mask = pd.Series(True, index=combined.index)
labels = []

# Athlete name filter
if athlete_query_raw:
    terms = [t for t in re.split(r"[,\s]+", athlete_query_raw) if t]
    name_series = combined["Athlete"].astype(str)
    for t in terms:
        mask &= name_series.str.contains(re.escape(t), case=False, na=False)
    labels.append(f'Name contains "{athlete_query_raw}"')

# PB cutoffs
for ev in ["100m", "200m", "400m"]:
    val = cuts[ev]
    if val is not None and ((ev in existing_events) or (ev in combined.columns)):
        mask &= (pd.to_numeric(combined.get(ev), errors="coerce") < val)
        labels.append(f"{ev} < {val:.2f}s")

# Age (let Age=NA pass)
age_low, age_high = age_range
age_ok = ((age_col >= age_low) & (age_col <= age_high)) | age_col.isna()
mask &= age_ok
labels.append(f"Age {age_low}–{age_high}")

# Instagram followers (let NaNs pass)
ig_ok = ((ig_followers_col >= ig_min_input) & (ig_followers_col <= ig_max_input)) | ig_followers_col.isna()
mask &= ig_ok
labels.append(f"IG followers {ig_min_input}–{ig_max_input}")

# Olympians last
if only_olympians and "Olympics_Participation" in combined.columns:
    mask &= (combined["Olympics_Participation"].fillna("No") == "Yes")
    labels.append("Olympians only")

criteria_text = " AND ".join(labels) if labels else "No event filters applied"

# --- Final table (hide Olympics column) ---
desired_events_order = ["100m", "200m", "400m"]
cols = ["Athlete", "Nation"]
for e in desired_events_order:
    if (e in pb_agg.columns) or (e in combined.columns):
        cols.insert(2 if e == "100m" else len(cols), e)

# Add Instagram columns
for add_col in ["Instagram Followers", "Instagram URL"]:
    if add_col in combined.columns and add_col not in cols:
        cols.append(add_col)

result = combined.loc[mask, [c for c in cols if c in combined.columns]].copy()

# Rename PB columns
rename_map = {"100m": "100m PB", "200m": "200m PB", "400m": "400m PB"}
result = result.rename(columns={k: v for k, v in rename_map.items() if k in result.columns})

# Numeric formatting
for e in desired_events_order:
    disp = f"{e} PB"
    if disp in result.columns:
        result[disp] = pd.to_numeric(result[disp], errors="coerce").round(2)

if "Instagram Followers" in result.columns:
    result["Instagram Followers"] = pd.to_numeric(result["Instagram Followers"], errors="coerce").astype("Int64")

# Athlete Profile link
result.insert(1, "Profile", result["Athlete"].apply(lambda a: f"/?athlete={quote(str(a))}"))

# Column config
col_config = {
    "Athlete": st.column_config.TextColumn("Athlete", width="medium"),
    "Profile": st.column_config.LinkColumn("Profile", display_text="View", width="small"),
    "Nation": st.column_config.TextColumn("Nation", width="small"),
}
for e in desired_events_order:
    display_name = f"{e} PB"
    if display_name in result.columns:
        col_config[display_name] = st.column_config.NumberColumn(display_name, width="small", format="%.2f", step=0.01)

if "Instagram Followers" in result.columns:
    col_config["Instagram Followers"] = st.column_config.NumberColumn("Instagram Followers", width="small", step=1)

if "Instagram URL" in result.columns:
    col_config["Instagram URL"] = st.column_config.LinkColumn("Instagram URL", display_text="Open", width="small")

# --- Display main table ---
st.subheader("100m Sprint - Top 500 Men")
st.caption(criteria_text)
st.write(f"**Number of athletes found:** {len(result)}")
st.dataframe(result, use_container_width=True, hide_index=True, column_config=col_config)

# --- Representatives table (show 'None' when no rep info) ---
if "Representative Name" in combined.columns:
    reps_view = combined.loc[mask, ["Athlete", "Representative Name"]].copy()

    # Normalize Representative Name
    reps_view["Representative Name"] = (
        reps_view["Representative Name"].astype("string").fillna("").replace("", "None")
    )

    # Rep Profile: only link if there's a real rep name, else show "None"
    reps_view["Rep Profile"] = reps_view["Representative Name"].apply(
        lambda n: f"/?rep={quote(str(n))}" if n != "None" else "None"
    )

    if not reps_view.empty:
        reps_col_config = {
            "Athlete": st.column_config.TextColumn("Athlete", width="medium"),
            "Representative Name": st.column_config.TextColumn("Representative Name", width="medium"),
            "Rep Profile": st.column_config.LinkColumn("Rep Profile", display_text="View", width="small"),
        }
        st.markdown("---")
        st.subheader("Representatives")
        st.dataframe(
            reps_view.drop_duplicates(),
            use_container_width=True,
            hide_index=True,
            column_config=reps_col_config
        )




# --- World Records (optional) ---
if wr_df is not None:
    st.markdown("---")
    st.subheader("World Records (Men)")

    wr_show_cols = ["Discipline", "Athlete", "World Record Time", "Competition", "Year"]
    wr_display = wr_df[[c for c in wr_show_cols if c in wr_df.columns]].copy()

    wr_config = {
        "Discipline": st.column_config.TextColumn("Discipline", width="medium"),
        "Athlete": st.column_config.TextColumn("Athlete", width="medium"),
        "World Record Time": st.column_config.NumberColumn("World Record Time", width="small", format="%.2f"),
        "Competition": st.column_config.TextColumn("Competition", width="medium"),
        "Year": st.column_config.NumberColumn("Year", width="small", step=1),
    }

    st.dataframe(
        wr_display,
        use_container_width=True,
        hide_index=True,
        column_config=wr_config
    )
else:
    st.info("Add a `world_records.csv` file to show World Records here and on athlete pages.")
