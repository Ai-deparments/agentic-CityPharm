"""hh.uz (HeadHunter) for HR app: read-only, through hh's official API (https://api.hh.ru, host=hh.uz).

- `auth`    the employer manager's OAuth (authorization_code + PKCE): the sign-in link, the code pasted back, tokens kept
            in COMPANY_DIR/hh_tokens.json (mode 600), the access token renewed with the refresh token when it expires.
- `client`  GET-only reads (POST only to /token): pacing (≤ HH_RATE_PER_SEC a second, ≤ HH_DAILY_LIMIT a day, shared by
            every process of the company), 429 and Retry-After, HH-User-Agent; errors never carry a token.
- `views`   what an agent may see (no names, contacts, age, photo, gender, free text) and what only the HR cabinet sees.
- `cli`     `hrapp hh login | status | logout` (main(argv)).

Nothing here writes to hh: no invitations, no messages, no state changes, no opening of a resume's contacts.
"""
