# Co-actor: the plan

One app with what an actor needs. For now it is for one person, on their own Mac and phone. A public version with a monthly membership may come later.

| # | Part | What it does | State |
|---|------|--------------|-------|
| 1 | Script breakdown | Upload a script. Get circumstances, characters, beats, easy-to-miss details, dos and don'ts, and rehearsal work. "Ways to see it" adds different readings, and Stanislavski, Michael Chekhov, Adler, Meisner and Hagen on the same scene | Built. Runs on your own Claude plan |
| 2 | Monologue writer | Describe a monologue, get a draft, change it through feedback | Built. Runs on your own Claude plan |
| 3 | Scenes | Describe a scene for two or three people, get up to three drafts, change the draft and the situation | Built. Runs on your own Claude plan |
| 4 | Scene partner | Reads the other parts aloud, moves the script up, hides your lines step by step, and drills the ones you looked at | Built. Uses the voices on your device |
| 5 | Character interview | Asks you questions as the character, one at a time, each growing out of your last answer. Never answers for you: when you're stuck it helps you imagine. Puts your answers together as the character's own story | Built. Being refined. Runs on your own Claude plan |
| 6 | Actioning | One playable verb for each thought, chosen by you. A coach asks about your verbs and never gives you one. Then three rounds of playing them, until the verbs are gone | Built. Being refined. Runs on your own Claude plan |
| 7 | Audition feedback | Upload an audition video, get notes from a teacher | Later |
| 8 | Study | Learn acting books chapter by chapter | Needs a decision on rights |
| 9 | Community | Actors connect, help each other with auditions, share scripts | With the public launch |
| 10 | Audition listings | Post and find current audition calls | With the public launch |
| 11 | Accounts and payments | Logins, membership, billing | Before the public launch |

Each AI part gets its own teacher: its own instructions in `app/prompts`, its own screen, and the shared script library.

## Things to settle

- **Books.** Many acting books, and most modern translations, are under copyright. A paid public app needs a licence, or its own original chapter guides. Check each edition before adding it.
- **Audition videos.** Claude reads images and text, not video or sound. This part needs still frames from the video plus a transcript, so notes on voice will be limited unless we add another service.
- **Scripts people upload.** Before launch: terms, privacy policy, and a way to delete everything.
- **Community and listings.** They need moderation, reporting, and checks against fake casting calls.
- **Phone.** It works on a phone through the Mac, on the same Wi-Fi. Using it anywhere, without the Mac, comes with moving online. Every new screen has to work at phone size.
- **Other people using it.** The app now runs on one person's own Claude plan, which is only allowed for their own use. Before anyone else uses it, `app/claude.py` has to move to the Claude API, which is paid by use.
- **Moving online.** Logins, a hosted database, file storage, limits per member, and a Claude key held on the server.
