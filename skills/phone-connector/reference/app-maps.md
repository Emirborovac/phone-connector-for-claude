# App notes ("maps")

One Markdown file per app in `~/.phone-connector/apps/<package>.md` (get the path with `phone.py map-path <package>`). Read it before working in the app; update it when you learn something that would have saved time.

**Structure only, never personal data.** No contact names, message or email text, usernames, phone numbers, addresses or passwords. Write "a conversation row", not "the chat with Sarah".

## Template

The example below shows the shape of a notes file. Its details are illustrative: write what you actually see in the app.

```markdown
# LinkedIn (com.linkedin.android)
Last checked: 2026-11-27, app version 4.1.x, phone 1080x2400

## Getting around
- Bottom bar: Home, My Network, Post, Notifications, Jobs (labels as shown in `screen`).
- Messages: the chat-bubble icon at the top right of Home (desc "Messaging").

## Screens
### Messaging list
- Rows are clickable items; unread ones have bold text (not visible in `screen`; use a screenshot).
- Search box at the top: field "Search messages".

### Conversation
- Text field: "Write a message…" (#msg_edit_text). Send button desc "Send" appears after typing.
- Enter key adds a new line; tapping "Send" sends.

## Flows
- Reply to a message: Home → "Messaging" → tap row → tap field → type → confirm with user → tap "Send".
- Accept invitations: My Network → "Invitations" → each row has "Accept" / "Ignore".

## Traps
- A "Try Premium" popup can appear on opening; close with desc "Dismiss".
- After 20+ quick actions LinkedIn may show "You're doing that too fast": stop and tell the user.
```

## Tips

- Prefer labels and `#resource-ids` from `screen` over coordinates: coordinates change between phone sizes.
- Note the app version: apps redesign often. When a note is wrong, fix it instead of adding a second version.
- Keep each file under ~80 lines.
