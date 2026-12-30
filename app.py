import altair as alt
import pandas as pd
import streamlit as st

st.set_page_config(page_title="Logistics Fleet & Route Dashboard", page_icon="🚚", layout="wide")

# --------------------------------------------------------------------------- #
# Data
# --------------------------------------------------------------------------- #
@st.cache_data
def load_data():
    d = pd.read_csv("logistics_data.csv", parse_dates=["delivery_date"])
    m = pd.read_csv("maintenance_data.csv", parse_dates=["service_date"])
    d["extra_minutes"] = d["actual_minutes"] - d["planned_minutes"]
    d["delayed"] = (d["status"] == "Delayed").astype(int)
    d["failed"] = (d["status"] == "Failed").astype(int)
    d["month"] = d["delivery_date"].dt.to_period("M").dt.to_timestamp()
    d["weekday"] = d["delivery_date"].dt.day_name()
    d["load_pct"] = (d["load_kg"] / d["capacity_kg"] * 100).round(1)
    d["round_trip_km"] = d["distance_km"] * 2
    d["route_name"] = d["city"] + " - " + d["zone_name"]
    m["month"] = m["service_date"].dt.to_period("M").dt.to_timestamp()
    return d, m


df, maint = load_data()

CITIES = sorted(df["city"].unique())
VTYPES = sorted(df["vehicle_type"].unique())
STATUSES = sorted(df["status"].unique())
MIN_D, MAX_D = df["delivery_date"].min().date(), df["delivery_date"].max().date()
EXP_MIN, EXP_MAX = int(df["experience_years"].min()), int(df["experience_years"].max())

DEFAULTS = {
    "f_dates": (MIN_D, MAX_D), "f_city": CITIES, "f_vtype": VTYPES, "f_status": STATUSES,
    "f_load": (0, 100), "f_exp": (EXP_MIN, EXP_MAX),
    "p_fuel": 95, "p_driver": 150, "p_penalty": 5,
}
for k, v in DEFAULTS.items():
    st.session_state.setdefault(k, v)


def reset_filters():
    for k, v in DEFAULTS.items():
        st.session_state[k] = v


# --------------------------------------------------------------------------- #
# Sidebar: filters and cost assumptions
# --------------------------------------------------------------------------- #
st.sidebar.title("🚚 Filters")
st.sidebar.date_input("Delivery date range", key="f_dates", min_value=MIN_D, max_value=MAX_D)
st.sidebar.multiselect("City", CITIES, key="f_city")
st.sidebar.multiselect("Vehicle type", VTYPES, key="f_vtype")
st.sidebar.multiselect("Delivery status", STATUSES, key="f_status")
st.sidebar.slider("Load as % of vehicle capacity", 0, 100, key="f_load")
st.sidebar.slider("Driver experience (years)", EXP_MIN, EXP_MAX, key="f_exp")

st.sidebar.divider()
st.sidebar.subheader("💰 Cost assumptions")
st.sidebar.slider("Fuel price (INR per litre)", 70, 130, key="p_fuel")
st.sidebar.slider("Driver cost (INR per hour)", 80, 400, key="p_driver")
st.sidebar.slider("Late delivery penalty (INR per extra minute)", 0, 20, key="p_penalty")
st.sidebar.button("🔄 Reset all filters", on_click=reset_filters, width="stretch")

# --------------------------------------------------------------------------- #
# Apply filters
# --------------------------------------------------------------------------- #
dates = st.session_state["f_dates"]
d_from, d_to = (dates[0], dates[1]) if isinstance(dates, (tuple, list)) and len(dates) == 2 else (MIN_D, MAX_D)

view = df[
    df["delivery_date"].dt.date.between(d_from, d_to)
    & df["city"].isin(st.session_state["f_city"])
    & df["vehicle_type"].isin(st.session_state["f_vtype"])
    & df["status"].isin(st.session_state["f_status"])
    & df["load_pct"].between(*st.session_state["f_load"])
    & df["experience_years"].between(*st.session_state["f_exp"])
].copy()

st.title("🚚 Logistics Fleet & Delivery Route Dashboard")
st.caption("Synthetic data for a portfolio project: 5,000 deliveries, 20 vehicles, 25 drivers, 6 cities.")

if view.empty:
    st.warning("No deliveries match these filters. Widen the filters or click **Reset all filters**.")
    st.stop()

fuel_price, driver_rate, penalty = st.session_state["p_fuel"], st.session_state["p_driver"], st.session_state["p_penalty"]
view["fuel_cost"] = view["fuel_litres"] * fuel_price
view["driver_cost"] = view["actual_minutes"] / 60 * driver_rate
view["penalty_cost"] = view["extra_minutes"].clip(lower=0) * penalty
view["total_cost"] = view["fuel_cost"] + view["driver_cost"] + view["penalty_cost"]

# --------------------------------------------------------------------------- #
# KPI row
# --------------------------------------------------------------------------- #
all_delay = df["delayed"].mean() * 100
all_extra = df["extra_minutes"].mean()
delay_pct = view["delayed"].mean() * 100
c1, c2, c3, c4, c5, c6 = st.columns(6)
c1.metric("Deliveries", f"{len(view):,}")
c2.metric("Delivered on time", f"{(view['status'] == 'Delivered').mean() * 100:.1f}%")
c3.metric("Delayed", f"{delay_pct:.1f}%", f"{delay_pct - all_delay:+.1f} pts vs all data", delta_color="inverse")
c4.metric("Avg extra minutes", f"{view['extra_minutes'].mean():.1f}", f"{view['extra_minutes'].mean() - all_extra:+.1f} vs all data", delta_color="inverse")
c5.metric("Fuel used", f"{view['fuel_litres'].sum():,.0f} L")
c6.metric("Total cost", f"INR {view['total_cost'].sum() / 1000:,.0f}K")

tabs = st.tabs(["📊 Overview", "🚛 Fleet", "🗺️ Routes & Map", "👷 Drivers", "💰 Cost Simulator", "🔧 Maintenance", "📋 Data Explorer"])

# --------------------------------------------------------------------------- #
# Tab 1: Overview
# --------------------------------------------------------------------------- #
with tabs[0]:
    a, b = st.columns(2)
    metric = a.selectbox("Metric to plot over time", ["Deliveries", "Delay rate (%)", "Avg extra minutes", "Fuel used (litres)"])
    style = b.radio("Chart type", ["Line", "Bar"], horizontal=True)
    monthly = view.groupby("month").agg(
        deliveries=("delivery_id", "count"), delay_rate=("delayed", "mean"),
        extra=("extra_minutes", "mean"), fuel=("fuel_litres", "sum")).reset_index()
    monthly["delay_rate"] = monthly["delay_rate"] * 100
    col = {"Deliveries": "deliveries", "Delay rate (%)": "delay_rate",
           "Avg extra minutes": "extra", "Fuel used (litres)": "fuel"}[metric]
    base = alt.Chart(monthly).encode(
        x=alt.X("month:T", title="Month"), y=alt.Y(f"{col}:Q", title=metric),
        tooltip=[alt.Tooltip("month:T", format="%b %Y"), alt.Tooltip(f"{col}:Q", format=",.1f", title=metric)])
    st.altair_chart((base.mark_line(point=True, color="#2a78c2") if style == "Line"
                     else base.mark_bar(color="#2a78c2")).properties(height=320), width="stretch")

    left, right = st.columns([1, 2])
    with left:
        st.subheader("Delivery status")
        status_df = view["status"].value_counts().rename_axis("status").reset_index(name="count")
        st.altair_chart(alt.Chart(status_df).mark_arc(innerRadius=60).encode(
            theta="count:Q",
            color=alt.Color("status:N", scale=alt.Scale(domain=["Delivered", "Delayed", "Failed"],
                                                        range=["#2a9d8f", "#e9a23b", "#d1495b"])),
            tooltip=["status", "count"]).properties(height=300), width="stretch")
    with right:
        group = st.selectbox("Delay rate by", ["city", "zone_name", "weekday", "vehicle_type", "fuel_type"])
        g = view.groupby(group).agg(delay_rate=("delayed", "mean"), deliveries=("delivery_id", "count")).reset_index()
        g["delay_rate"] *= 100
        st.altair_chart(alt.Chart(g).mark_bar(color="#d1495b").encode(
            x=alt.X(f"{group}:N", sort="-y"), y=alt.Y("delay_rate:Q", title="Delayed (%)"),
            tooltip=[group, alt.Tooltip("delay_rate:Q", format=".1f"), "deliveries"]).properties(height=300),
            width="stretch")

    if st.button("💡 Generate key insights", type="primary"):
        vt = view.groupby("vehicle_type")["delayed"].mean().mul(100)
        mo = view.groupby("month")["delayed"].mean().mul(100)
        rt = view.groupby("route_name").agg(rate=("delayed", "mean"), n=("delivery_id", "count"))
        rt = rt[rt["n"] >= 20]["rate"].mul(100)
        lpk = (view.groupby("vehicle_type")["fuel_litres"].sum() / view.groupby("vehicle_type")["round_trip_km"].sum())
        st.success(f"**Slowest vehicle type:** {vt.idxmax()} with {vt.max():.1f}% delayed deliveries.")
        st.info(f"**Worst month:** {mo.idxmax():%B %Y} with a {mo.max():.1f}% delay rate (best: {mo.idxmin():%B %Y} at {mo.min():.1f}%).")
        if not rt.empty:
            st.warning(f"**Worst route (20+ deliveries):** {rt.idxmax()} with {rt.max():.1f}% delayed.")
        st.info(f"**Most fuel-hungry vehicle type:** {lpk.idxmax()} at {lpk.max():.3f} litres per km; "
                f"most efficient is {lpk.idxmin()} at {lpk.min():.3f}.")

# --------------------------------------------------------------------------- #
# Tab 2: Fleet
# --------------------------------------------------------------------------- #
with tabs[1]:
    a, b = st.columns(2)
    gcol = a.selectbox("Group vehicles by", ["vehicle_type", "fuel_type", "vehicle_id"])
    mname = b.selectbox("Compare by", ["Delay rate (%)", "Avg extra minutes", "Fuel per km (litres)", "Avg load (% of capacity)", "Deliveries"])
    fleet = view.groupby(gcol).agg(
        deliveries=("delivery_id", "count"), delay_rate=("delayed", "mean"), extra=("extra_minutes", "mean"),
        fuel=("fuel_litres", "sum"), km=("round_trip_km", "sum"), load=("load_pct", "mean")).reset_index()
    fleet["delay_rate"] *= 100
    fleet["fuel_per_km"] = fleet["fuel"] / fleet["km"]
    fcol = {"Delay rate (%)": "delay_rate", "Avg extra minutes": "extra", "Fuel per km (litres)": "fuel_per_km",
            "Avg load (% of capacity)": "load", "Deliveries": "deliveries"}[mname]
    st.altair_chart(alt.Chart(fleet).mark_bar(color="#6a994e").encode(
        x=alt.X(f"{gcol}:N", sort="-y"), y=alt.Y(f"{fcol}:Q", title=mname),
        tooltip=[gcol, alt.Tooltip(f"{fcol}:Q", format=",.3f")]).properties(height=320), width="stretch")

    st.subheader("Does a heavier load slow deliveries down?")
    sample = view.sample(min(1500, len(view)), random_state=1)
    st.altair_chart(alt.Chart(sample).mark_circle(size=40, opacity=0.5).encode(
        x=alt.X("load_pct:Q", title="Load (% of capacity)"), y=alt.Y("extra_minutes:Q", title="Extra minutes vs plan"),
        color="vehicle_type:N", tooltip=["vehicle_type", "load_pct", "extra_minutes", "route_name"]
    ).interactive().properties(height=380), width="stretch")
    st.caption("Tip: scroll to zoom and drag to pan the chart.")

# --------------------------------------------------------------------------- #
# Tab 3: Routes & Map
# --------------------------------------------------------------------------- #
with tabs[2]:
    map_city = st.selectbox("Map city", ["All cities"] + CITIES)
    zones = view.groupby(["city", "zone_name", "zone_lat", "zone_lon"]).agg(
        deliveries=("delivery_id", "count"), delay_rate=("delayed", "mean")).reset_index()
    zones["delay_rate"] *= 100
    if map_city != "All cities":
        zones = zones[zones["city"] == map_city]
    avg_rate = zones["delay_rate"].mean()
    zones["colour"] = zones["delay_rate"].apply(lambda r: "#d1495b" if r > avg_rate else "#2a9d8f")
    zones["dot_size"] = zones["delay_rate"] * (60 if map_city == "All cities" else 25) + 200
    st.map(zones, latitude="zone_lat", longitude="zone_lon", size="dot_size", color="colour")
    st.caption("Each dot is a delivery zone. Bigger and red means a higher delay rate than average; green is better than average.")

    st.subheader("Worst routes")
    a, b, c = st.columns(3)
    top_n = a.slider("Show top N routes", 3, 20, 10)
    min_n = b.slider("Minimum deliveries per route", 1, 100, 20)
    rmetric = c.selectbox("Rank routes by", ["Delay rate (%)", "Avg extra minutes"])
    routes = view.groupby("route_name").agg(
        deliveries=("delivery_id", "count"), delay_rate=("delayed", "mean"),
        extra=("extra_minutes", "mean"), km=("distance_km", "first")).reset_index()
    routes["delay_rate"] *= 100
    routes = routes[routes["deliveries"] >= min_n]
    rcol = "delay_rate" if rmetric.startswith("Delay") else "extra"
    worst = routes.sort_values(rcol, ascending=False).head(top_n)
    if worst.empty:
        st.info("No routes meet the minimum deliveries rule. Lower the slider.")
    else:
        st.altair_chart(alt.Chart(worst).mark_bar(color="#d1495b").encode(
            y=alt.Y("route_name:N", sort="-x", title=""), x=alt.X(f"{rcol}:Q", title=rmetric),
            tooltip=["route_name", "deliveries", alt.Tooltip("delay_rate:Q", format=".1f"),
                     alt.Tooltip("extra:Q", format=".1f"), "km"]).properties(height=30 * len(worst) + 60),
            width="stretch")

    st.subheader("Route inspector")
    pick = st.selectbox("Choose a route", sorted(view["route_name"].unique()))
    r = view[view["route_name"] == pick]
    x1, x2, x3, x4 = st.columns(4)
    x1.metric("Deliveries", len(r))
    x2.metric("Distance", f"{r['distance_km'].iloc[0]:.1f} km")
    x3.metric("Delay rate", f"{r['delayed'].mean() * 100:.1f}%")
    x4.metric("Avg extra minutes", f"{r['extra_minutes'].mean():.1f}")
    wd = r.groupby("weekday")["delayed"].mean().mul(100).reset_index()
    st.altair_chart(alt.Chart(wd).mark_bar(color="#2a78c2").encode(
        x=alt.X("weekday:N", sort=["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]),
        y=alt.Y("delayed:Q", title="Delayed (%)"), tooltip=["weekday", alt.Tooltip("delayed:Q", format=".1f")]
    ).properties(height=250), width="stretch")

# --------------------------------------------------------------------------- #
# Tab 4: Drivers
# --------------------------------------------------------------------------- #
with tabs[3]:
    a, b, c = st.columns(3)
    who = a.radio("Show", ["Best performers", "Needs improvement"], horizontal=True)
    n_show = b.slider("Number of drivers", 3, 15, 5)
    min_del = c.slider("Minimum deliveries per driver", 1, 300, 100)
    drv = view.groupby(["driver_id", "driver_name", "experience_years"]).agg(
        deliveries=("delivery_id", "count"), delay_rate=("delayed", "mean"), extra=("extra_minutes", "mean")).reset_index()
    drv["delay_rate"] *= 100
    drv = drv[drv["deliveries"] >= min_del].sort_values("delay_rate", ascending=(who == "Best performers")).head(n_show)
    if drv.empty:
        st.info("No drivers meet the minimum deliveries rule. Lower the slider.")
    else:
        st.altair_chart(alt.Chart(drv).mark_bar(color="#7b5ea7").encode(
            y=alt.Y("driver_name:N", sort="-x", title=""), x=alt.X("delay_rate:Q", title="Delayed (%)"),
            tooltip=["driver_name", "experience_years", "deliveries", alt.Tooltip("delay_rate:Q", format=".1f")]
        ).properties(height=40 * len(drv) + 60), width="stretch")
        st.dataframe(drv.round(1), width="stretch", hide_index=True)

    st.subheader("Experience vs delay rate")
    bins = pd.cut(view["experience_years"], [0, 5, 10, 15, 100], labels=["1-5 yrs", "6-10 yrs", "11-15 yrs", "16+ yrs"])
    ex = view.groupby(bins, observed=True)["delayed"].mean().mul(100).reset_index()
    ex.columns = ["experience", "delay_rate"]
    st.altair_chart(alt.Chart(ex).mark_line(point=True, color="#7b5ea7").encode(
        x=alt.X("experience:N", sort=None, title="Driver experience"), y=alt.Y("delay_rate:Q", title="Delayed (%)"),
        tooltip=["experience", alt.Tooltip("delay_rate:Q", format=".1f")]).properties(height=300), width="stretch")

# --------------------------------------------------------------------------- #
# Tab 5: Cost simulator
# --------------------------------------------------------------------------- #
with tabs[4]:
    st.write("Cost = fuel + driver time + late-delivery penalty, using the assumptions in the sidebar.")
    t_fuel, t_drv, t_pen, t_tot = (view[c].sum() for c in ["fuel_cost", "driver_cost", "penalty_cost", "total_cost"])
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Total cost", f"INR {t_tot / 1000:,.0f}K")
    k2.metric("Cost per delivery", f"INR {t_tot / len(view):,.0f}")
    k3.metric("Cost per km", f"INR {t_tot / view['round_trip_km'].sum():,.1f}")
    k4.metric("Penalty share", f"{t_pen / t_tot * 100:.1f}%")

    cost_by = st.selectbox("Break the cost down by", ["vehicle_type", "city", "fuel_type"])
    cb = view.groupby(cost_by)[["fuel_cost", "driver_cost", "penalty_cost"]].sum().reset_index().melt(
        cost_by, var_name="component", value_name="inr")
    st.altair_chart(alt.Chart(cb).mark_bar().encode(
        x=alt.X(f"{cost_by}:N", title=""), y=alt.Y("inr:Q", title="Cost (INR)"),
        color=alt.Color("component:N", scale=alt.Scale(range=["#2a9d8f", "#2a78c2", "#d1495b"])),
        tooltip=[cost_by, "component", alt.Tooltip("inr:Q", format=",.0f")]).properties(height=320),
        width="stretch")

    st.subheader("What-if simulator")
    s1, s2 = st.columns(2)
    cut_delay = s1.slider("Reduce delay minutes by (%)", 0, 50, 15)
    cut_fuel = s2.slider("Improve fuel efficiency by (%)", 0, 30, 5)
    new_pen, new_fuel = t_pen * (1 - cut_delay / 100), t_fuel * (1 - cut_fuel / 100)
    savings = (t_pen - new_pen) + (t_fuel - new_fuel)
    m1, m2, m3 = st.columns(3)
    m1.metric("Estimated savings", f"INR {savings / 1000:,.0f}K")
    m2.metric("New total cost", f"INR {(t_tot - savings) / 1000:,.0f}K")
    m3.metric("Saving as % of cost", f"{savings / t_tot * 100:.1f}%")
    ba = pd.DataFrame({"scenario": ["Current", "After changes"] * 2,
                       "component": ["Fuel", "Fuel", "Penalty", "Penalty"],
                       "inr": [t_fuel, new_fuel, t_pen, new_pen]})
    st.altair_chart(alt.Chart(ba).mark_bar().encode(
        x=alt.X("scenario:N", sort=["Current", "After changes"], title=""), y=alt.Y("inr:Q", title="Cost (INR)"),
        color=alt.Color("component:N", scale=alt.Scale(range=["#2a9d8f", "#d1495b"])),
        tooltip=["scenario", "component", alt.Tooltip("inr:Q", format=",.0f")]).properties(height=300),
        width="stretch")

# --------------------------------------------------------------------------- #
# Tab 6: Maintenance
# --------------------------------------------------------------------------- #
with tabs[5]:
    mt = maint[maint["vehicle_type"].isin(st.session_state["f_vtype"])]
    if mt.empty:
        st.info("No maintenance records for the selected vehicle types.")
    else:
        a, b = st.columns(2)
        mm = a.selectbox("Measure", ["Total cost", "Number of services", "Average cost per service"])
        by = b.selectbox("Group by", ["service_type", "vehicle_type"])
        mg = mt.groupby(by).agg(total=("cost", "sum"), count=("log_id", "count"), avg=("cost", "mean")).reset_index()
        mcol = {"Total cost": "total", "Number of services": "count", "Average cost per service": "avg"}[mm]
        st.altair_chart(alt.Chart(mg).mark_bar(color="#c1666b").encode(
            x=alt.X(f"{by}:N", sort="-y", title=""), y=alt.Y(f"{mcol}:Q", title=mm),
            tooltip=[by, alt.Tooltip(f"{mcol}:Q", format=",.0f")]).properties(height=300), width="stretch")

        monthly_m = mt.groupby("month")["cost"].sum().reset_index()
        st.altair_chart(alt.Chart(monthly_m).mark_line(point=True, color="#c1666b").encode(
            x=alt.X("month:T", title="Month"), y=alt.Y("cost:Q", title="Maintenance cost (INR)"),
            tooltip=[alt.Tooltip("month:T", format="%b %Y"), alt.Tooltip("cost:Q", format=",.0f")]
        ).properties(height=260), width="stretch")

        veh = st.selectbox("Service history for vehicle", sorted(mt["vehicle_id"].unique()))
        hist = mt[mt["vehicle_id"] == veh].sort_values("service_date", ascending=False)
        st.metric("Total spent on this vehicle", f"INR {hist['cost'].sum():,.0f}")
        st.dataframe(hist[["service_date", "service_type", "cost"]], width="stretch", hide_index=True)

# --------------------------------------------------------------------------- #
# Tab 7: Data explorer
# --------------------------------------------------------------------------- #
with tabs[6]:
    show_cols = st.multiselect("Columns to show", list(view.columns),
                               default=["delivery_id", "delivery_date", "route_name", "vehicle_type", "driver_name",
                                        "planned_minutes", "actual_minutes", "status", "fuel_litres", "total_cost"])
    if st.button("📄 Show data table"):
        st.dataframe(view[show_cols] if show_cols else view, width="stretch", hide_index=True)
    st.write(f"**{len(view):,}** deliveries match the current filters.")
    d1, d2 = st.columns(2)
    d1.download_button("⬇️ Download filtered data (CSV)", view.to_csv(index=False), "filtered_deliveries.csv", "text/csv",
                       width="stretch")
    summary = view.groupby("vehicle_type").agg(
        deliveries=("delivery_id", "count"), delay_rate_pct=("delayed", lambda s: round(s.mean() * 100, 1)),
        avg_extra_min=("extra_minutes", lambda s: round(s.mean(), 1)), fuel_litres=("fuel_litres", "sum"),
        total_cost=("total_cost", "sum")).reset_index()
    d2.download_button("⬇️ Download summary by vehicle type (CSV)", summary.to_csv(index=False),
                       "summary_by_vehicle_type.csv", "text/csv", width="stretch")
