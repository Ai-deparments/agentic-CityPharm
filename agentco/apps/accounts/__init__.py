"""Staff web accounts and signing in (docs/web-access.md, decisions/011, 015). Kept apart, as before Django:

    authentication — who is this?                     authorization — may they do this?
      models.WebUser + WebUserManager.sign_in            WebUser.has_perm: the permission keys of the account's
      hashers.py      Argon2id, Django's format          roles (agentco/apps/accounts/permissions.py lists them); code
      sessions.py     hashed session tokens               checks permissions, never roles
      backends.py     Django's authenticate()            access.py: who is asking (an account, or the one-time
      middleware.py   the session cookie                  key's holder) and @requires(permission): 401 / 403
      views.py        /api/auth/…: signing in and out, the accounts
      passwords.py    the password rules and hashes   permissions.py: every permission key, roles' grants, Principal
      rules.py        names, e-mail, the lock after wrong passwords, one-time passwords
      services.py     the same outside a request: `agentco users`, the owner's first account (seed_owner), the nightly
                      purge of ended sessions

People who talk to the agents are never web accounts: they are participants (the people app), and what they may ask
is their company.yaml `can_ask`.
"""
