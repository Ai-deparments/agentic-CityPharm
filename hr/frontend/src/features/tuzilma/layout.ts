// Where every card stands. A department is a frame ("group" node) with its people inside, drawn as a small tree by
// manager; departments stand as a tree too (a department under the department of its head's manager). A position saved by a person wins;
// anything without one (a new hire, a new department) gets an automatic place that does not cover the saved ones.
import type { DepartmentInfo, Person, Pos } from "./api";

export const CARD_W = 232;
export const CARD_H = 76;
const GAP_X = 20;
const GAP_Y = 52;
const GRID_GAP_Y = 14;
export const PAD = 20;
const GROUP_MIN_W = 320;
const COMPACT_W = 340;
const GROUP_GAP = 72;
const SHELF_GAP = 96;

export const groupId = (id: number | null) => (id === null ? "d:none" : `d:${id}`);
export const personId = (id: number) => `p:${id}`;

/** Header of a department: name row + formula pills, two per row. */
export function headerHeight(visibleFormulas: number): number {
  return 70 + Math.ceil(visibleFormulas / 2) * 50;
}

interface TreeItem { person: Person; kids: TreeItem[] }

function isGrid(kids: TreeItem[]): boolean {
  return kids.length > 3 && kids.every((k) => k.kids.length === 0);
}

function gridCols(n: number): number {
  return Math.min(4, Math.max(2, Math.ceil(Math.sqrt(n))));
}

function widthOf(item: TreeItem | { kids: TreeItem[] }, virtual = false): number {
  const kids = item.kids;
  if (kids.length === 0) return virtual ? 0 : CARD_W;
  let w: number;
  if (isGrid(kids)) {
    const cols = gridCols(kids.length);
    w = cols * CARD_W + (cols - 1) * GAP_X;
  } else {
    w = kids.reduce((s, k) => s + widthOf(k), 0) + GAP_X * (kids.length - 1);
  }
  return virtual ? w : Math.max(CARD_W, w);
}

function placeKids(kids: TreeItem[], x0: number, width: number, y: number, out: Map<number, Pos>): number {
  if (kids.length === 0) return y;
  let bottom = y + CARD_H;
  if (isGrid(kids)) {
    const cols = gridCols(kids.length);
    const gridW = cols * CARD_W + (cols - 1) * GAP_X;
    const left = x0 + (width - gridW) / 2;
    kids.forEach((k, i) => {
      const pos = { x: left + (i % cols) * (CARD_W + GAP_X), y: y + Math.floor(i / cols) * (CARD_H + GRID_GAP_Y) };
      out.set(k.person.id, pos);
      bottom = Math.max(bottom, pos.y + CARD_H);
    });
    return bottom;
  }
  const total = kids.reduce((s, k) => s + widthOf(k), 0) + GAP_X * (kids.length - 1);
  let cx = x0 + (width - total) / 2;
  for (const k of kids) {
    const w = widthOf(k);
    bottom = Math.max(bottom, place(k, cx, w, y, out));
    cx += w + GAP_X;
  }
  return bottom;
}

function place(item: TreeItem, x0: number, width: number, y: number, out: Map<number, Pos>): number {
  out.set(item.person.id, { x: x0 + (width - CARD_W) / 2, y });
  return item.kids.length ? placeKids(item.kids, x0, width, y + CARD_H + GAP_Y, out) : y + CARD_H;
}

/** People of one department as a tree by manager, positions relative to the department's frame. */
export function layoutGroup(people: Person[], header: number): { pos: Map<number, Pos>; w: number; h: number } {
  const ids = new Set(people.map((p) => p.id));
  const byBoss = new Map<number | null, Person[]>();
  for (const p of people) {
    const boss = p.managerId !== null && ids.has(p.managerId) ? p.managerId : null;
    byBoss.set(boss, [...(byBoss.get(boss) ?? []), p]);
  }
  const seen = new Set<number>();
  const grow = (p: Person): TreeItem => {
    seen.add(p.id);
    const kids = (byBoss.get(p.id) ?? []).filter((k) => !seen.has(k.id)).sort(byReports(byBoss));
    return { person: p, kids: kids.map(grow) };
  };
  const roots = (byBoss.get(null) ?? []).sort(byReports(byBoss)).map(grow);
  // a manager loop (A → B → A) leaves people unreached: they become roots too
  for (const p of people) if (!seen.has(p.id)) roots.push(grow(p));
  const virtual = { kids: roots };
  const w = Math.max(GROUP_MIN_W - 2 * PAD, widthOf(virtual, true));
  const pos = new Map<number, Pos>();
  const bottom = placeKids(roots, PAD, w, header + PAD, pos);
  return { pos, w: w + 2 * PAD, h: (people.length ? bottom : header) + PAD };
}

function byReports(byBoss: Map<number | null, Person[]>) {
  return (a: Person, b: Person) => (byBoss.get(b.id)?.length ?? 0) - (byBoss.get(a.id)?.length ?? 0) || a.name.localeCompare(b.name);
}

export interface GroupBox { id: string; dept: DepartmentInfo; people: Person[]; header: number; x: number; y: number; w: number; h: number; childPos: Map<number, Pos> }

/**
 * Every department's frame and every person's place. `saved` positions win (a group's absolute, a person's relative to
 * its group); a person without one goes under the lowest saved card of the group, a group without one to the right.
 */
export function layoutAll(depts: DepartmentInfo[], people: Person[], saved: Record<string, Pos>, compact: boolean,
                          formulaCount: (d: DepartmentInfo) => number): GroupBox[] {
  const byDept = new Map<number | null, Person[]>();
  for (const p of people) byDept.set(p.departmentId, [...(byDept.get(p.departmentId) ?? []), p]);
  const everyone = new Set(people.map((p) => p.id));
  const tops = new Set(people.filter((p) => p.managerId === null || !everyone.has(p.managerId)).map((p) => p.departmentId));
  const boxes: GroupBox[] = depts.map((dept) => {
    const members = byDept.get(dept.id) ?? [];
    const header = headerHeight(formulaCount(dept));
    const auto = layoutGroup(members, header);
    const childPos = new Map<number, Pos>();
    const savedHere = members.filter((p) => saved[personId(p.id)]);
    let lowest = header + PAD;
    for (const p of savedHere) {
      const s = saved[personId(p.id)];
      const pos = { x: Math.max(PAD, s.x), y: Math.max(header + PAD, s.y) };
      childPos.set(p.id, pos);
      lowest = Math.max(lowest, pos.y + CARD_H + GAP_Y);
    }
    if (savedHere.length && savedHere.length < members.length) {
      const fresh = members.filter((p) => !saved[personId(p.id)]);
      fresh.forEach((p, i) => childPos.set(p.id, { x: PAD + (i % 4) * (CARD_W + GAP_X), y: lowest + Math.floor(i / 4) * (CARD_H + GRID_GAP_Y) }));
    } else if (!savedHere.length) {
      for (const [id, pos] of auto.pos) childPos.set(id, pos);
    }
    const box = { id: groupId(dept.id), dept, people: members, header, x: 0, y: 0, w: auto.w, h: auto.h, childPos };
    fitBox(box, compact);
    return box;
  });
  placeGroups(boxes, people, saved, tops);
  return boxes;
}

/**
 * Departments as a tree: a department hangs under the department of its head's manager (the head: the department's
 * head, else its top person). Each depth is one row; a parent is centred over its children. Saved places win; groups
 * without one go to the right of the saved ones.
 */
function placeGroups(boxes: GroupBox[], people: Person[], saved: Record<string, Pos>, tops: Set<number | null>) {
  const deptOf = new Map(people.map((p) => [p.id, p.departmentId]));
  const byId = new Map(boxes.map((b) => [b.dept.id, b]));
  const parent = new Map<GroupBox, GroupBox | null>();
  for (const box of boxes) {
    const ids = new Set(box.people.map((p) => p.id));
    const head = box.people.find((p) => p.id === box.dept.headId)
      ?? box.people.find((p) => p.managerId === null || !ids.has(p.managerId));
    const up = head && head.managerId !== null ? byId.get(deptOf.get(head.managerId) ?? null) : undefined;
    parent.set(box, up && up !== box ? up : null);
  }
  // a loop of departments (A under B under A): cut it at the first one met
  for (const box of boxes) {
    const seen = new Set<GroupBox>([box]);
    let up = parent.get(box);
    while (up) {
      if (seen.has(up)) {
        parent.set(box, null);
        break;
      }
      seen.add(up);
      up = parent.get(up);
    }
  }
  const kids = new Map<GroupBox | null, GroupBox[]>();
  for (const box of boxes) kids.set(parent.get(box) ?? null, [...(kids.get(parent.get(box) ?? null) ?? []), box]);
  const order = (list: GroupBox[]) => list.sort((a, b) =>
    Number(tops.has(b.dept.id)) - Number(tops.has(a.dept.id)) || b.people.length - a.people.length || a.dept.name.localeCompare(b.dept.name));
  const depthH: number[] = [];
  const width = new Map<GroupBox, number>();
  const measure = (box: GroupBox, depth: number): number => {
    depthH[depth] = Math.max(depthH[depth] ?? 0, box.h);
    const children = order(kids.get(box) ?? []);
    const sum = children.reduce((s, k) => s + measure(k, depth + 1), 0) + GROUP_GAP * Math.max(0, children.length - 1);
    const w = Math.max(box.w, sum);
    width.set(box, w);
    return w;
  };
  const roots = order(kids.get(null) ?? []);
  roots.forEach((r) => measure(r, 0));
  const rowY: number[] = [];
  depthH.forEach((h, i) => { rowY[i] = i === 0 ? 0 : rowY[i - 1] + depthH[i - 1] + SHELF_GAP; });
  const place = (box: GroupBox, x0: number, depth: number) => {
    const w = width.get(box) ?? box.w;
    box.x = x0 + (w - box.w) / 2;
    box.y = rowY[depth];
    const children = kids.get(box) ?? [];
    const sum = children.reduce((s, k) => s + (width.get(k) ?? k.w), 0) + GROUP_GAP * Math.max(0, children.length - 1);
    let cx = x0 + (w - sum) / 2;
    for (const k of children) {
      place(k, cx, depth + 1);
      cx += (width.get(k) ?? k.w) + GROUP_GAP;
    }
  };
  let x = 0;
  for (const r of roots) {
    place(r, x, 0);
    x += (width.get(r) ?? r.w) + GROUP_GAP;
  }
  const kept = boxes.filter((b) => saved[b.id]);
  if (!kept.length) return;
  for (const b of kept) {
    b.x = saved[b.id].x;
    b.y = saved[b.id].y;
  }
  let right = Math.max(...kept.map((b) => b.x + b.w)) + GROUP_GAP;
  let y = Math.min(...kept.map((b) => b.y));
  for (const b of boxes) {
    if (saved[b.id]) continue;
    b.x = right;
    b.y = y;
    y += b.h + GROUP_GAP;
    if (y > 4000) {
      y = Math.min(...kept.map((k) => k.y));
      right += 420;
    }
  }
}

/** The frame around its people (and never smaller than its header); compact: the header only. */
export function fitBox(box: { header: number; w: number; h: number; childPos: Map<number, Pos> }, compact: boolean) {
  if (compact) {
    box.w = COMPACT_W;
    box.h = box.header + 4;
    return;
  }
  let right = GROUP_MIN_W;
  let bottom = box.header + PAD;
  for (const pos of box.childPos.values()) {
    right = Math.max(right, pos.x + CARD_W + PAD);
    bottom = Math.max(bottom, pos.y + CARD_H + PAD);
  }
  box.w = right;
  box.h = bottom;
}
