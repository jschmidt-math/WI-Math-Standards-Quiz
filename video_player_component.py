import json
import streamlit.components.v1 as components


def render_interactive_video(
    supabase_url: str,
    supabase_key: str,
    quiz_code: str,
    student_id: str,
    student_name: str,
    standard: str,
    youtube_id: str,
    title: str,
    checkpoints: list[dict],
    height: int = 640,
) -> None:
    """Renders an anti-skip YouTube reteach player that logs progress to Supabase."""
    config = {
        "supabaseUrl": supabase_url,
        "supabaseKey": supabase_key,
        "quizCode": quiz_code,
        "studentId": student_id,
        "studentName": student_name,
        "standard": standard,
        "youtubeId": youtube_id,
        "title": title or f"Reteach Video: {standard}",
        "checkpoints": sorted(checkpoints, key=lambda c: int(c["time"])),
    }
    config_json = json.dumps(config)

    html_code = f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8" />
  <script src="https://cdn.jsdelivr.net/npm/@supabase/supabase-js@2"></script>
  <style>
    * {{ box-sizing: border-box; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }}
    body {{ margin: 0; padding: 8px; background: #f8fafc; color: #0f172a; }}
    .card {{ background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; overflow: hidden; box-shadow: 0 2px 8px rgba(15,23,42,0.06); }}
    .header {{ display: flex; justify-content: space-between; align-items: center; padding: 12px 16px; background: #1e293b; color: #fff; }}
    .header h4 {{ margin: 0; font-size: 15px; font-weight: 600; }}
    .badge {{ background: #334155; padding: 4px 10px; border-radius: 999px; font-size: 12px; font-weight: 600; }}
    .badge.done {{ background: #16a34a; color: #fff; }}
    .player-wrap {{ position: relative; width: 100%; padding-top: 56.25%; background: #000; }}
    .player-wrap iframe, #player {{ position: absolute; top: 0; left: 0; width: 100%; height: 100%; }}
    .overlay {{
      display: none; position: absolute; inset: 0; background: rgba(15, 23, 42, 0.92);
      z-index: 20; padding: 20px; align-items: center; justify-content: center;
    }}
    .overlay.active {{ display: flex; }}
    .q-box {{ background: #fff; color: #0f172a; width: 100%; max-width: 540px; border-radius: 12px; padding: 20px; box-shadow: 0 10px 25px rgba(0,0,0,0.3); }}
    .q-tag {{ font-size: 11px; text-transform: uppercase; letter-spacing: 0.05em; color: #4f46e5; font-weight: 700; margin-bottom: 6px; }}
    .q-text {{ font-size: 16px; font-weight: 600; margin: 0 0 14px; line-height: 1.4; }}
    .opt-btn {{
      display: block; width: 100%; text-align: left; padding: 10px 12px; margin-bottom: 8px;
      border: 1.5px solid #cbd5e1; border-radius: 8px; background: #fff; cursor: pointer;
      font-size: 14px; transition: all 0.15s;
    }}
    .opt-btn:hover {{ border-color: #6366f1; background: #eef2ff; }}
    .feedback {{ margin-top: 10px; padding: 10px 12px; border-radius: 8px; font-size: 13px; display: none; }}
    .feedback.err {{ display: block; background: #fef2f2; color: #991b1b; border: 1px solid #fecaca; }}
    .feedback.ok {{ display: block; background: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; }}
    .q-actions {{ display: flex; justify-content: space-between; margin-top: 14px; gap: 8px; }}
    .btn-sec {{ background: #f1f5f9; border: 1px solid #cbd5e1; color: #334155; padding: 8px 12px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 600; }}
    .btn-pri {{ background: #4f46e5; border: none; color: #fff; padding: 8px 14px; border-radius: 8px; cursor: pointer; font-size: 13px; font-weight: 600; }}
    .footer {{ padding: 10px 16px; display: flex; justify-content: space-between; align-items: center; background: #f8fafc; border-top: 1px solid #e2e8f0; font-size: 12px; color: #475569; }}
    .dots {{ display: flex; gap: 6px; flex-wrap: wrap; }}
    .dot {{ padding: 3px 8px; border-radius: 999px; background: #e2e8f0; color: #475569; font-weight: 600; font-size: 11px; }}
    .dot.done {{ background: #dcfce7; color: #166534; }}
    #sync-status {{ font-size: 12px; font-weight: 600; color: #475569; }}
  </style>
</head>
<body>
  <div class="card">
    <div class="header">
      <h4 id="vid-title"></h4>
      <span class="badge" id="progress-badge">0 / 0 Checkpoints</span>
    </div>
    <div class="player-wrap">
      <div id="player"></div>
      <div class="overlay" id="q-overlay">
        <div class="q-box">
          <div class="q-tag" id="q-tag"></div>
          <p class="q-text" id="q-text"></p>
          <div id="q-options"></div>
          <div class="feedback" id="q-feedback"></div>
          <div class="q-actions">
            <button class="btn-sec" id="rewatch-btn">↺ Rewatch 20s</button>
            <button class="btn-pri" id="continue-btn" style="display:none;">Continue Video ▶</button>
          </div>
        </div>
      </div>
    </div>
    <div class="footer">
      <div class="dots" id="cp-dots"></div>
      <span id="sync-status">🔒 Fast-forwarding locked until checkpoints are answered</span>
    </div>
  </div>

  <script>
    const CFG = {config_json};
    const sb = window.supabase.createClient(CFG.supabaseUrl, CFG.supabaseKey);

    document.getElementById("vid-title").textContent = `${{CFG.title}} (${{CFG.standard}})`;
    const completedIdx = new Set();
    let activeIdx = null;
    let maxAllowedTime = 0;
    let player = null;
    let pollTimer = null;

    function fmtTime(sec) {{
      const m = Math.floor(sec / 60);
      const s = Math.floor(sec % 60);
      return `${{m}}:${{s < 10 ? "0" : ""}}${{s}}`;
    }}

    function renderStatus() {{
      const total = CFG.checkpoints.length;
      const done = completedIdx.size;
      const badge = document.getElementById("progress-badge");
      badge.textContent = done === total ? `✅ All ${{total}} Checkpoints Done!` : `${{done}} / ${{total}} Checkpoints`;
      badge.className = done === total ? "badge done" : "badge";

      const dots = document.getElementById("cp-dots");
      dots.innerHTML = "";
      CFG.checkpoints.forEach((cp, i) => {{
        const span = document.createElement("span");
        span.className = completedIdx.has(i) ? "dot done" : "dot";
        span.textContent = `${{completedIdx.has(i) ? "✅" : "🔒"}} CP${{i + 1}} (${{fmtTime(cp.time)}})`;
        dots.appendChild(span);
      }});
    }}

    async function syncProgress() {{
      const done = completedIdx.size;
      const total = CFG.checkpoints.length;
      const isComplete = done >= total && total > 0;
      const statusEl = document.getElementById("sync-status");
      statusEl.textContent = "Saving progress...";
      const {{ error }} = await sb.from("wi_video_completions").upsert({{
        quiz_code: CFG.quizCode,
        student_id: CFG.studentId,
        student_name: CFG.studentName,
        standard: CFG.standard,
        checkpoints_completed: done,
        total_checkpoints: total,
        completed: isComplete,
        updated_at: new Date().toISOString()
      }}, {{ onConflict: "quiz_code,student_id,standard" }});

      if (error) {{
        statusEl.textContent = "⚠️ Could not save progress";
        console.error(error);
      }} else {{
        statusEl.textContent = isComplete ? "✅ Saved! Video reteach completed." : "💾 Progress saved";
      }}
    }}

    function showCheckpoint(idx) {{
      activeIdx = idx;
      player.pauseVideo();
      const cp = CFG.checkpoints[idx];
      document.getElementById("q-tag").textContent = `Checkpoint ${{idx + 1}} at ${{fmtTime(cp.time)}}`;
      document.getElementById("q-text").textContent = cp.question;
      const fb = document.getElementById("q-feedback");
      fb.className = "feedback";
      fb.textContent = "";
      document.getElementById("continue-btn").style.display = "none";

      const optsDiv = document.getElementById("q-options");
      optsDiv.innerHTML = "";
      cp.options.forEach((opt, optIdx) => {{
        const btn = document.createElement("button");
        btn.className = "opt-btn";
        btn.textContent = opt;
        btn.onclick = () => {{
          if (optIdx === cp.correct_index) {{
            fb.className = "feedback ok";
            fb.textContent = "Correct! Click Continue to keep watching.";
            completedIdx.add(idx);
            renderStatus();
            syncProgress();
            document.getElementById("continue-btn").style.display = "inline-block";
          }} else {{
            fb.className = "feedback err";
            fb.textContent = cp.hint ? `Not quite — Hint: ${{cp.hint}}` : "Not quite! Try again or rewatch the previous 20 seconds.";
          }}
        }};
        optsDiv.appendChild(btn);
      }});

      document.getElementById("q-overlay").classList.add("active");
    }}

    document.getElementById("rewatch-btn").onclick = () => {{
      const target = Math.max(0, (activeIdx !== null ? CFG.checkpoints[activeIdx].time : player.getCurrentTime()) - 20);
      document.getElementById("q-overlay").classList.remove("active");
      player.seekTo(target, true);
      player.playVideo();
    }};

    document.getElementById("continue-btn").onclick = () => {{
      document.getElementById("q-overlay").classList.remove("active");
      activeIdx = null;
      player.playVideo();
    }};

    function startPolling() {{
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(() => {{
        if (!player || typeof player.getCurrentTime !== "function") return;
        const cur = player.getCurrentTime();

        // Anti-skip: prevent jumping ahead past max watched time (2s grace buffer)
        if (cur > maxAllowedTime + 2.5 && completedIdx.size < CFG.checkpoints.length) {{
          player.seekTo(maxAllowedTime, true);
          return;
        }}
        if (cur > maxAllowedTime) maxAllowedTime = cur;

        if (activeIdx === null) {{
          for (let i = 0; i < CFG.checkpoints.length; i++) {{
            if (!completedIdx.has(i) && cur >= CFG.checkpoints[i].time) {{
              showCheckpoint(i);
              break;
            }}
          }}
        }}
      }}, 400);
    }}

    window.onYouTubeIframeAPIReady = function () {{
      player = new YT.Player("player", {{
        videoId: CFG.youtubeId,
        playerVars: {{ rel: 0, modestbranding: 1, playsinline: 1 }},
        events: {{
          onReady: () => startPolling()
        }}
      }});
    }};

    renderStatus();
    const tag = document.createElement("script");
    tag.src = "https://www.youtube.com/iframe_api";
    document.body.appendChild(tag);
  </script>
</body>
</html>
"""
    components.html(html_code, height=height, scrolling=False)