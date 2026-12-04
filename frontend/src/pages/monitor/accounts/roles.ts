/* A role as people read it (monitor.js roleName, roleAbout): the page's own words for the built-in roles (owner,
   admin, viewer, installer), the server's for any other, else the key itself; and which of the account's roles the
   role picker shows chosen. */
import type { MonitorTexts } from "../texts";
import type { RoleRow } from "./types";

/** The roles whose key is also their chip's class (.chip.owner, .chip.admin; viewer and installer have no rule of
 *  their own). */
export const BUILTIN_ROLES = ["owner", "admin", "viewer", "installer"];

/** A word of a map of the texts, only if the map itself has it ("constructor" is a possible role key, and every
 *  object inherits one). */
function own(map: unknown, key: string): string {
  const words = map as Record<string, unknown>;
  const found = Object.prototype.hasOwnProperty.call(words, key) ? words[key] : undefined;
  return typeof found === "string" ? found : "";
}

export function roleName(t: MonitorTexts, roles: readonly RoleRow[], key: string): string {
  return own(t.roleNames, key) || roles.find((r) => r.key === key)?.name || key;
}

export function roleAbout(t: MonitorTexts, role: RoleRow): string {
  return own(t.roleAbout, role.key) || role.description || "";
}

/** A role key as its chip's class: only a built-in one. A custom key may be any word, and as a class it would pick up
 *  an unrelated rule of monitor.css (`toast` hides it, `modal-back` covers the page, `off` turns it red). */
export function chipClass(key: string): string {
  return BUILTIN_ROLES.includes(key) ? `chip ${key}` : "chip";
}

/** The role the picker shows chosen for an account: one radio is checked, so of several roles the last one in the
 *  server's order — the one the old page's browser kept checked. None when the account holds none of them. */
export function chosenRole(roles: readonly RoleRow[], current: readonly string[]): string | null {
  for (let i = roles.length - 1; i >= 0; i -= 1) {
    if (current.includes(roles[i].key)) return roles[i].key;
  }
  return null;
}
