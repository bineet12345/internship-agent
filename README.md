# Internship agent

Finds internships, scores them against your profile, fills the application forms, and keeps track of everything. It runs on your own computer.

## Start on Windows

1. Unzip the folder somewhere permanent, for example `C:\Users\you\internship-agent`. Avoid OneDrive folders, because syncing can lock the database.
2. Double-click `setup.bat` once. It needs Python 3.11 or newer.
3. Double-click `start.bat`. The app opens at http://localhost:8787. Keep the black window open while you use it.

On macOS or Linux run `./start.sh`.

## First ten minutes

1. Choose a password. There is no reset, so note it down.
2. **Resume Manager**: upload your resume.
3. **My Profile**: check every field, fix mistakes, press **Confirm all**. The agent trusts only confirmed fields.
4. **My Profile, Saved answers**: add answers to questions every form asks, such as when you can start.
5. **Find Internships**: press **Search now**.
6. Open a good match and press **Prepare application**. Review the answers, then **Approve and send**.

## Keys (all optional)

Put them in `backend\.env`, then restart.

| Key | What it adds | Without it |
| --- | --- | --- |
| `ANTHROPIC_API_KEY` or `OPENAI_COMPAT_API_KEY` (Groq) | AI cover letters, drafts for open questions, better reading of resumes and descriptions | Letters are assembled from your own project descriptions. Open questions are left for you. |
| `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` | Many more listings in India | The other sources still work |
| `SMTP_*`, `NOTIFY_EMAIL` | Email notifications | Notifications appear in the app |

Settings has a Test button for the AI key. With an AI key, job descriptions, form questions and your education, skills, projects and experience are sent to that provider. Your name, email and phone are removed from resume text first and are never part of a prompt. Your saved answers are never sent.

## Where internships come from

Public feeds meant for listing jobs: Greenhouse, Lever and Ashby career boards (65 companies to begin with, editable in Settings), Himalayas, and optionally Adzuna and Arbeitnow.

LinkedIn, Internshala, Naukri, Indeed, Wellfound and Unstop do not allow apps to search or apply on them, so this app does not. Find Internships has ready-made searches for them and a **Save internship** bookmark that brings a listing into the app. Add campus placement openings with **Add one yourself**.

## How the score works

Required skills 50, preferred skills 10, kind of role 15, eligibility 15, proof in your projects or work 10. Parts a description does not mention are left out and the rest is scaled to 100. A related skill earns half credit, and "PyTorch or TensorFlow" counts as one requirement. A wrong graduation year, missing degree, 2+ years of experience, a CGPA limit or a passed deadline caps the score at 40. The rules are in `backend/app/services/matching.py` and the skill list is in `skills.py`.

## What the agent will and will not do

- It fills a form, takes a screenshot and stops. You approve, it opens the form again, checks the questions are unchanged, fills exactly what you approved, reads each answer back, and presses submit once.
- It marks an application as sent only when the site shows a confirmation. If not, it asks you to check and never presses again by itself.
- It never guesses personal questions, ticks a declaration for you, or handles passwords, ID numbers, bank details or codes.
- It stops at CAPTCHAs and sign-in pages. **Finish in browser** fills the rest and leaves the window to you.
- Google Forms that require sign-in: Google sometimes refuses sign-in inside automated browsers. If so, use **Copy answers** and your normal browser. File uploads inside Google Forms are also left to you.
- **Trusted Auto Apply** is off by default. Settings lists its rules. Google Forms can never be trusted sites.
- **Pause** in the top bar stops everything at once.

## Your data

Everything is in `backend\data`. Your profile, resumes, letters, saved answers, form answers and screenshots are encrypted with the key in `data\secret.key`. Job listings, notes and statuses are not. Back up the whole `data` folder: without `secret.key` the encrypted parts cannot be read. Anyone with the whole folder can read it, so do not share it. Git ignores it.

## Project layout

```
backend/app
  routers/      web API: auth, profile and resumes, internships and letters, applications, settings
  services/     resume_parser, skills, matching, discovery, letters, llm, automation, scheduler
  forms/        scan.js (finds questions), mapper.py (chooses answers), browser.py, agent.py
  sources/      job feed readers and the starting list of companies
  models.py     database tables       crypto.py  encryption       net.py  which sites may be opened
frontend/app    one folder per page; `out/` is the built site the server serves
```

Flow: feeds → `discovery` removes duplicates → `matching` scores → `agent.prepare` → your approval → `agent.submit` → tracker. Every profile change goes through `routers/profile.save`, which rescores all internships.

## Development

```
cd backend && pip install -r requirements-dev.txt && python -m pytest
cd frontend && npm install && npm run dev      # http://localhost:3000, with the backend running on 8787
npm run build                                  # refreshes frontend/out
```

The tests drive a real browser against local copies of a Google Form, a company form, a CAPTCHA page, a sign-in page and forms that change or never confirm.
