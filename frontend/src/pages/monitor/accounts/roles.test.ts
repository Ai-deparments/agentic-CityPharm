/* A role's name, description, chip and the role the picker shows chosen. */
import { describe, expect, it } from "vitest";
import { texts } from "../texts";
import { chipClass, chosenRole, roleAbout, roleName } from "./roles";
import type { RoleRow } from "./types";

function role(key: string, more: Partial<RoleRow> = {}): RoleRow {
  return { key, name: `${key} (db)`, description: "", builtin: false, permissions: [], members: 0, ...more };
}

const ROLES = [
  role("owner", { name: "Owner", description: "Everything.", builtin: true }),
  role("admin", { name: "Administrator", description: "Runs the company: monitoring, …", builtin: true }),
  role("viewer", { name: "Viewer", description: "Reads.", builtin: true }),
  role("auditor", { name: "Auditor", description: "Reads the back office" }),
];

describe("a role as people read it", () => {
  it("names the built-in roles in the page's words, the others by the server's name, else by the key", () => {
    expect(roleName(texts.en, ROLES, "owner")).toBe("Owner");
    expect(roleName(texts.en, ROLES, "admin")).toBe("Administrator");
    expect(roleName(texts.uz, ROLES, "owner")).toBe("Egasi");
    expect(roleName(texts.uz, ROLES, "viewer")).toBe("Kuzatuvchi");
    expect(roleName(texts.uz, [], "viewer")).toBe("Kuzatuvchi");                // even before the roles are read
    expect(roleName(texts.en, ROLES, "installer")).toBe("Installer (our team)");
    expect(roleName(texts.uz, [], "installer")).toBe("O‘rnatuvchi (bizning jamoa)");
    expect(roleName(texts.en, ROLES, "auditor")).toBe("Auditor");
    expect(roleName(texts.uz, ROLES, "auditor")).toBe("Auditor");
    expect(roleName(texts.en, ROLES, "cashier")).toBe("cashier");
    expect(roleName(texts.en, [], "constructor")).toBe("constructor");            // not a word every object has
    expect(roleName(texts.en, [role("constructor", { name: "Builder" })], "constructor")).toBe("Builder");
  });

  it("describes the built-in roles in the page's words and the others in the server's", () => {
    expect(roleAbout(texts.en, ROLES[0])).toBe("Everything, web accounts and their roles included, except switching departments and agents on and off (the installer does that)");
    expect(roleAbout(texts.en, ROLES[1])).toBe("Monitoring, test questions, company data, settings, bot users and staff");
    expect(roleAbout(texts.en, role("installer"))).toBe("Our team: everything the owner may, and switching departments and agents on and off");
    expect(roleAbout(texts.uz, role("installer"))).toBe("Bizning jamoa: egasi qila oladigan hamma narsa va bo‘limlar hamda agentlarni yoqish-o‘chirish");
    expect(roleAbout(texts.uz, ROLES[2])).toBe("Faqat monitoring");
    expect(roleAbout(texts.en, ROLES[3])).toBe("Reads the back office");
    expect(roleAbout(texts.en, role("blank"))).toBe("");
    expect(roleAbout(texts.en, role("constructor", { description: "Builds" }))).toBe("Builds");
  });

  it("gives only a built-in role's chip a class of its own", () => {
    expect(chipClass("owner")).toBe("chip owner");
    expect(chipClass("admin")).toBe("chip admin");
    expect(chipClass("viewer")).toBe("chip viewer");
    expect(chipClass("installer")).toBe("chip installer");
    for (const key of ["auditor", "off", "appr", "toast", "modal-back", "sr"]) expect(chipClass(key)).toBe("chip");
  });

  it("chooses one of an account's roles: the last of them in the server's order", () => {
    expect(chosenRole(ROLES, ["viewer"])).toBe("viewer");
    expect(chosenRole(ROLES, ["admin", "owner"])).toBe("admin");
    expect(chosenRole(ROLES, ["auditor", "owner"])).toBe("auditor");
    expect(chosenRole(ROLES, [])).toBeNull();
    expect(chosenRole(ROLES, ["gone"])).toBeNull();
    expect(chosenRole([], ["viewer"])).toBeNull();
  });
});
