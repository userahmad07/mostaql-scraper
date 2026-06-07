# Mostaql Job Scraper

Automatically monitors mostaql.com for new job listings every 5 minutes,
scores each job against your profile using Gemini AI, and emails you a
ready-to-paste proposal when a strong match is found.

---

## Setup (5 steps)

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Create your .env file

```bash
cp .env.example .env
```

Then open `.env` and fill in every value. See below for how to get each one.

### 3. Get your Mostaql session cookie

1. Open **mostaql.com** in Chrome and log in
2. Press `F12` → **Application** tab → **Cookies** → `https://mostaql.com`
3. Find the cookie named `laravel_session`
4. Copy its **Value** column
5. Paste it into `.env` as `MOSTAQL_SESSION_COOKIE`

> **Note:** This cookie expires every few days. If the scraper stops
> finding jobs, repeat these steps and update `.env`.

### 4. Get your Gemini API key

1. Go to https://aistudio.google.com/apikey
2. Click **Create API Key**
3. Paste the key into `.env` as `GEMINI_API_KEY`

### 5. Set up Gmail alerts

1. Enable **2-Step Verification** on your Google account
2. Go to [myaccount.google.com](https://myaccount.google.com) → **Security** → **App Passwords**
3. Select **Mail** → **Generate**
4. Copy the 16-character password (no spaces)
5. Paste it into `.env` as `GMAIL_APP_PASSWORD`
6. Set `GMAIL_ADDRESS` to the Gmail you want to send FROM
7. Set `NOTIFY_EMAIL` to where you want to RECEIVE alerts

---

## Run

```bash
python main.py
```

The scraper runs immediately on startup, then repeats every 5 minutes.
A log file `scraper.log` is created in the same directory.

Press `Ctrl+C` to stop.

---

## Personalise your profile

Open `gemini_client.py` and update the **"## Your Profile"** section
inside `SYSTEM_PROMPT` with your actual skills, preferred rates, and
project types. This directly affects scoring quality.

---

## Adjust selectors (if jobs stop showing up)

If the scraper runs but finds 0 jobs, Mostaql's HTML may have changed.

1. Open https://mostaql.com/projects in Chrome (logged in)
2. Right-click a job card → **Inspect**
3. Find the repeating container element (look for a `<tr>` or `<div>` with a class like `project`)
4. Open `scraper.py` and update the `CARD_SELECTORS` list at the top of the file

---

## Files

| File | Purpose |
|------|---------|
| `main.py` | Entry point and scheduler |
| `scraper.py` | Fetches and parses Mostaql pages |
| `gemini_client.py` | Scores jobs and writes proposals via Gemini |
| `emailer.py` | Sends alert emails via Gmail |
| `database.py` | SQLite tracking of seen/emailed jobs |
| `config.py` | Loads and validates .env settings |
| `jobs.db` | Created automatically on first run |
| `scraper.log` | Created automatically on first run |
