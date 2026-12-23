import random
import re
import string
import pandas as pd
import streamlit as st
from supabase import Client, create_client

st.set_page_config(page_title="WI Math Quiz Builder & Mastery Dashboard", layout="wide")
st.title("Wisconsin High School Math — Quiz Builder & Mastery Dashboard")


@st.cache_resource
def init_connection() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


supabase = init_connection()


def extract_youtube_id(url_or_id: str) -> str:
    text = url_or_id.strip()
    if len(text) == 11 and "/" not in text and "?" not in text:
        return text
    match = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})", text)
    return match.group(1) if match else text


def parse_timestamp(ts_str: str) -> int:
    ts_str = str(ts_str).strip()
    if ":" in ts_str:
        parts = [int(p) for p in ts_str.split(":")]
        if len(parts) == 2:
            return parts[0] * 60 + parts[1]
        if len(parts) == 3:
            return parts[0] * 3600 + parts[1] * 60 + parts[2]
    return int(ts_str)


@st.cache_data(ttl=300)
def load_master_questions() -> pd.DataFrame:
    all_rows = []
    batch_size = 1000
    offset = 0

    while True:
        res = (
            supabase.table("wi_math_questions")
            .select("*")
            .order("standard")
            .order("question_num")
            .range(offset, offset + batch_size - 1)
            .execute()
        )
        if not res.data:
            break
        all_rows.extend(res.data)
        if len(res.data) < batch_size:
            break
        offset += batch_size

    df = pd.DataFrame(all_rows)
    if not df.empty:
        df = df.dropna(subset=["standard", "question_num"]).copy()
        df["standard"] = df["standard"].astype(str).str.strip()
        df["question_num"] = df["question_num"].astype(int)
    return df


@st.cache_data(ttl=60)
def load_quizzes_and_submissions() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    quizzes_res = supabase.table("wi_assigned_quizzes").select("*").execute()
    quizzes_df = pd.DataFrame(quizzes_res.data)

    all_subs = []
    batch_size = 1000
    offset = 0
    while True:
        subs_res = (
            supabase.table("wi_quiz_submissions")
            .select("*")
            .range(offset, offset + batch_size - 1)
            .execute()
        )
        if not subs_res.data:
            break
        all_subs.extend(subs_res.data)
        if len(subs_res.data) < batch_size:
            break
        offset += batch_size

    subs_df = pd.DataFrame(all_subs)

    vid_comp_res = supabase.table("wi_video_completions").select("*").execute()
    vid_comp_df = pd.DataFrame(vid_comp_res.data)

    return quizzes_df, subs_df, vid_comp_df


df_master = load_master_questions()

if df_master.empty:
    st.warning("No questions found in `wi_math_questions`.")
    st.stop()

all_standards = sorted(df_master["standard"].unique().tolist())

tab_build, tab_results, tab_videos = st.tabs(
    [
        "📝 Build & Assign Quiz",
        "📊 Student Results & Standards Mastery",
        "🎥 Manage Reteach Videos",
    ]
)

# ==============================================================================
# TAB 1: BUILD & ASSIGN QUIZ
# ==============================================================================
with tab_build:
    domains = ["All Domains"] + sorted(
        df_master["standard"].apply(lambda s: ".".join(s.split(".")[:2])).unique().tolist()
    )
    selected_domain = st.selectbox("Filter by Domain (or type directly in Step 1)", domains)

    if selected_domain == "All Domains":
        filtered_standards = all_standards
    else:
        filtered_standards = [s for s in all_standards if s.startswith(selected_domain + ".")]

    selected_standards = st.multiselect(
        "Step 1: Select 1 to 5 Wisconsin Math Standards (type to search)",
        options=filtered_standards,
        max_selections=5,
    )

    if not selected_standards:
        st.info("Select up to 5 standards above to begin building your quiz.")
    else:
        st.subheader("Step 2: Select Questions for Each Standard")

        def pick_random(std_code: str, available: list[int], count: int) -> None:
            st.session_state[f"nums_{std_code}"] = sorted(
                random.sample(available, min(count, len(available)))
            )

        selections = {}
        preview_rows = []

        for std in selected_standards:
            std_df = df_master[df_master["standard"] == std].sort_values("question_num")
            available_nums = std_df["question_num"].tolist()

            col1, col2 = st.columns([3, 1])
            with col1:
                chosen_nums = st.multiselect(
                    f"Question numbers for `{std}` (Available: {available_nums[0]}–{available_nums[-1]})",
                    options=available_nums,
                    key=f"nums_{std}",
                )
            with col2:
                st.write("")
                st.button(
                    f"🎲 Random 2 ({std})",
                    key=f"rand_{std}",
                    on_click=pick_random,
                    args=(std, available_nums, 2),
                )

            if chosen_nums:
                selections[std] = sorted(chosen_nums)
                preview_rows.append(std_df[std_df["question_num"].isin(chosen_nums)])

        if not selections:
            st.info("Choose at least one question number above to preview and publish your quiz.")
        else:
            preview_df = pd.concat(preview_rows, ignore_index=True)
            st.subheader(f"Quiz Preview ({len(preview_df)} Questions Selected)")
            st.dataframe(
                preview_df[["standard", "question_num", "question_text", "correct_answer"]],
                use_container_width=True,
                hide_index=True,
            )

            st.subheader("Step 3: Publish Live Quiz")
            teacher_name = st.text_input(
                "Teacher Name / Class Period", placeholder="e.g., Mr. Schmidt - Hour 3"
            )

            if "generated_code" not in st.session_state:
                suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
                st.session_state["generated_code"] = f"WI-{suffix}"

            quiz_code = (
                st.text_input(
                    "Quiz Code (share with students)", value=st.session_state["generated_code"]
                )
                .strip()
                .upper()
            )

            if st.button("Publish Quiz to Supabase", type="primary"):
                if not teacher_name.strip():
                    st.error("Please enter your Teacher Name / Class Period before publishing.")
                elif not quiz_code:
                    st.error("Please enter a Quiz Code.")
                else:
                    supabase.table("wi_assigned_quizzes").upsert(
                        {
                            "quiz_code": quiz_code,
                            "teacher_name": teacher_name.strip(),
                            "selections_json": selections,
                        },
                        on_conflict="quiz_code",
                    ).execute()
                    st.cache_data.clear()
                    st.success(
                        f"Quiz **{quiz_code}** is live in Supabase! Students can enter `{quiz_code}` in the quiz app."
                    )

# ==============================================================================
# TAB 2: STUDENT RESULTS & STANDARDS MASTERY
# ==============================================================================
with tab_results:
    col_hdr, col_btn = st.columns([5, 1])
    with col_hdr:
        st.subheader("Department Gradebook & Wisconsin Standards Mastery")
    with col_btn:
        if st.button("🔄 Refresh Data", use_container_width=True):
            st.cache_data.clear()
            st.rerun()

    quizzes_df, subs_df, vid_comp_df = load_quizzes_and_submissions()

    if subs_df.empty:
        st.info("No student quiz submissions recorded yet. Once students submit a quiz, results will appear here.")
    else:
        quiz_label_map = {"ALL": "All Quizzes (Department-Wide Mastery)"}
        if not quizzes_df.empty and "quiz_code" in quizzes_df.columns:
            for _, qrow in quizzes_df.iterrows():
                code = str(qrow["quiz_code"]).strip()
                tname = str(qrow.get("teacher_name", "Unknown Teacher")).strip()
                quiz_label_map[code] = f"{code} — {tname}"

        submitted_codes = sorted(subs_df["quiz_code"].dropna().unique().tolist())
        for code in submitted_codes:
            if code not in quiz_label_map:
                quiz_label_map[code] = f"{code} (Unlisted Quiz)"

        filter_options = ["ALL"] + submitted_codes

        f_col1, f_col2, f_col3 = st.columns([2, 1, 1])
        with f_col1:
            selected_quiz = st.selectbox(
                "Select Quiz (or view Department-Wide Mastery)",
                options=filter_options,
                format_func=lambda c: quiz_label_map.get(c, c),
            )
        with f_col2:
            attempt_mode = st.selectbox(
                "Duplicate Student Attempts",
                options=["Latest Attempt", "Best Attempt", "All Attempts"],
            )
        with f_col3:
            student_search = st.text_input(
                "Filter Student (Name or ID)", placeholder="e.g., Smith or 10492"
            ).strip().lower()

        filtered_subs = subs_df.copy()
        if selected_quiz != "ALL":
            filtered_subs = filtered_subs[filtered_subs["quiz_code"] == selected_quiz]

        if student_search:
            filtered_subs = filtered_subs[
                filtered_subs["student_name"].astype(str).str.lower().str.contains(student_search)
                | filtered_subs["student_id"].astype(str).str.lower().str.contains(student_search)
            ]

        sort_col = "created_at" if "created_at" in filtered_subs.columns else "id"
        if sort_col in filtered_subs.columns:
            filtered_subs = filtered_subs.sort_values(sort_col)

        if attempt_mode == "Latest Attempt":
            filtered_subs = filtered_subs.drop_duplicates(
                subset=["quiz_code", "student_id"], keep="last"
            )
        elif attempt_mode == "Best Attempt":
            filtered_subs = filtered_subs.sort_values(
                ["score", sort_col] if sort_col in filtered_subs.columns else ["score"]
            ).drop_duplicates(subset=["quiz_code", "student_id"], keep="last")

        if filtered_subs.empty:
            st.warning("No submissions match the current filter.")
        else:
            item_records = []
            for _, srow in filtered_subs.iterrows():
                details = srow.get("details_json")
                if isinstance(details, list):
                    for item in details:
                        item_records.append(
                            {
                                "quiz_code": srow["quiz_code"],
                                "student_name": str(srow["student_name"]).strip(),
                                "student_id": str(srow["student_id"]).strip(),
                                "standard": str(item.get("standard", "")).strip(),
                                "question_num": int(item.get("question_num", 0)),
                                "chosen": str(item.get("chosen", "")).strip(),
                                "correct": str(item.get("correct", "")).strip(),
                                "is_correct": bool(item.get("is_correct", False)),
                            }
                        )

            items_df = pd.DataFrame(item_records)

            avg_pct = (
                (filtered_subs["score"].sum() / filtered_subs["total_questions"].sum()) * 100
                if filtered_subs["total_questions"].sum() > 0
                else 0.0
            )
            m1, m2, m3, m4 = st.columns(4)
            m1.metric("Submissions Shown", len(filtered_subs))
            m2.metric("Unique Students", filtered_subs["student_id"].nunique())
            m3.metric("Overall Class Accuracy", f"{avg_pct:.1f}%")
            m4.metric(
                "Standards Assessed",
                items_df["standard"].nunique() if not items_df.empty else 0,
            )

            st.divider()

            # SECTION 1: STANDARD-BY-STANDARD MASTERY BREAKDOWN
            st.markdown("### 1. Standard-by-Standard Mastery Breakdown")
            if not items_df.empty:
                std_summary = (
                    items_df.groupby("standard", as_index=False)
                    .agg(
                        Questions_Answered=("is_correct", "count"),
                        Correct_Responses=("is_correct", "sum"),
                        Students_Tested=("student_id", "nunique"),
                    )
                    .sort_values("standard")
                )
                std_summary["Mastery_%"] = (
                    (std_summary["Correct_Responses"] / std_summary["Questions_Answered"]) * 100
                ).round(1)

                def mastery_tier(pct: float) -> str:
                    if pct >= 80:
                        return "🟢 Mastered (≥80%)"
                    elif pct >= 60:
                        return "🟡 Approaching (60–79%)"
                    return "🔴 Reteach Needed (<60%)"

                std_summary["Status"] = std_summary["Mastery_%"].apply(mastery_tier)

                st.dataframe(
                    std_summary[
                        [
                            "standard",
                            "Status",
                            "Mastery_%",
                            "Correct_Responses",
                            "Questions_Answered",
                            "Students_Tested",
                        ]
                    ],
                    use_container_width=True,
                    hide_index=True,
                )

                # Small-Group Intervention Helper + Video Completion Badges
                with st.expander("🎯 Intervention Groups: Students Scoring Below 80% by Standard"):
                    stu_std = (
                        items_df.groupby(["quiz_code", "standard", "student_name", "student_id"], as_index=False)
                        .agg(correct=("is_correct", "sum"), total=("is_correct", "count"))
                    )
                    stu_std["pct"] = ((stu_std["correct"] / stu_std["total"]) * 100).round(0).astype(int)
                    needs_help = stu_std[stu_std["pct"] < 80].sort_values(["standard", "pct", "student_name"])

                    def video_badge(q_code: str, s_id: str, std_code: str) -> str:
                        if vid_comp_df.empty:
                            return "⏳ No video logged"
                        m = vid_comp_df[
                            (vid_comp_df["quiz_code"] == q_code)
                            & (vid_comp_df["student_id"] == s_id)
                            & (vid_comp_df["standard"] == std_code)
                        ]
                        if m.empty:
                            return "⏳ Not watched"
                        r = m.iloc[0]
                        if bool(r["completed"]):
                            return "✅ Video Done"
                        return f"▶️ {r['checkpoints_completed']}/{r['total_checkpoints']} CPs"

                    if needs_help.empty:
                        st.success("All students scored 80% or higher on every assessed standard!")
                    else:
                        for std_code, grp in needs_help.groupby("standard"):
                            student_list = ", ".join(
                                f"**{r['student_name']}** ({r['correct']}/{r['total']} — {r['pct']}% | {video_badge(r['quiz_code'], r['student_id'], std_code)})"
                                for _, r in grp.iterrows()
                            )
                            st.markdown(f"- **`{std_code}`**: {student_list}")

            st.divider()

            # SECTION 2: GRADEBOOK & STUDENT-BY-STANDARD MASTERY TABLE
            st.markdown("### 2. Gradebook & Student Mastery Report (Parent & Teacher Export)")

            gradebook_base = filtered_subs[
                ["student_id", "student_name", "quiz_code", "score", "total_questions", "percentage"]
            ].copy()
            gradebook_base.columns = [
                "Student ID",
                "Student Name",
                "Quiz Code",
                "Score",
                "Total",
                "Overall %",
            ]

            if not items_df.empty:
                stu_std_pivot = (
                    items_df.groupby(["quiz_code", "student_id", "standard"], as_index=False)
                    .agg(correct=("is_correct", "sum"), total=("is_correct", "count"))
                )
                stu_std_pivot["std_score"] = (
                    stu_std_pivot["correct"].astype(str)
                    + "/"
                    + stu_std_pivot["total"].astype(str)
                    + " ("
                    + ((stu_std_pivot["correct"] / stu_std_pivot["total"]) * 100)
                    .round(0)
                    .astype(int)
                    .astype(str)
                    + "%)"
                )
                pivoted = stu_std_pivot.pivot(
                    index=["quiz_code", "student_id"],
                    columns="standard",
                    values="std_score",
                ).reset_index()

                gradebook_df = gradebook_base.merge(
                    pivoted,
                    left_on=["Quiz Code", "Student ID"],
                    right_on=["quiz_code", "student_id"],
                    how="left",
                ).drop(columns=["quiz_code", "student_id"])
            else:
                gradebook_df = gradebook_base

            gradebook_df = gradebook_df.sort_values(["Student Name", "Quiz Code"])

            st.dataframe(gradebook_df, use_container_width=True, hide_index=True)

            csv_bytes = gradebook_df.to_csv(index=False).encode("utf-8")
            file_tag = selected_quiz if selected_quiz != "ALL" else "all_quizzes"
            st.download_button(
                label="⬇️ Download Gradebook & Standards CSV",
                data=csv_bytes,
                file_name=f"wi_math_gradebook_{file_tag}.csv",
                mime="text/csv",
                type="primary",
            )

            st.divider()

            # SECTION 3: QUESTION & DISTRACTOR ITEM ANALYSIS
            st.markdown("### 3. Question & Distractor Item Analysis")
            if not items_df.empty:
                q_stats = (
                    items_df.groupby(["standard", "question_num"], as_index=False)
                    .agg(
                        Attempts=("is_correct", "count"),
                        Correct=("is_correct", "sum"),
                    )
                )
                q_stats["Accuracy_%"] = ((q_stats["Correct"] / q_stats["Attempts"]) * 100).round(1)

                choice_counts = (
                    items_df.groupby(["standard", "question_num", "chosen"])
                    .size()
                    .unstack(fill_value=0)
                    .reset_index()
                )
                for letter in ["A", "B", "C", "D", "E"]:
                    if letter not in choice_counts.columns:
                        choice_counts[letter] = 0

                item_analysis = q_stats.merge(
                    choice_counts[["standard", "question_num", "A", "B", "C", "D", "E"]],
                    on=["standard", "question_num"],
                    how="left",
                ).merge(
                    df_master[["standard", "question_num", "question_text", "correct_answer"]],
                    on=["standard", "question_num"],
                    how="left",
                )

                item_analysis = item_analysis[
                    [
                        "standard",
                        "question_num",
                        "Accuracy_%",
                        "Attempts",
                        "correct_answer",
                        "A",
                        "B",
                        "C",
                        "D",
                        "E",
                        "question_text",
                    ]
                ].sort_values(["Accuracy_%", "standard", "question_num"])

                st.caption("Sorted from lowest accuracy to highest to highlight missed concepts first.")
                st.dataframe(item_analysis, use_container_width=True, hide_index=True)

# ==============================================================================
# TAB 3: MANAGE RETEACH VIDEOS
# ==============================================================================
with tab_videos:
    st.subheader("Assign Interactive Reteach Videos to Wisconsin Standards")
    st.caption("When a student scores below 80% on a standard, their matching video automatically appears after submitting the quiz.")

    target_std = st.selectbox("Select Standard", options=all_standards, key="vid_std_select")
    vid_url = st.text_input("YouTube URL or Video ID", placeholder="e.g., https://youtu.be/ZtTO8uUGy2Y")
    vid_title = st.text_input("Lesson Title", placeholder="e.g., Solving Multi-Step Equations Reteach")

    num_cps = st.number_input("Number of Checkpoint Questions", min_value=1, max_value=10, value=4, step=1)

    default_times = ["2:20", "4:11", "6:40", "8:43"]
    checkpoints = []

    for i in range(int(num_cps)):
        with st.expander(f"Checkpoint {i + 1}", expanded=(i == 0)):
            default_t = default_times[i] if i < len(default_times) else f"{(i + 1) * 2}:00"
            t_col, q_col = st.columns([1, 3])
            with t_col:
                ts_val = st.text_input("Timestamp (MM:SS)", value=default_t, key=f"cp_t_{i}")
            with q_col:
                q_val = st.text_input("Question", placeholder="What is the first step?", key=f"cp_q_{i}")

            o1, o2 = st.columns(2)
            with o1:
                opt_a = st.text_input("Option A", key=f"cp_oa_{i}")
                opt_c = st.text_input("Option C", key=f"cp_oc_{i}")
            with o2:
                opt_b = st.text_input("Option B", key=f"cp_ob_{i}")
                opt_d = st.text_input("Option D", key=f"cp_od_{i}")

            c_col, h_col = st.columns([1, 2])
            with c_col:
                correct_letter = st.selectbox("Correct Answer", ["A", "B", "C", "D"], key=f"cp_c_{i}")
            with h_col:
                hint_val = st.text_input("Hint (shown if wrong)", key=f"cp_h_{i}")

            opts = [opt_a, opt_b, opt_c, opt_d]
            clean_opts = [o for o in opts if o.strip()]
            correct_idx = ["A", "B", "C", "D"].index(correct_letter)

            if q_val.strip() and len(clean_opts) >= 2:
                checkpoints.append(
                    {
                        "time": parse_timestamp(ts_val),
                        "question": q_val.strip(),
                        "options": clean_opts,
                        "correct_index": min(correct_idx, len(clean_opts) - 1),
                        "hint": hint_val.strip(),
                    }
                )

    if st.button("💾 Save Reteach Video to Supabase", type="primary"):
        yt_id = extract_youtube_id(vid_url)
        if not yt_id:
            st.error("Please enter a valid YouTube URL or 11-character video ID.")
        elif not checkpoints:
            st.error("Please fill out at least one checkpoint question with 2+ options.")
        else:
            supabase.table("wi_standard_videos").upsert(
                {
                    "standard": target_std,
                    "youtube_id": yt_id,
                    "title": vid_title.strip() or f"Reteach: {target_std}",
                    "checkpoints_json": checkpoints,
                },
                on_conflict="standard",
            ).execute()
            st.success(f"Saved reteach video for **`{target_std}`** (`{yt_id}`) with {len(checkpoints)} checkpoints!")

    st.divider()
    st.markdown("### Saved Reteach Videos")
    existing_vids = supabase.table("wi_standard_videos").select("standard, title, youtube_id").order("standard").execute()
    if existing_vids.data:
        st.dataframe(pd.DataFrame(existing_vids.data), use_container_width=True, hide_index=True)
    else:
        st.info("No reteach videos saved yet.")