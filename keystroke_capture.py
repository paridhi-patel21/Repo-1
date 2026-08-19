"""
Streamlit has no built-in way to read individual key-press timestamps from
st.text_input (it only gives you the final string on rerun). This module
works around that with a small embedded HTML/JS widget:

  1. A plain <input> field listens for keydown/keyup and records
     performance.now() timestamps for every key event.
  2. On submit (button click or Enter), it packages {value, events} as JSON
     and navigates the TOP window to the same URL with that JSON attached
     as a query parameter.
  3. Streamlit reruns, and app.py reads the payload back out of
     st.query_params, then deletes it so it doesn't replay on later reruns.

This avoids needing to build/compile a full custom React component while
still getting millisecond-accurate keystroke timing into Python.
"""
import json
import streamlit as st
import streamlit.components.v1 as components


def render_capture_widget(field_key: str, label: str, submit_label: str = "Submit", height: int = 140):
    html = f"""
    <div style="font-family: sans-serif;">
      <label style="display:block;margin-bottom:6px;">{label}</label>
      <input id="{field_key}_input" type="password" autocomplete="off"
             style="width:100%;padding:8px;font-size:16px;box-sizing:border-box;
                    border:1px solid #ccc;border-radius:6px;">
      <button id="{field_key}_btn" style="margin-top:10px;padding:8px 16px;
              border-radius:6px;border:none;background:#4f46e5;color:white;
              cursor:pointer;">{submit_label}</button>
    </div>
    <script>
      const inputEl = document.getElementById("{field_key}_input");
      const btnEl = document.getElementById("{field_key}_btn");
      let events = [];

      inputEl.focus();

      inputEl.addEventListener("keydown", (e) => {{
        if (e.repeat) return;
        events.push({{key: e.key, type: "down", time: performance.now()}});
      }});
      inputEl.addEventListener("keyup", (e) => {{
        events.push({{key: e.key, type: "up", time: performance.now()}});
      }});

      function submitData() {{
        const payload = {{ value: inputEl.value, events: events }};
        const encoded = encodeURIComponent(JSON.stringify(payload));
        const url = new URL(window.top.location.href);
        url.searchParams.set("{field_key}_data", encoded);
        url.searchParams.set("{field_key}_nonce", Date.now().toString());
        window.top.location.href = url.toString();
      }}

      btnEl.addEventListener("click", () => {{
        btnEl.disabled = true;
        btnEl.innerText = "Submitting...";
        btnEl.style.opacity = "0.6";
        btnEl.style.cursor = "not-allowed";
        submitData();
      }});
      inputEl.addEventListener("keydown", (e) => {{
        if (e.key === "Enter") {{
          e.preventDefault();
          submitData();
        }}
      }});
    </script>
    """
    components.html(html, height=height)


def read_capture_data(field_key: str):
    """
    Read (and immediately clear) the captured payload for `field_key` from
    st.query_params. Returns (typed_value, events) or (None, None) if the
    widget hasn't been submitted yet.
    """
    params = st.query_params
    raw = params.get(f"{field_key}_data")
    if raw is None:
        return None, None

    try:
        payload = json.loads(raw)
        return payload.get("value"), payload.get("events", [])
    finally:
        # Clear so this same submission doesn't get reprocessed on the next
        # unrelated rerun (e.g. clicking a different button later).
        if f"{field_key}_data" in params:
            del params[f"{field_key}_data"]
        if f"{field_key}_nonce" in params:
            del params[f"{field_key}_nonce"]