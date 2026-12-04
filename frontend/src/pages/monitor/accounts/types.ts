/* What the web accounts' API answers (agentco/apps/accounts/views.py and managers.py): the shapes this view reads.
   Times are ISO text with an offset (Python's isoformat). */

/** GET /api/auth/users: one staff web account (the people who sign in to these pages, not bot users). */
export interface AccountRow {
  id: number;
  username: string;                       // lower case: ^[a-z0-9][a-z0-9._-]{1,62}$
  email: string | null;
  display_name: string;
  status: "active" | "disabled" | string; // anything but "active" counts as disabled
  must_change_password: boolean;          // not shown (as before)
  failed_logins: number;                  // not shown
  locked_until: string | null;            // not shown
  password_changed_at: string | null;
  created_at: string;
  last_login_at: string | null;
  sessions: number;                       // unrevoked sessions that have not expired
  roles: string[];                        // role keys, sorted
  departments?: string[] | null;          // the department ids it is limited to, sorted; null: every department
}

export interface UsersAnswer {
  users: AccountRow[];                    // active first, then by name: shown in this order
}

/** GET /api/auth/roles?lang=: a role, its grants and how many accounts hold it. */
export interface RoleRow {
  key: string;                            // owner | admin | viewer | a custom one: ^[a-z][a-z0-9_-]{1,40}$
  name: string;                           // the database's name (English for the built-in roles)
  description: string;
  builtin: boolean;
  permissions: string[];                  // "*", "area.*" or "area.action", sorted
  members: number;                        // disabled accounts included
}

export interface RolesAnswer {
  roles: RoleRow[];                       // owner, admin, viewer, then the custom ones
  permissions: Record<string, string>;    // every permission key → what it allows, in the asked language
}

/** POST /api/auth/users: the new account (without its sessions) and its one-time password. */
export interface CreatedAnswer {
  user?: Omit<AccountRow, "sessions"> | null;
  temporary_password: string | null;      // null only when a password was sent (this page never sends one)
}

/** POST /api/auth/users/<id>/password: a new one-time password (every session of the account ended, this page's own
 *  too when it is yours: the next read of anything answers 401). */
export interface ResetAnswer {
  temporary_password: string | null;
}

/** POST /api/auth/users/<id>/signout: how many sessions ended. */
export interface SignedOutAnswer {
  ended: number;
}
