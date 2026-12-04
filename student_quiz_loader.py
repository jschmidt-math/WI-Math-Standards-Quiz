from datetime import datetime
import json
import pandas as pd
import streamlit as st
from streamlit_gsheets import GSheetsConnection

conn = st.connection("gsheets", type=GSheetsConnection)


@st.cache_data(ttl=300)
def load_master_questions() -> pd.DataFrame:
    df = conn.read(worksheet="Master_Questions")
    df = df.dropna(subset=["standard", "question_num"])
    df["question_num"] = df["question_num"].astype(int)
    return df


def load_quiz_for_student(quiz_code: str) -> pd.DataFrame | None:
    """Fetches the teacher's selections from Assigned_Quizzes and returns matching rows."""
    clean_code = quiz_code.strip().upper()
    # Short TTL (30s) so newly published quizzes appear right away without hitting rate limits
    assigned_df = conn.read(worksheet="Assigned_Quizzes", ttl=30)
    assigned_df = assigned_df.dropna(subset=["quiz_code"])

    match = assigned_df[
        assigned_df["quiz_code"].astype(str).str.strip().str.upper() == clean_code
    ]
    if match.empty:
        return None

    selections = json.loads(match.iloc[-1]["selections_json"])
    df_master = load_master_questions()

    frames = []
    for std, nums in selections.items():
        subset = df_master[
            (df_master["standard"] == std) & (df_master["question_num"].isin(nums))
        ]
        frames.append(subset)

    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def save_student_result(
    quiz_code: str,
    student_name: str,
    student_id: str,
    score: int,
    total_questions: int,
    item_breakdown: dict,
) -> None:
    """Appends a student's completed quiz result to the Student_Results tab."""
    existing_results = conn.read(worksheet="Student_Results", ttl=0)
    existing_results = existing_results.dropna(how="all")

    new_result = pd.DataFrame(
        [
            {
                "quiz_code": quiz_code.strip().upper(),
                "student_name": student_name.strip(),
                "student_id": str(student_id).strip(),
                "score": score,
                "total_questions": total_questions,
                "item_breakdown_json": json.dumps(item_breakdown),
                "submitted_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }
        ]
    )

    updated_results = pd.concat([existing_results, new_result], ignore_index=True)
    conn.update(worksheet="Student_Results", data=updated_results)


# --- Example usage inside your student app ---
url_code = st.query_params.get("quiz", "")
entered_code = st.text_input("Enter Quiz Code:", value=url_code)

if entered_code:
    quiz_questions_df = load_quiz_for_student(entered_code)
    if quiz_questions_df is None:
        st.warning("Quiz code not found. Double-check with your teacher.")
    elif quiz_questions_df.empty:
        st.error("This quiz has no matching questions in Master_Questions.")
    else:
        st.success(f"Loaded {len(quiz_questions_df)} questions for {entered_code.upper()}")
        # Pass quiz_questions_df directly into your existing question loop!