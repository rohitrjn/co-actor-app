# Co-actor

An app for actors. Three parts are ready:

- **Scripts**: upload a script and get a breakdown of it, the way a teacher would work through it with you. Under **Ways to see it** you get different readings of the scene, and a button for each acting teacher. **Be interviewed as** your character asks you about their life, one question at a time, and never answers for you; you make the story, and at the end it is put together from your own words. **Find your actions** divides your lines into thoughts. For each one you choose a verb for what you're doing to the other person, and a coach asks about your choices without ever giving you a verb. Then you play them in three rounds, until the verbs are gone. **Rehearse with a scene partner** reads the other parts aloud while the script moves up, and hides your lines a little more each time. It listens through the microphone and answers when you finish your line; for that, use Chrome or Safari and allow the microphone.
- **Monologues**: describe one and get it written for you to practise with.
- **Scenes**: describe a scene for two or three people, get up to three different drafts, then change the draft or the situation until you're happy.

## Start it

Double-click `start.command`. Your browser opens at http://127.0.0.1:8010. Close the Terminal window to stop the app.

An example scene, "Kiraya", an example monologue, "Petrol", and an example scene for three, "Passport Size", are already there.

## Use it on your phone

Double-click `Start for phone.command`. A code appears on the Mac: scan it with your phone's camera. Both must be on the same Wi-Fi, and the Mac has to stay on with the Terminal window open. The phone shows the same scripts and monologues as the Mac.

The code is private. Anyone on your Wi-Fi who has it can open your scripts and use up your Claude plan's limits, so use it at home and not on public Wi-Fi.

## Connect to Claude

Breakdowns and monologues are written by Claude Code on this Mac, using your own Claude plan. There is no Console account, no API key and no credits to buy. They count towards your plan's normal limits.

```
~/.local/bin/claude update
~/.local/bin/claude auth login
```

The app only accepts a sign-in to a Claude plan. If Claude Code is signed in to the Console instead, the app says it isn't connected.

This is for your own use only. Anthropic doesn't allow an app to run other people's requests through a personal plan, so a public version needs the Claude API.

## What it reads

PDF, Final Draft (`.fdx`), Word (`.docx`) and text, in Hindi, Hinglish or English. Export Pages files to PDF first.

## Your scripts

Scripts and breakdowns are kept in the `data` folder on this computer. When you ask for a breakdown, that script is sent to Claude. In a character interview, your answers are sent too. When you show the coach your actions, your verbs and the story from your interview are sent. For a monologue or scene, your brief and any reference are sent. "Look things up online" also lets Claude search the web. Claude gets no access to other files on this Mac. Your Claude account's own privacy settings apply.

There are no logins yet, so the app only answers to this computer, and to a phone that has your code. Don't put it on the internet as it is.

## Change how it teaches

- `app/prompts/script_breakdown.md` is the teacher's method in plain English. Edit it and the next breakdown follows it.
- `app/prompts/interview.md` is how the character interviewer asks, and `interview_story.md` is how your answers become one story. The areas it can ask about are `AREAS` in `app/interview.py`.
- `app/prompts/actioning.md` is how the actioning coach looks at your verbs. The list you can look through is `static/verbs.js`; add your own there.
- `app/prompts/partner_lines.md` is how a script's lines are written out for the scene partner's voice. The speaking itself is done by the voices on your Mac or phone, in `static/partner.js`.
- `app/prompts/readings.md` is how different readings are found, and `teacher_view.md` is how a teacher's view is written. Each teacher has a file in `app/prompts/teachers/`: change it to refine that teacher. To add a teacher, add a file there, a line to `TEACHERS` in `app/views.py`, and the name to `ViewRequest` in `app/main.py`.
- `app/prompts/monologue.md` and `scene.md` are how the writer works, and `research.md` is what it looks up. The three ways into a first scene draft are `TAKES` in `app/writing.py`.
- `app/claude.py` has the model and the effort level, and is the only file that talks to Claude.
- To try other colours, change the block at the top of `static/style.css`.

## For developers

FastAPI and SQLite, with a plain HTML, CSS and JavaScript front end (no build step).

```
.venv/bin/python -m pytest              # tests, no account needed
.venv/bin/python tests/run_with_fake.py # the whole app with a stand-in for Claude, on port 8011
```
