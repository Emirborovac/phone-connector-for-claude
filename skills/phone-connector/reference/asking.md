# Asking the user: ready-made questions

Use these with the `AskUserQuestion` tool. Adjust the words to the situation and keep the shape: a short question, a header of 12 characters or less, 2-4 options, the recommended one first. The user can always type something else through "Other".

## First run: how to explain things

- **Question:** How should I explain things while I set up and use your phone?
- **Header:** Style
- Options:
  - **Simple (Recommended)**: Plain words, no technical terms. I handle the details.
  - **Technical**: Show me the commands, versions and exact errors.

Save the answer to `~/.phone-connector/prefs.md` as `style: simple` or `style: technical`.

## Where the phone lives

- **Question:** Where should your Claude phone live?
- **Header:** Phone
- Options:
  - **On this computer (Recommended)**: A phone that runs in a window on your computer. Nothing to plug in. About 3 GB download.
  - **My real Android phone**: I connect to your own phone over Wi-Fi. Takes 5 minutes of setup on the phone.
  - **Explain the difference**: A short comparison before you choose.

(Explanation if asked: the phone on the computer is separate from your personal phone, always available, and easy to reset. Your real phone already has your apps and accounts, but must stay on and on the same Wi-Fi.)

## Permission to install

- **Question:** I need to download the Android phone software (about 3 GB, 10-20 minutes). Go ahead?
- **Header:** Install
- Options:
  - **Yes, install it (Recommended)**: I download and set everything up. You can keep working meanwhile.
  - **Show what will be installed**: The list of parts and where they go.
  - **Not now**: Nothing is installed. You can come back any time.

## Google's license (required once)

- **Question:** Android's tools come with Google's Android SDK license. Do you accept it?
- **Header:** License
- Options:
  - **I accept**: Continue the installation.
  - **Show me the license**: Link: https://developer.android.com/studio/terms
  - **Cancel**: Stop here. Nothing more is installed.

Only after "I accept", run install with `-AcceptLicenses` / `--accept-licenses`. Do not mark it as recommended: it's the user's decision.

## Phone size and memory (one call, two questions)

1. **Question:** Which phone size? **Header:** Size
   - **Standard (Recommended)**: Like a Pixel 7. Fits most apps perfectly. (`pixel_7`)
   - **Large**: Like a Pixel 7 Pro, more on screen. (`pixel_7_pro`)
   - **Small**: Like a Pixel 4a, lighter on the computer. (`pixel_4a`)
2. **Question:** How much memory should it get? **Header:** Memory
   - **4 GB (Recommended)**: Smooth for social and email apps. Needs a computer with 8 GB+.
   - **6 GB**: Faster with heavy apps. Needs 16 GB+.
   - **2 GB**: For computers with little memory. Slower.

Pick the recommendation from the computer's RAM in the `check` output: 8-15 GB → 4 GB, 16 GB+ → 4 GB (offer 6 GB), under 8 GB → 2 GB.

## Desktop icon

- **Question:** Put a "Claude Phone" icon on your desktop so you can open the phone any time?
- **Header:** Shortcut
- Options:
  - **Yes (Recommended)**: Double-click it to open your phone.
  - **No thanks**: I'll start it for you when you ask.

## Something the user must do

Give 1-3 numbered steps in a short message, then:

- **Question:** Let me know when that's done.
- **Header:** Next
- Options:
  - **Done**: I'll continue.
  - **It didn't work**: Tell me what you see and I'll help.
  - **Skip for now**: I'll leave this step out.

## Signing in to an app

Bring the app to its sign-in screen first, then:

- **Question:** Please sign in to Instagram on the phone window. I don't type passwords or codes. Pick Done when you're in.
- **Header:** Sign in
- Options:
  - **Done, I'm signed in**: I'll take a look and continue.
  - **I need help**: Tell me where you're stuck.
  - **Skip this app**: We'll do it later.

## What should I do? (after setup, or when the request is vague)

- **Question:** What would you like me to do on your phone?
- **Header:** Task
- Options (pick the 3 most relevant to what's installed):
  - **Check my inbox**: Summarize new emails and suggest replies.
  - **Catch up on LinkedIn**: Messages, invitations and notifications.
  - **Post something**: Instagram, Facebook, X or LinkedIn. You approve before it goes out.
  - **Reply to messages**: DMs and comments, with your approval for each.

## Before anything goes out (send, post, delete, follow...)

Show the exact content first: the app, the account, the recipient, and the full text in a quote block. Then:

- **Question:** Send this reply to Sarah on LinkedIn?
- **Header:** Confirm
- Options:
  - **Send it**: Goes out now, from your account.
  - **Change it**: Tell me what to change.
  - **Cancel**: Nothing is sent.

For a batch: "Reply to these 8 messages, one every few seconds?" with **"Send all 8"** / **"Let me check each one"** / **"Cancel"**.

## When something fails

- **Question:** The download stopped (no internet connection). What now?
- **Header:** Problem
- Options:
  - **Try again (Recommended)**: Downloads continue where they stopped.
  - **Show details**: The exact error.
  - **Stop for now**: Come back later.
