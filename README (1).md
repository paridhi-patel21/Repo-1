# BioAuthentic — Keystroke Dynamics Behavioral Biometrics

A second authentication factor that verifies **how** you type your password
(dwell time + flight time), not just whether the password string is correct.
Built with Streamlit, scikit-learn (`IsolationForest`), and MongoDB.

---

## 1. How it works (read this first)

| Term | Meaning |
|---|---|
| **Dwell time** | How long a single key is held down (keyup − keydown) |
| **Flight time** | Gap between releasing one key and pressing the next |
| **Feature vector** | `[dwell_1 ... dwell_n, flight_1 ... flight_(n-1)]` for a password of length `n` |
| **Enrollment** | User types their password ~10 times; those 10 feature vectors train a personal `IsolationForest` |
| **Login check** | Password is checked with `bcrypt` first (must match exactly); if correct, the new typing sample is scored by the user's `IsolationForest`. An "anomaly" verdict means the password was right but the *rhythm* wasn't — flagged as possible credential theft |

Streamlit's built-in `st.text_input` doesn't expose per-keystroke timing to
Python, so `keystroke_capture.py` embeds a small HTML/JS input field that:
1. Records `performance.now()` on every `keydown`/`keyup`.
2. On submit, encodes `{value, events}` as JSON into a URL query parameter
   and reloads the page.
3. `st.query_params` is read back in Python with millisecond-accurate timing intact.

This avoids having to build a full custom React component while still
getting real keystroke-level data.

---

## 2. Project structure

```
bioauthentic/
├── requirements.txt
├── .env.example
├── database.py            # MongoDB connection + CRUD (users, login_attempts)
├── feature_extraction.py  # raw events -> dwell/flight feature vector
├── keystroke_capture.py   # HTML/JS widget that captures timing
├── app.py                 # main Streamlit app (Register + Login)
└── README.md
```

---

## 3. Step-by-step setup

### Step 1 — Install Python & create a virtual environment
```bash
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
```

### Step 2 — Install dependencies
```bash
pip install -r requirements.txt
```

### Step 3 — Set up MongoDB (pick ONE option)

**Option A — Local MongoDB (fastest for development)**
```bash
# macOS
brew install mongodb-community
brew services start mongodb-community

# Ubuntu/Debian
sudo apt install mongodb
sudo systemctl start mongod
```
Your connection string will be `mongodb://localhost:27017/`.

**Option B — MongoDB Atlas (free cloud tier, recommended if you'll deploy this)**
1. Go to https://www.mongodb.com/cloud/atlas/register and create a free account.
2. Create a free (M0) cluster.
3. Under **Database Access**, create a user with a password.
4. Under **Network Access**, add your IP (or `0.0.0.0/0` for testing only).
5. Click **Connect > Drivers**, copy the connection string — it looks like
   `mongodb+srv://<user>:<password>@cluster0.xxxxx.mongodb.net/`.

### Step 4 — Configure environment variables
```bash
cp .env.example .env
```
Edit `.env` and paste your `MONGO_URI` from Step 3.

### Step 5 — Run the app
```bash
streamlit run app.py
```
Streamlit will open `http://localhost:8501` in your browser.

### Step 6 — Register a user
1. Sidebar → **Register**.
2. Enter a username and a password (pick something short, like 6–10
   characters — you'll retype it 10 times).
3. Click **Start typing enrollment**.
4. Retype the exact password 10 times as prompted. Type it *naturally* —
   don't use backspace (any typo forces a retry of that sample since the
   keystroke count must match the password length exactly).
5. Once 10/10 samples are collected, click **Train model & finish
   enrollment**. This fits an `IsolationForest` on your 10 feature vectors
   and stores the user document (username, bcrypt password hash, base64-
   pickled model) in the `users` collection in MongoDB.

### Step 7 — Test login
1. Sidebar → **Login**.
2. Enter the same username, then type the password **once**, the way you
   normally would.
3. Outcomes:
   - Wrong password → rejected immediately (rhythm never checked).
   - Correct password + normal rhythm → ✅ "Welcome back" with an anomaly score.
   - Correct password + abnormal rhythm → ⚠️ flagged as possible credential
     theft, access denied.

Try it two ways to see the model work:
- Log in normally → should pass.
- Log in **deliberately typing much slower/faster than usual**, hunt-and-peck
  style → should often get flagged, even though the password is correct.

---

## 4. MongoDB schema reference

**`users` collection**
```json
{
  "_id": ObjectId,
  "username": "alice",
  "password_hash": "$2b$12$...",      // bcrypt hash
  "model": "gANjc2tsZWFybi5lbn...",   // base64(pickle(IsolationForest))
  "created_at": ISODate
}
```

**`login_attempts` collection** (audit log — useful for a demo dashboard)
```json
{
  "username": "alice",
  "timestamp": ISODate,
  "password_ok": true,
  "decision": "ACCEPTED",              // or REJECTED_PASSWORD / FLAGGED_ANOMALY
  "anomaly_score": 0.113
}
```

You can inspect these anytime with `mongosh` or MongoDB Compass:
```bash
mongosh
use bioauthentic
db.users.find().pretty()
db.login_attempts.find().sort({timestamp:-1}).limit(10).pretty()
```

---

## 5. Known limitations (good "future work" talking points for your demo)

- **Fixed-text only**: the model only recognizes the rhythm of typing *that
  specific password string*, not free-text typing. That's standard for this
  class of system (static keystroke dynamics) — continuous/free-text
  dynamics is a harder research problem.
- **Small sample size**: 10 enrollment samples is enough for a demo but a
  production system would want 20–50+, and periodic re-enrollment as
  typing habits drift over time.
- **Single-device assumption**: typing rhythm can differ across keyboards
  (laptop vs. phone vs. mechanical keyboard) — worth mentioning as a
  limitation and possible extension (per-device profiles).
- **No rate limiting / lockout** yet — a real Zero Trust deployment would
  add attempt throttling and step-up authentication (e.g., email OTP) after
  an anomaly flag rather than an outright hard reject.

## 6. Ideas to extend it (nice bonus points)

- Add a small **admin dashboard** page (another `st.radio` mode) that reads
  `login_attempts` and plots anomaly scores over time per user with
  `st.line_chart` — this alone makes a strong demo screenshot.
- Swap `IsolationForest` for a **One-Class SVM** and compare accuracy —
  easy since the interface (`.fit`/`.predict`) is nearly identical in scikit-learn.
- Add **email alerting** (e.g., via `smtplib`) when a login is flagged as anomalous.
- Tie into Azure AD / Microsoft Entra as a **custom Conditional Access
  signal** for the "Zero Trust" framing — worth a slide even if you don't
  implement it, since it shows you understand where this fits into a real
  enterprise security stack.
