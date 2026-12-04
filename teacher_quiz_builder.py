import random
import string
import pandas as pd
import streamlit as st
from supabase import create_client, Client

st.set_page_config(page_title="WI Math Quiz Builder", layout="wide")
st.title("Wisconsin High School Math — Quiz Builder")


@st.cache_resource
def init_connection() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


supabase = init_connection()


@st.cache_data(ttl=300)
def load_master_questions() -> pd.DataFrame:
    res = (
        supabase.table("wi_math_questions")
        .select("*")
        .order("standard")
        .order("question_num")
        .execute()
    )
    return pd.DataFrame(res.data)


df_master = load_master_questions()

if df_master.empty:
    st.warning("No questions found in WI_Math_Questions yet. Import your CSV into Supabase first!")
    st.stop()

all_standards = sorted(df_master["standard"].unique().tolist())

# Step 1: Pick 1 to 5 Standards
selected_standards = st.multiselect(
    "Step 1: Select 1 to 5 Wisconsin Math Standards",
    options=all_standards,
    max_selections=5,
)

selections = {}
preview_rows = []

if selected_standards:
    st.subheader("Step 2: Pick 1 to 3 Questions per Standard (1–10)")
    for std in selected_standards:
        std_pool = df_master[df_master["standard"] == std]
        available_nums = sorted(std_pool["question_num"].tolist())

        col1, col2 = st.columns([3, 1])
        with col1:
            picked_nums = st.multiselect(
                f"Questions for **{std}**",
                options=available_nums,
                max_selections=3,
                key=f"pick_{std}",
            )
        with col2:
            st.write("")
            if st.button("Random 2", key=f"rand_{std}"):
                rand_picks = sorted(
                    random.sample(available_nums, k=min(2, len(available_nums)))
                )
                st.session_state[f"pick_{std}"] = rand_picks
                st.rerun()

        if picked_nums:
            selections[std] = sorted([int(n) for n in picked_nums])
            matched = std_pool[std_pool["question_num"].isin(picked_nums)]
            preview_rows.append(matched)

# Step 3: Preview & Save Quiz to Supabase
if preview_rows:
    quiz_df = pd.concat(preview_rows, ignore_index=True)
    with st.expander(f"Preview Selected Questions ({len(quiz_df)} total)", expanded=True):
        st.dataframe(
            quiz_df[["standard", "question_num", "question_text", "correct_answer"]],
            use_container_width=True,
            hide_index=True,
        )

    st.subheader("Step 3: Publish Live Quiz")
    teacher_name = st.text_input(
        "Teacher Name / Class Period", placeholder="e.g., Mr. Schmidt - Period 2"
    )
    default_code = "WI-" + "".join(
        random.choices(string.ascii_uppercase + string.digits, k=4)
    )
    quiz_code = st.text_input("Quiz Code (share with students)", value=default_code)

    if st.button("Publish Quiz to Supabase", type="primary"):
        clean_code = quiz_code.strip().upper()
        if not teacher_name.strip():
            st.error("Please enter a teacher name or class period.")
        elif not clean_code:
            st.error("Please enter a Quiz Code.")
        else:
            # Upsert updates the quiz if the code already exists, or inserts a new one
            supabase.table("wi_assigned_quizzes").upsert(
                {
                    "quiz_code": clean_code,
                    "teacher_name": teacher_name.strip(),
                    "selections_json": selections,
                },
                on_conflict="quiz_code",
            ).execute()

            st.success(
                f"Quiz **{clean_code}** is live in Supabase! Students can enter `{clean_code}` in the quiz app."
            )