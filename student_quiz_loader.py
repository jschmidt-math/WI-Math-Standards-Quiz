import pandas as pd
import streamlit as st
from supabase import Client, create_client

st.set_page_config(page_title="WI Math Standards Quiz", layout="centered")
st.title("Wisconsin High School Math Quiz")


@st.cache_resource
def init_connection() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


supabase = init_connection()
import pandas as pd
import streamlit as st
from supabase import Client, create_client
from video_player_component import render_interactive_video

st.set_page_config(page_title="WI Math Standards Quiz", layout="centered")
st.title("Wisconsin High School Math Quiz")


@st.cache_resource
def init_connection() -> Client:
    return create_client(st.secrets["SUPABASE_URL"], st.secrets["SUPABASE_KEY"])


supabase = init_connection()

# 1. Student Login & Quiz Code Entry
url_code = st.query_params.get("quiz", "")
col1, col2 = st.columns(2)
with col1:
    student_name = st.text_input("Full Name")
with col2:
    student_id = st.text_input("Student ID")

quiz_code = st.text_input("Quiz Code (from your teacher)", value=url_code).strip().upper()

if not quiz_code:
    st.info("Enter your name, ID, and Quiz Code above to load your quiz.")
    st.stop()

# 2. Fetch Quiz Definition & Matching Questions from Supabase
quiz_res = (
    supabase.table("wi_assigned_quizzes")
    .select("teacher_name, selections_json")
    .eq("quiz_code", quiz_code)
    .execute()
)

if not quiz_res.data:
    st.error(f"Quiz code `{quiz_code}` was not found. Double-check with your teacher.")
    st.stop()

quiz_info = quiz_res.data[0]
st.caption(f"Assigned by: **{quiz_info['teacher_name']}** | Code: **{quiz_code}**")

selections = quiz_info["selections_json"]
frames = []
for std, nums in selections.items():
    q_res = (
        supabase.table("wi_math_questions")
        .select("*")
        .eq("standard", std)
        .in_("question_num", nums)
        .order("question_num")
        .execute()
    )
    if q_res.data:
        frames.append(pd.DataFrame(q_res.data))

if not frames:
    st.error("No questions matched this quiz in `wi_math_questions`.")
    st.stop()

questions_df = pd.concat(frames, ignore_index=True)

# 3. Render Quiz Form
with st.form("wi_quiz_form"):
    student_answers = {}
    for idx, row in questions_df.iterrows():
        st.markdown(f"### Question {idx + 1} (`{row['standard']}`)")
        st.markdown(row["question_text"])

        if pd.notna(row.get("image_url")) and str(row["image_url"]).strip():
            st.image(str(row["image_url"]).strip())

        options = {}
        for letter, col_name in [
            ("A", "option_a"),
            ("B", "option_b"),
            ("C", "option_c"),
            ("D", "option_d"),
            ("E", "option_e"),
        ]:
            val = row.get(col_name)
            if pd.notna(val) and str(val).strip():
                options[letter] = f"{letter}) {val}"

        choice = st.radio(
            f"Select answer for Question {idx + 1}:",
            options=list(options.keys()),
            format_func=lambda k, opts=options: opts[k],
            index=None,
            key=f"q_{idx}",
        )
        student_answers[idx] = choice
        st.divider()

    submitted = st.form_submit_button("Submit Quiz", type="primary")

# 4. Grade & Save Results to wi_quiz_submissions
if submitted:
    if not student_name.strip() or not student_id.strip():
        st.error("Please enter both your Full Name and Student ID before submitting.")
    elif any(ans is None for ans in student_answers.values()):
        st.warning("Please answer every question before submitting.")
    else:
        score = 0
        breakdown = []
        for idx, row in questions_df.iterrows():
            chosen = student_answers[idx]
            correct = str(row["correct_answer"]).strip().upper()
            is_correct = chosen == correct
            if is_correct:
                score += 1
            breakdown.append(
                {
                    "standard": row["standard"],
                    "question_num": int(row["question_num"]),
                    "chosen": chosen,
                    "correct": correct,
                    "is_correct": is_correct,
                }
            )

        total = len(questions_df)
        pct = f"{round((score / total) * 100, 1)}%"

        supabase.table("wi_quiz_submissions").insert(
            {
                "quiz_code": quiz_code,
                "student_name": student_name.strip(),
                "student_id": student_id.strip(),
                "score": score,
                "total_questions": total,
                "percentage": pct,
                "details_json": breakdown,
            }
        ).execute()

        # Persist results in session_state so the reteach videos remain visible
        st.session_state["last_submission"] = {
            "quiz_code": quiz_code,
            "student_id": student_id.strip(),
            "student_name": student_name.strip(),
            "score": score,
            "total": total,
            "pct": pct,
            "breakdown": breakdown,
        }

# 5. Show Score Review & Interactive Reteach Videos for Standards < 80%
if "last_submission" in st.session_state:
    sub = st.session_state["last_submission"]
    st.success(f"Submitted! You scored **{sub['score']} / {sub['total']}** ({sub['pct']}).")

    with st.expander("Review Your Answers", expanded=True):
        for idx, item in enumerate(sub["breakdown"]):
            row = questions_df.iloc[idx]
            icon = "✅" if item["is_correct"] else "❌"
            st.markdown(
                f"{icon} **Q{idx + 1} (`{item['standard']}`)** — Your answer: **{item['chosen']}** | Correct: **{item['correct']}**"
            )
            if pd.notna(row.get("rationale")) and str(row["rationale"]).strip():
                st.caption(row["rationale"])

    # Calculate mastery % per standard
    bd_df = pd.DataFrame(sub["breakdown"])
    std_scores = (
        bd_df.groupby("standard", as_index=False)
        .agg(correct=("is_correct", "sum"), total=("is_correct", "count"))
    )
    std_scores["pct"] = (std_scores["correct"] / std_scores["total"]) * 100
    missed_standards = std_scores[std_scores["pct"] < 80]["standard"].tolist()

    if missed_standards:
        vid_res = (
            supabase.table("wi_standard_videos")
            .select("*")
            .in_("standard", missed_standards)
            .execute()
        )
        if vid_res.data:
            st.divider()
            st.subheader("🎥 Recommended Reteach Videos")
            st.caption(
                "Watch the short video(s) below and answer each checkpoint question as it pauses. Your progress is automatically saved for your teacher."
            )
            for v in vid_res.data:
                render_interactive_video(
                    supabase_url=st.secrets["SUPABASE_URL"],
                    supabase_key=st.secrets["SUPABASE_KEY"],
                    quiz_code=sub["quiz_code"],
                    student_id=sub["student_id"],
                    student_name=sub["student_name"],
                    standard=v["standard"],
                    youtube_id=v["youtube_id"],
                    title=v.get("title") or f"Reteach: {v['standard']}",
                    checkpoints=v["checkpoints_json"],
                )
# 1. Student Login & Quiz Code Entry
url_code = st.query_params.get("quiz", "")
col1, col2 = st.columns(2)
with col1:
    student_name = st.text_input("Full Name")
with col2:
    student_id = st.text_input("Student ID")

quiz_code = st.text_input("Quiz Code (from your teacher)", value=url_code).strip().upper()

if not quiz_code:
    st.info("Enter your name, ID, and Quiz Code above to load your quiz.")
    st.stop()

# 2. Fetch Quiz Definition & Matching Questions from Supabase
quiz_res = (
    supabase.table("wi_assigned_quizzes")
    .select("teacher_name, selections_json")
    .eq("quiz_code", quiz_code)
    .execute()
)

if not quiz_res.data:
    st.error(f"Quiz code `{quiz_code}` was not found. Double-check with your teacher.")
    st.stop()

quiz_info = quiz_res.data[0]
st.caption(f"Assigned by: **{quiz_info['teacher_name']}** | Code: **{quiz_code}**")

selections = quiz_info["selections_json"]
frames = []
for std, nums in selections.items():
    q_res = (
        supabase.table("wi_math_questions")
        .select("*")
        .eq("standard", std)
        .in_("question_num", nums)
        .order("question_num")
        .execute()
    )
    if q_res.data:
        frames.append(pd.DataFrame(q_res.data))

if not frames:
    st.error("No questions matched this quiz in `wi_math_questions`.")
    st.stop()

questions_df = pd.concat(frames, ignore_index=True)

# 3. Render Quiz Form
with st.form("wi_quiz_form"):
    student_answers = {}
    for idx, row in questions_df.iterrows():
        st.markdown(f"### Question {idx + 1} (`{row['standard']}`)")
        st.markdown(row["question_text"])

        if pd.notna(row.get("image_url")) and str(row["image_url"]).strip():
            st.image(str(row["image_url"]).strip())

        options = {}
        for letter, col_name in [
            ("A", "option_a"),
            ("B", "option_b"),
            ("C", "option_c"),
            ("D", "option_d"),
            ("E", "option_e"),
        ]:
            val = row.get(col_name)
            if pd.notna(val) and str(val).strip():
                options[letter] = f"{letter}) {val}"

        choice = st.radio(
            f"Select answer for Question {idx + 1}:",
            options=list(options.keys()),
            format_func=lambda k, opts=options: opts[k],
            index=None,
            key=f"q_{idx}",
        )
        student_answers[idx] = choice
        st.divider()

    submitted = st.form_submit_button("Submit Quiz", type="primary")

# 4. Grade & Save Results to wi_quiz_submissions
if submitted:
    if not student_name.strip() or not student_id.strip():
        st.error("Please enter both your Full Name and Student ID before submitting.")
    elif any(ans is None for ans in student_answers.values()):
        st.warning("Please answer every question before submitting.")
    else:
        score = 0
        breakdown = []
        for idx, row in questions_df.iterrows():
            chosen = student_answers[idx]
            correct = str(row["correct_answer"]).strip().upper()
            is_correct = chosen == correct
            if is_correct:
                score += 1
            breakdown.append(
                {
                    "standard": row["standard"],
                    "question_num": int(row["question_num"]),
                    "chosen": chosen,
                    "correct": correct,
                    "is_correct": is_correct,
                }
            )

        total = len(questions_df)
        pct = f"{round((score / total) * 100, 1)}%"

        supabase.table("wi_quiz_submissions").insert(
            {
                "quiz_code": quiz_code,
                "student_name": student_name.strip(),
                "student_id": student_id.strip(),
                "score": score,
                "total_questions": total,
                "percentage": pct,
                "details_json": breakdown,
            }
        ).execute()

        st.success(f"Submitted! You scored **{score} / {total}** ({pct}).")

        with st.expander("Review Your Answers", expanded=True):
            for idx, item in enumerate(breakdown):
                row = questions_df.iloc[idx]
                icon = "✅" if item["is_correct"] else "❌"
                st.markdown(
                    f"{icon} **Q{idx + 1} (`{item['standard']}`)** — Your answer: **{item['chosen']}** | Correct: **{item['correct']}**"
                )
                if pd.notna(row.get("rationale")) and str(row["rationale"]).strip():
                    st.caption(row["rationale"])