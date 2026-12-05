import random
import string
import pandas as pd
import streamlit as st
from supabase import Client, create_client

st.set_page_config(page_title="WI Math Quiz Builder", layout="wide")
st.title("Wisconsin High School Math — Quiz Builder")


@st.cache_resource
def init_connection() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


supabase = init_connection()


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


# Load all 1,530+ questions FIRST
df_master = load_master_questions()

if df_master.empty:
    st.warning("No questions found in `wi_math_questions`.")
    st.stop()

all_standards = sorted(df_master["standard"].unique().tolist())

# Optional domain filter to narrow the 153 standards
domains = ["All Domains"] + sorted(
    df_master["standard"].apply(lambda s: ".".join(s.split(".")[:2])).unique().tolist()
)
selected_domain = st.selectbox("Filter by Domain (or type directly in Step 1)", domains)

if selected_domain == "All Domains":
    filtered_standards = all_standards
else:
    filtered_standards = [s for s in all_standards if s.startswith(selected_domain + ".")]

# Step 1: Pick 1 to 5 Standards
selected_standards = st.multiselect(
    "Step 1: Select 1 to 5 Wisconsin Math Standards (type to search)",
    options=filtered_standards,
    max_selections=5,
)

if not selected_standards:
    st.info("Select up to 5 standards above to begin building your quiz.")
    st.stop()

# Step 2: Pick Question Numbers per Standard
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
    st.stop()

# Live Preview Table
preview_df = pd.concat(preview_rows, ignore_index=True)
st.subheader(f"Quiz Preview ({len(preview_df)} Questions Selected)")
st.dataframe(
    preview_df[["standard", "question_num", "question_text", "correct_answer"]],
    use_container_width=True,
    hide_index=True,
)

# Step 3: Publish Live Quiz
st.subheader("Step 3: Publish Live Quiz")
teacher_name = st.text_input("Teacher Name / Class Period", placeholder="e.g., Mr. Schmidt - Hour 3")

if "generated_code" not in st.session_state:
    suffix = "".join(random.choices(string.ascii_uppercase + string.digits, k=4))
    st.session_state["generated_code"] = f"WI-{suffix}"

quiz_code = st.text_input("Quiz Code (share with students)", value=st.session_state["generated_code"]).strip().upper()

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
        st.success(f"Quiz **{quiz_code}** is live in Supabase! Students can enter `{quiz_code}` in the quiz app.")