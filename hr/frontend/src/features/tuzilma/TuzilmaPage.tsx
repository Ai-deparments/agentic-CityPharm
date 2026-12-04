// Tashkiliy tuzilma: the org chart as a canvas. Departments are soft frames with their numbers and formulas, people sit
// inside as a tree by manager (the lines come from the database), and whoever may change job information can move the
// cards, add notes / future vacancies / frames, draw their own arrows and recolour things. The drawing is saved on the
// server for everyone; a person's card opens their full page.
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router";
import { toast } from "sonner";
import {
  Background,
  BackgroundVariant,
  ConnectionMode,
  Controls,
  MarkerType,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  applyNodeChanges,
  getNodesBounds,
  useNodesState,
  useReactFlow,
  type Connection,
  type Edge,
  type Node,
  type NodeChange,
  type OnSelectionChangeParams,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import {
  Building2,
  Calculator,
  CloudCheck,
  DownloadCloud,
  LayoutGrid,
  Loader2,
  Plus,
  Sigma,
  StickyNote,
  Trash2,
  UserPlus,
  Users,
  Wallet,
  X,
} from "lucide-react";

import { useShellUi } from "@/app/ui-store";
import { Button, Card, DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger, Input, SearchInput, SegmentedControl, Select, Skeleton, Textarea } from "@/components/ui";
import { EmptyState, Page } from "@/components/shared";
import { HttpError } from "@/lib/http";
import { cn } from "@/lib/cn";
import { formatInteger } from "@/lib/format";
import { useT, type MessageKey } from "@/i18n";
import {
  TUZILMA_KEY,
  checkFormula,
  saveCanvas,
  useOdooImport,
  useTuzilma,
  type Block,
  type BlockKind,
  type CanvasEdge,
  type ColorName,
  type FormulaDef,
  type ImportPlan,
  type Pos,
  type SavePatch,
  type Tuzilma,
} from "./api";
import { CARD_H, CARD_W, PAD, fitBox, groupId, layoutAll, personId } from "./layout";
import { EDGE_COLOR, NODE_TYPES, TINT, ViewContext, formulaLabel, formulaText, type ViewState } from "./nodes";
import { useQueryClient } from "@tanstack/react-query";
import "./tuzilma.css";

const COLORS: ColorName[] = ["none", "green", "blue", "violet", "orange", "teal", "yellow", "gray"];
const BLOCK_SIZE: Record<BlockKind, { w: number; h: number }> = { note: { w: 220, h: 112 }, vacancy: { w: CARD_W, h: CARD_H }, frame: { w: 520, h: 320 } };

function newId(prefix: string) {
  return `${prefix}${Math.random().toString(36).slice(2, 10)}`;
}

// ------------------------------------------------------------------ page
export function TuzilmaPage() {
  const t = useT();
  const { data, isLoading, isError, refetch } = useTuzilma();
  const [importOpen, setImportOpen] = useState(false);

  return (
    <Page className="gap-5 p-4 md:p-8">
      <Header data={data} onImport={() => setImportOpen(true)} />
      {data && importOpen ? <ImportPanel data={data} onClose={() => setImportOpen(false)} /> : null}
      {isError ? (
        <Card>
          <EmptyState title={t("tuzilma.errorTitle")} description={t("tuzilma.errorText")} action={<Button onClick={() => refetch()}>{t("common.action.tryAgain")}</Button>} />
        </Card>
      ) : isLoading || !data ? (
        <Card padding="none" className="h-[560px] p-6">
          <div className="flex gap-3"><Skeleton className="h-10 w-64" /><Skeleton className="h-10 w-40" /></div>
          <div className="mt-10 flex justify-center gap-6">
            {[0, 1, 2].map((i) => <Skeleton key={i} shape="block" className="h-[260px] w-[300px] rounded-[22px]" />)}
          </div>
        </Card>
      ) : data.people.length === 0 && !importOpen ? (
        <Card>
          <EmptyState
            size="lg"
            className="min-h-[480px]"
            title={t("tuzilma.empty.title")}
            description={
              <>
                {t("tuzilma.empty.text")}
                <br />
                <span className="text-ink-3">{data.can.import ? t("tuzilma.empty.odoo") : t("tuzilma.empty.ask")}</span>
              </>
            }
            action={data.can.import ? <Button leadingIcon={<DownloadCloud />} onClick={() => setImportOpen(true)}>{t("tuzilma.import.button")}</Button> : undefined}
          />
        </Card>
      ) : data.people.length === 0 ? null : (
        <ReactFlowProvider>
          <Canvas data={data} />
        </ReactFlowProvider>
      )}
    </Page>
  );
}

function Header({ data, onImport }: { data?: Tuzilma; onImport: () => void }) {
  const t = useT();
  const stats = data?.total.stats ?? {};
  const pay = data?.total.formulas.find((f) => f.key === "fot" && !f.hidden && !f.error);
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="min-w-0">
          <h1 className="text-2xl font-bold text-ink">{t("tuzilma.title")}</h1>
          <p className="mt-1 text-sm font-medium text-ink-2">{t("tuzilma.subtitle")}</p>
        </div>
        {data?.can.import && data.people.length > 0 ? (
          <Button variant="outline" size="sm" leadingIcon={<DownloadCloud />} onClick={onImport}>{t("tuzilma.import.button")}</Button>
        ) : null}
      </div>
      {data && data.people.length > 0 ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat icon={<Users />} label={t("tuzilma.stat.people")} value={formatInteger(stats.count ?? 0)} />
          <Stat icon={<Building2 />} label={t("tuzilma.stat.departments")} value={formatInteger(data.departments.filter((d) => d.id !== null).length)} />
          <Stat icon={<UserPlus />} label={t("tuzilma.stat.vacancies")} value={formatInteger((stats.vacancies ?? 0) + (stats.planned ?? 0))} />
          {pay ? (
            <Stat icon={<Wallet />} label={t("tuzilma.stat.payroll")} value={formulaText(pay.value, true)} />
          ) : (
            <Stat icon={<Sigma />} label={t("tuzilma.stat.offices")} value={formatInteger(data.offices.length)} />
          )}
        </div>
      ) : null}
    </div>
  );
}

function Stat({ icon, label, value }: { icon: ReactNode; label: string; value: string }) {
  return (
    <Card padding="none" className="flex items-center gap-3 px-3.5 py-3.5 md:gap-3.5 md:px-5 md:py-4">
      <span className="hidden size-10 shrink-0 sm:grid place-items-center rounded-full bg-subtle text-ink-2 [&_svg]:size-[18px] [&_svg]:stroke-[1.75]">{icon}</span>
      <div className="min-w-0">
        <p className="break-words text-base font-bold leading-6 tabular-nums text-ink sm:text-lg md:text-xl">{value}</p>
        <p className="text-xs font-medium leading-4 text-ink-2 sm:truncate">{label}</p>
      </div>
    </Card>
  );
}

// ------------------------------------------------------------------ import from Odoo
function ImportPanel({ data, onClose }: { data: Tuzilma; onClose: () => void }) {
  const t = useT();
  const run = useOdooImport();
  const [plan, setPlan] = useState<ImportPlan | null>(null);
  const [error, setError] = useState<string>("");

  const go = (apply: boolean) => {
    setError("");
    run.mutate(apply, {
      onSuccess: (result) => {
        setPlan(result);
        if (result.applied) {
          toast.success(t("tuzilma.import.done", { created: result.employees.create, updated: result.employees.update }));
          onClose();
        }
      },
      onError: (exc) => setError(exc instanceof HttpError && exc.code === "odoo.not_configured" ? t("tuzilma.import.notConfigured") : exc.message),
    });
  };

  return (
    <Card padding="none" className="p-5 md:p-6">
      <div className="flex items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3.5">
          <span className="grid size-10 shrink-0 place-items-center rounded-full bg-subtle text-ink-2"><DownloadCloud className="size-[18px]" strokeWidth={1.75} /></span>
          <div className="min-w-0">
            <h2 className="text-base font-bold text-ink">{t("tuzilma.import.title")}</h2>
            <p className="mt-1 max-w-[640px] text-sm font-medium text-ink-2">{t("tuzilma.import.text")}</p>
          </div>
        </div>
        <button type="button" onClick={onClose} aria-label={t("common.action.close")} className="grid size-8 shrink-0 place-items-center rounded-full text-ink-3 transition-colors hover:bg-subtle hover:text-ink">
          <X className="size-4" />
        </button>
      </div>
      {!data.odoo.configured && !plan ? (
        <p className="mt-4 rounded-[14px] bg-subtle px-4 py-3 text-sm font-medium text-ink-2">{t("tuzilma.import.notConfigured")}</p>
      ) : null}
      {error ? <p className="mt-4 rounded-[14px] bg-danger-soft px-4 py-3 text-sm font-medium text-danger">{error}</p> : null}
      {plan && !plan.applied ? (
        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <PlanItem label={t("tuzilma.import.inOdoo")} value={t("tuzilma.import.inOdooValue", { people: plan.in_odoo.active_employees, departments: plan.in_odoo.departments })} />
          <PlanItem label={t("tuzilma.import.create")} value={t("tuzilma.import.createValue", { people: plan.employees.create, departments: plan.departments.create, offices: plan.offices.create })} />
          <PlanItem label={t("tuzilma.import.update")} value={t("tuzilma.import.updateValue", { people: plan.employees.update, same: plan.employees.same, linked: plan.employees.link_by_name })} />
          <PlanItem label={t("tuzilma.import.managers")} value={t("tuzilma.import.managersValue", { set: plan.managers.set, skipped: plan.employees.archived_skipped })} />
        </div>
      ) : null}
      <div className="mt-5 flex flex-wrap items-center gap-3">
        {plan && !plan.applied ? (
          <>
            <Button size="sm" loading={run.isPending} disabled={plan.employees.create + plan.employees.update + plan.managers.set + plan.departments.create === 0} onClick={() => go(true)}>
              {t("tuzilma.import.apply")}
            </Button>
            <p className="text-xs font-medium text-ink-3">{t("tuzilma.import.backupNote")}</p>
          </>
        ) : (
          <Button size="sm" variant="outline" loading={run.isPending} disabled={!data.odoo.configured} onClick={() => go(false)}>
            {t("tuzilma.import.check")}
          </Button>
        )}
      </div>
    </Card>
  );
}

function PlanItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[16px] border border-line px-4 py-3">
      <p className="text-xs font-medium text-ink-3">{label}</p>
      <p className="mt-1 text-sm font-semibold text-ink">{value}</p>
    </div>
  );
}

// ------------------------------------------------------------------ the canvas
type SaveState = "idle" | "saving" | "saved" | "error";

function Canvas({ data }: { data: Tuzilma }) {
  const t = useT();
  const navigate = useNavigate();
  const client = useQueryClient();
  const flow = useReactFlow();
  const theme = useShellUi((s) => s.theme);
  const edit = data.can.edit;

  // the drawing, as this browser holds it (saved to the server shortly after each change)
  const [layout, setLayout] = useState<Record<string, Pos>>(data.canvas.layout);
  const [blocks, setBlocks] = useState<Block[]>(data.canvas.blocks);
  const [userEdges, setUserEdges] = useState<CanvasEdge[]>(data.canvas.edges);
  const [colors, setColors] = useState<Record<string, ColorName>>(data.canvas.colors);
  const version = useRef(data.canvas.version);
  const [saveState, setSaveState] = useState<SaveState>("idle");
  const pending = useRef<SavePatch>({});
  const timer = useRef<number | undefined>(undefined);

  // someone else saved (a newer version arrived): take theirs
  useEffect(() => {
    if (data.canvas.version > version.current) {
      version.current = data.canvas.version;
      setLayout(data.canvas.layout);
      setBlocks(data.canvas.blocks);
      setUserEdges(data.canvas.edges);
      setColors(data.canvas.colors);
    }
  }, [data.canvas]);

  const flush = useCallback(async () => {
    const patch = pending.current;
    pending.current = {};
    if (!Object.keys(patch).length) return;
    setSaveState("saving");
    try {
      const r = await saveCanvas(version.current, patch);
      version.current = r.version;
      setSaveState("saved");
      if (patch.blocks) void client.invalidateQueries({ queryKey: TUZILMA_KEY });   // planned vacancies change the numbers
    } catch (exc) {
      setSaveState("error");
      if (exc instanceof HttpError && exc.status === 409) {
        toast.error(t("tuzilma.save.conflict"));
        version.current = -1;
        void client.invalidateQueries({ queryKey: TUZILMA_KEY });
      } else toast.error(exc instanceof Error ? exc.message : t("tuzilma.save.error"));
    }
  }, [client, t]);

  const queue = useCallback((patch: SavePatch) => {
    if (!edit) return;
    pending.current = { ...pending.current, ...patch };
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush(), 700);
  }, [edit, flush]);

  useEffect(() => () => {
    window.clearTimeout(timer.current);
    if (Object.keys(pending.current).length) void flush();
  }, [flush]);

  // filters
  const [query, setQuery] = useState("");
  const [office, setOffice] = useState("");
  const [mode, setMode] = useState<"people" | "departments">("people");
  const compact = mode === "departments";
  const match = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q && !office) return null;
    return new Set(
      data.people
        .filter((p) => (!office || String(p.officeId) === office) && (!q || p.name.toLowerCase().includes(q) || p.jobTitle.toLowerCase().includes(q)))
        .map((p) => p.id),
    );
  }, [data.people, query, office]);

  const deptNames = useMemo(() => new Map(data.departments.map((d) => [d.id, d.name])), [data.departments]);
  const view = useMemo<ViewState>(() => ({ edit, compact, match, departmentName: (id) => (id == null ? "" : deptNames.get(id) ?? "") }), [edit, compact, match, deptNames]);

  // nodes: built from the data + the drawing; dragging moves them locally, a drop is saved
  const build = useCallback((): Node[] => {
    const visibleFormulas = (d: Tuzilma["departments"][number]) => d.formulas.filter((f) => !f.hidden).length;
    const boxes = layoutAll(data.departments, data.people, layout, compact, visibleFormulas);
    const names = new Map(data.people.map((p) => [p.id, p.name]));
    const out: Node[] = [];
    for (const b of blocks) {
      const size = BLOCK_SIZE[b.kind];
      out.push({
        id: b.id, type: b.kind, position: { x: b.x, y: b.y }, data: { block: b },
        width: b.kind === "frame" ? b.w ?? size.w : size.w, height: b.kind === "frame" ? b.h ?? size.h : size.h,
        zIndex: b.kind === "frame" ? -1 : 2, draggable: edit, deletable: edit, selectable: true,
      });
    }
    for (const box of boxes) {
      out.push({
        id: box.id, type: "department", position: { x: box.x, y: box.y }, width: box.w, height: box.h,
        data: { dept: box.dept, color: colors[box.id] ?? "none", head: box.dept.headId ? names.get(box.dept.headId) ?? "" : "", header: box.header },
        draggable: edit, deletable: false, selectable: true, dragHandle: undefined,
      });
      for (const p of box.people) {
        out.push({
          id: personId(p.id), type: "person", parentId: box.id, position: box.childPos.get(p.id) ?? { x: PAD, y: box.header + PAD },
          width: CARD_W, height: CARD_H, data: { person: p }, hidden: compact, draggable: edit, deletable: false, selectable: true,
        });
      }
    }
    return out;
  }, [data, layout, blocks, colors, compact, edit]);

  const [nodes, setNodes] = useNodesState<Node>([]);
  useEffect(() => {
    setNodes((current) => {
      const selected = new Set(current.filter((n) => n.selected).map((n) => n.id));
      return build().map((n) => (selected.has(n.id) ? { ...n, selected: true } : n));
    });
  }, [build, setNodes]);

  // the frame follows its people while one is dragged
  const refit = useCallback((list: Node[]) => {
    const kids = new Map<string, Node[]>();
    for (const n of list) if (n.parentId) kids.set(n.parentId, [...(kids.get(n.parentId) ?? []), n]);
    return list.map((n) => {
      if (n.type !== "department" || compact) return n;
      const header = (n.data as { header: number }).header;
      const childPos = new Map<number, Pos>();
      for (const k of kids.get(n.id) ?? []) childPos.set(Number(k.id.slice(2)), k.position);
      const box = { header, w: 0, h: 0, childPos };
      fitBox(box, false);
      return box.w === n.width && box.h === n.height ? n : { ...n, width: box.w, height: box.h };
    });
  }, [compact]);

  const onNodesChange = useCallback((changes: NodeChange[]) => {
    setNodes((list) => {
      const next = applyNodeChanges(changes, list).map((n) => {
        if (!n.parentId) return n;
        const header = (list.find((g) => g.id === n.parentId)?.data as { header?: number } | undefined)?.header ?? 0;
        const x = Math.max(PAD, n.position.x);
        const y = Math.max(header + PAD, n.position.y);
        return x === n.position.x && y === n.position.y ? n : { ...n, position: { x, y } };
      });
      return refit(next);
    });
    for (const c of changes) {
      if (c.type === "dimensions" && c.resizing === false && c.dimensions) {
        const dims = c.dimensions;
        setBlocks((bs) => {
          const nb = bs.map((b) => (b.id === c.id && b.kind === "frame" ? { ...b, w: Math.round(dims.width), h: Math.round(dims.height) } : b));
          queue({ blocks: nb });
          return nb;
        });
      }
    }
  }, [setNodes, refit, queue]);

  const onNodeDragStop = useCallback((_: unknown, __: Node, dragged: Node[]) => {
    if (!edit) return;
    const moved = new Map(dragged.map((n) => [n.id, n]));
    const movedBlocks = dragged.filter((n) => n.id.startsWith("b:"));
    if (movedBlocks.length) {
      setBlocks((bs) => {
        const nb = bs.map((b) => {
          const n = moved.get(b.id);
          return n ? { ...b, x: Math.round(n.position.x), y: Math.round(n.position.y) } : b;
        });
        queue({ blocks: nb });
        return nb;
      });
    }
    if (dragged.some((n) => !n.id.startsWith("b:"))) {
      // the first move freezes every card where it is now, so a later hire never pushes the others around
      const all = flow.getNodes();
      const next: Record<string, Pos> = { ...layout };
      for (const n of all) {
        if (n.id.startsWith("b:") || n.hidden) continue;
        if (Object.keys(layout).length === 0 || moved.has(n.id) || (n.parentId && moved.has(n.parentId)) || !next[n.id]) {
          next[n.id] = { x: Math.round(n.position.x), y: Math.round(n.position.y) };
        }
      }
      setLayout(next);
      queue({ layout: next });
    }
  }, [edit, flow, layout, queue]);

  // edges: who reports to whom (from the database) + the arrows drawn by hand
  const edges = useMemo<Edge[]>(() => {
    const out: Edge[] = [];
    const deptOf = new Map(data.people.map((p) => [p.id, p.departmentId]));
    // inside a department: person → person; between departments: frame → frame (the head is named on the frame),
    // so no line ever crosses another department's cards
    const seen = new Set<string>();
    for (const p of data.people) {
      if (p.managerId === null) continue;
      const a = groupId(deptOf.get(p.managerId) ?? null);
      const b = groupId(p.departmentId);
      if (a === b) {
        if (compact) continue;
        const faded = match !== null && !(match.has(p.id) || match.has(p.managerId));
        out.push({
          id: `m:${p.managerId}-${p.id}`, source: personId(p.managerId), target: personId(p.id), sourceHandle: "b", targetHandle: "t",
          type: "smoothstep", selectable: false, deletable: false, focusable: false,
          pathOptions: { borderRadius: 14 },
          style: { stroke: "var(--color-line-strong)", strokeWidth: 1.5, opacity: faded ? 0.3 : 1 },
        } as Edge);
        continue;
      }
      if (seen.has(`${a}>${b}`)) continue;
      seen.add(`${a}>${b}`);
      out.push({ id: `g:${a}>${b}`, source: a, target: b, sourceHandle: "b", targetHandle: "t", type: "smoothstep", selectable: false, deletable: false,
        focusable: false, pathOptions: { borderRadius: 18 }, style: { stroke: "var(--color-line-strong)", strokeWidth: 1.75 } } as Edge);
    }
    const shown = new Set(nodes.filter((n) => !n.hidden).map((n) => n.id));
    for (const e of userEdges) {
      if (!shown.has(e.source) || !shown.has(e.target)) continue;
      const color = EDGE_COLOR[e.color];
      out.push({
        id: e.id, source: e.source, target: e.target, type: "smoothstep", label: e.label || undefined, deletable: edit, selectable: true, zIndex: 3,
        markerEnd: { type: MarkerType.ArrowClosed, color, width: 18, height: 18 },
        style: { stroke: color, strokeWidth: 2, strokeDasharray: "6 5" },
        labelStyle: { fill: "var(--color-ink)", fontWeight: 600, fontSize: 12 },
        labelBgStyle: { fill: "var(--color-surface)" }, labelBgPadding: [8, 4], labelBgBorderRadius: 10,
        data: { user: true },
      });
    }
    return out;
  }, [data.people, compact, match, userEdges, nodes, edit]);

  const onConnect = useCallback((c: Connection) => {
    if (!edit || !c.source || !c.target || c.source === c.target) return;
    setUserEdges((es) => {
      const ne = [...es, { id: newId("e-"), source: c.source, target: c.target, label: "", color: "none" as ColorName }];
      queue({ edges: ne });
      return ne;
    });
  }, [edit, queue]);

  const removeBlock = useCallback((id: string) => {
    setBlocks((bs) => {
      const nb = bs.filter((b) => b.id !== id);
      setUserEdges((es) => {
        const ne = es.filter((e) => e.source !== id && e.target !== id);
        queue({ blocks: nb, edges: ne });
        return ne;
      });
      return nb;
    });
  }, [queue]);

  const removeEdge = useCallback((id: string) => {
    setUserEdges((es) => {
      const ne = es.filter((e) => e.id !== id);
      queue({ edges: ne });
      return ne;
    });
  }, [queue]);

  // selection → the side panel
  const [selected, setSelected] = useState<{ node?: string; edge?: string }>({});
  const onSelectionChange = useCallback(({ nodes: ns, edges: es }: OnSelectionChangeParams) => {
    setSelected({ node: ns[0]?.id, edge: es.find((e) => (e.data as { user?: boolean } | undefined)?.user)?.id });
  }, []);

  const wrap = useRef<HTMLDivElement>(null);
  const addBlock = (kind: BlockKind) => {
    const rect = wrap.current?.getBoundingClientRect();
    const center = rect ? flow.screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 }) : { x: 0, y: 0 };
    const size = BLOCK_SIZE[kind];
    // the free spot nearest the middle of the view, so a new block never lands on cards or on the last block
    let spot = { x: center.x - size.w / 2, y: center.y - size.h / 2 };
    const free = (x: number, y: number) =>
      flow.getIntersectingNodes({ x: x - 12, y: y - 12, width: size.w + 24, height: size.h + 24 }, true).every((n) => n.type === "frame");
    if (!free(spot.x, spot.y)) {
      search: for (let r = 1; r <= 24; r++) {
        for (let i = 0; i < 8 * r; i++) {
          const a = (i / (8 * r)) * Math.PI * 2;
          const x = spot.x + Math.cos(a) * r * 60;
          const y = spot.y + Math.sin(a) * r * 60;
          if (free(x, y)) {
            spot = { x, y };
            break search;
          }
        }
      }
    }
    const block: Block = {
      id: newId("b:"), kind, text: kind === "vacancy" ? t("tuzilma.block.vacancyDefault") : "", color: "none",
      x: Math.round(spot.x), y: Math.round(spot.y),
      ...(kind === "frame" ? { w: size.w, h: size.h } : {}), ...(kind === "vacancy" ? { count: 1, departmentId: null } : {}),
    };
    setBlocks((bs) => {
      const nb = [...bs, block];
      queue({ blocks: nb });
      return nb;
    });
    window.setTimeout(() => setNodes((ns) => ns.map((n) => ({ ...n, selected: n.id === block.id }))), 30);
  };

  // the first view: everything when it is readable, else the top of the tree at a readable size
  const focusTop = useCallback((animate = false) => {
    const rect = wrap.current?.getBoundingClientRect();
    const shown = flow.getNodes().filter((n) => !n.hidden && !n.parentId);
    if (!rect || !shown.length) return;
    const b = getNodesBounds(shown);
    const fit = Math.min(1, (rect.width - 48) / b.width, (rect.height - 48) / b.height);
    const duration = animate ? 450 : 0;
    if (fit >= (rect.width < 640 ? 0.55 : 0.8)) {
      void flow.fitView({ padding: 0.08, maxZoom: 1, duration });
      return;
    }
    const zoom = Math.max(rect.width < 640 ? 0.55 : 0.8, Math.min(1, (rect.width - 48) / b.width));
    const top = shown.filter((n) => n.type === "department").sort((a, c) => a.position.y - c.position.y || a.position.x - c.position.x)[0] ?? shown[0];
    const cx = top.position.x + (top.width ?? 0) / 2;
    // a top department wider than the screen starts at its left edge (centred, its title and first cards were cut off
    // on the left at 1440 and 390 — audit 27.11); a narrower one stays centred
    const wide = (top.width ?? 0) * zoom > rect.width - 48;
    const x = wide ? 24 - top.position.x * zoom : rect.width / 2 - cx * zoom;
    void flow.setViewport({ x, y: 24 - b.y * zoom, zoom }, { duration });
  }, [flow]);

  const focused = useRef("");
  useEffect(() => {
    if (!nodes.length || focused.current === mode) return;
    focused.current = mode;
    const id = window.setTimeout(() => focusTop(false), 30);
    return () => window.clearTimeout(id);
  }, [nodes.length, mode, focusTop]);

  const autoLayout = () => {
    setLayout({});
    queue({ layout: {} });
    window.setTimeout(() => focusTop(true), 60);
  };

  // search: fly to the matches
  useEffect(() => {
    if (!match || match.size === 0 || compact) return;
    const id = window.setTimeout(() => {
      void flow.fitView({ nodes: [...match].slice(0, 40).map((pid) => ({ id: personId(pid) })), duration: 450, padding: 0.35, maxZoom: 1.1 });
    }, 350);
    return () => window.clearTimeout(id);
  }, [match, compact, flow]);

  const [formulasOpen, setFormulasOpen] = useState(false);
  const selBlock = blocks.find((b) => b.id === selected.node);
  const selEdge = userEdges.find((e) => e.id === selected.edge);
  const selGroup = selected.node?.startsWith("d:") ? selected.node : undefined;
  const panel = formulasOpen ? "formulas" : edit && (selBlock || selEdge || selGroup) ? "selection" : null;

  const updateBlock = (id: string, patch: Partial<Block>) => setBlocks((bs) => {
    const nb = bs.map((b) => (b.id === id ? { ...b, ...patch } : b));
    queue({ blocks: nb });
    return nb;
  });
  const updateEdge = (id: string, patch: Partial<CanvasEdge>) => setUserEdges((es) => {
    const ne = es.map((e) => (e.id === id ? { ...e, ...patch } : e));
    queue({ edges: ne });
    return ne;
  });
  const setColor = (id: string, color: ColorName) => setColors((cs) => {
    const nc = { ...cs };
    if (color === "none") delete nc[id];
    else nc[id] = color;
    queue({ colors: nc });
    return nc;
  });

  const officeOptions = [{ value: "", label: t("tuzilma.allOffices") }, ...data.offices.map((o) => ({ value: String(o.id), label: o.name }))];

  return (
    <ViewContext.Provider value={view}>
      <Card padding="none" className="relative flex h-[calc(100dvh-220px)] min-h-[560px] flex-col overflow-hidden">
        <div className="flex flex-wrap items-center gap-2.5 border-b border-line px-3 py-3 md:px-4">
          <SearchInput size="sm" wrapperClassName="w-full sm:w-60" placeholder={t("tuzilma.search")} value={query} onValueChange={setQuery} aria-label={t("tuzilma.search")} />
          {data.offices.length > 1 ? (
            <Select size="sm" className="min-w-[150px] flex-1 sm:w-44 sm:flex-none" options={officeOptions} value={office} onValueChange={setOffice} aria-label={t("tuzilma.allOffices")} />
          ) : null}
          <SegmentedControl
            size="sm"
            value={mode}
            onValueChange={setMode}
            aria-label={t("tuzilma.mode")}
            options={[{ value: "people", label: t("tuzilma.mode.people") }, { value: "departments", label: t("tuzilma.mode.departments") }]}
          />
          <div className="ml-auto flex items-center gap-2">
            <SaveBadge state={saveState} edit={edit} />
            <Button size="sm" variant={formulasOpen ? "primary" : "outline"} leadingIcon={<Calculator />} onClick={() => setFormulasOpen((o) => !o)}>
              <span className="hidden sm:inline">{t("tuzilma.formulas")}</span>
            </Button>
            {edit ? (
              <>
                <Button size="sm" variant="outline" leadingIcon={<LayoutGrid />} onClick={autoLayout} title={t("tuzilma.autoLayoutHint")}>
                  <span className="hidden 2xl:inline">{t("tuzilma.autoLayout")}</span>
                </Button>
                <DropdownMenu>
                  <DropdownMenuTrigger asChild>
                    <Button size="sm" leadingIcon={<Plus />}><span className="hidden sm:inline">{t("tuzilma.add")}</span></Button>
                  </DropdownMenuTrigger>
                  <DropdownMenuContent align="end">
                    <DropdownMenuItem icon={<StickyNote />} onSelect={() => addBlock("note")}>{t("tuzilma.block.note")}</DropdownMenuItem>
                    <DropdownMenuItem icon={<UserPlus />} onSelect={() => addBlock("vacancy")}>{t("tuzilma.block.vacancy")}</DropdownMenuItem>
                    <DropdownMenuItem icon={<Users />} onSelect={() => addBlock("frame")}>{t("tuzilma.block.frame")}</DropdownMenuItem>
                  </DropdownMenuContent>
                </DropdownMenu>
              </>
            ) : null}
          </div>
        </div>
        <div ref={wrap} className="hr-flow relative min-h-0 flex-1 bg-app">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            nodeTypes={NODE_TYPES}
            onNodesChange={onNodesChange}
            onNodeDragStop={onNodeDragStop}
            onConnect={onConnect}
            onNodesDelete={(ns) => ns.forEach((n) => n.id.startsWith("b:") && removeBlock(n.id))}
            onEdgesDelete={(es) => es.forEach((e) => (e.data as { user?: boolean } | undefined)?.user && removeEdge(e.id))}
            onSelectionChange={onSelectionChange}
            onNodeClick={(_, n) => {
              if (n.type === "person") navigate(`/employees/${(n.data as { person: { ref: string } }).person.ref}`);
            }}
            connectionMode={ConnectionMode.Loose}
            nodesConnectable={edit}
            deleteKeyCode={edit ? ["Backspace", "Delete"] : null}
            colorMode={theme}
            minZoom={0.1}
            maxZoom={1.75}
            proOptions={{ hideAttribution: true }}
            defaultEdgeOptions={{ type: "smoothstep" }}
          >
            <Background variant={BackgroundVariant.Dots} gap={22} size={1.3} color="var(--color-line-strong)" />
            <Controls showInteractive={false} position="bottom-left" />
            <MiniMap className="!hidden md:!block" pannable zoomable nodeStrokeWidth={0} nodeBorderRadius={10}
              nodeColor={(n) => (n.type === "department" ? "var(--color-line)" : n.type === "person" ? "var(--color-line-strong)" : "var(--color-yellow-soft)")}
              maskColor="color-mix(in srgb, var(--color-app) 70%, transparent)" />
          </ReactFlow>
          {panel === "formulas" ? (
            <FormulaPanel data={data} edit={edit} onClose={() => setFormulasOpen(false)} />
          ) : panel === "selection" ? (
            <SidePanel title={selBlock ? t(`tuzilma.block.${selBlock.kind}`) : selEdge ? t("tuzilma.edge") : t("tuzilma.department")} onClose={() => setNodes((ns) => ns.map((n) => ({ ...n, selected: false })))}>
              {selBlock ? (
                <div className="flex flex-col gap-4">
                  <label className="flex flex-col gap-1.5 text-xs font-semibold text-ink-2">
                    {selBlock.kind === "vacancy" ? t("tuzilma.vacancy.title") : t("tuzilma.block.text")}
                    {selBlock.kind === "note" ? (
                      <Textarea rows={4} value={selBlock.text} maxLength={500} onChange={(e) => updateBlock(selBlock.id, { text: e.target.value })} />
                    ) : (
                      <Input size="sm" value={selBlock.text} maxLength={120} onChange={(e) => updateBlock(selBlock.id, { text: e.target.value })} />
                    )}
                  </label>
                  {selBlock.kind === "vacancy" ? (
                    <>
                      <label className="flex flex-col gap-1.5 text-xs font-semibold text-ink-2">
                        {t("tuzilma.vacancy.count")}
                        <Input size="sm" type="number" min={1} max={999} value={selBlock.count ?? 1} onChange={(e) => updateBlock(selBlock.id, { count: Math.max(1, Math.min(999, Number(e.target.value) || 1)) })} />
                      </label>
                      <label className="flex flex-col gap-1.5 text-xs font-semibold text-ink-2">
                        {t("tuzilma.department")}
                        <Select size="sm" value={selBlock.departmentId ? String(selBlock.departmentId) : ""} onValueChange={(v) => updateBlock(selBlock.id, { departmentId: v ? Number(v) : null })}
                          options={[{ value: "", label: t("tuzilma.vacancy.noDepartment") }, ...data.departments.filter((d) => d.id !== null).map((d) => ({ value: String(d.id), label: d.name }))]} />
                      </label>
                      <p className="text-xs font-medium text-ink-3">{t("tuzilma.vacancy.hint")}</p>
                    </>
                  ) : null}
                  <ColorPicker value={selBlock.color} onChange={(c) => updateBlock(selBlock.id, { color: c })} />
                  <Button size="sm" variant="outline" className="text-danger" leadingIcon={<Trash2 />} onClick={() => removeBlock(selBlock.id)}>{t("tuzilma.remove")}</Button>
                </div>
              ) : selEdge ? (
                <div className="flex flex-col gap-4">
                  <label className="flex flex-col gap-1.5 text-xs font-semibold text-ink-2">
                    {t("tuzilma.edge.label")}
                    <Input size="sm" value={selEdge.label} maxLength={60} onChange={(e) => updateEdge(selEdge.id, { label: e.target.value })} />
                  </label>
                  <ColorPicker value={selEdge.color} onChange={(c) => updateEdge(selEdge.id, { color: c })} />
                  <Button size="sm" variant="outline" className="text-danger" leadingIcon={<Trash2 />} onClick={() => removeEdge(selEdge.id)}>{t("tuzilma.remove")}</Button>
                </div>
              ) : selGroup ? (
                <div className="flex flex-col gap-4">
                  <p className="text-sm font-semibold text-ink">{deptNames.get(selGroup === "d:none" ? null : Number(selGroup.slice(2))) || t("tuzilma.noDepartment")}</p>
                  <ColorPicker value={colors[selGroup] ?? "none"} onChange={(c) => setColor(selGroup, c)} />
                  <p className="text-xs font-medium text-ink-3">{t("tuzilma.department.hint")}</p>
                </div>
              ) : null}
            </SidePanel>
          ) : null}
          {edit && !panel ? (
            <p className="pointer-events-none absolute right-3 top-3 hidden max-w-[300px] rounded-[14px] bg-surface/90 px-3 py-2 text-xs font-medium text-ink-3 shadow-card md:block">
              {t("tuzilma.editHint")}
            </p>
          ) : null}
        </div>
      </Card>
    </ViewContext.Provider>
  );
}

function SaveBadge({ state, edit }: { state: SaveState; edit: boolean }) {
  const t = useT();
  if (!edit || state === "idle") return null;
  return (
    <span className={cn("hidden items-center gap-1.5 text-xs font-medium md:inline-flex", state === "error" ? "text-danger" : "text-ink-3")}>
      {state === "saving" ? <Loader2 className="size-3.5 animate-spin" /> : <CloudCheck className="size-3.5" />}
      {t(`tuzilma.save.${state}`)}
    </span>
  );
}

function SidePanel({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const t = useT();
  return (
    <aside
      className={cn(
        "absolute inset-x-2 bottom-2 z-10 max-h-[70%] overflow-y-auto rounded-[20px] border border-line bg-surface p-4 shadow-popover",
        "md:inset-x-auto md:bottom-auto md:right-3 md:top-3 md:max-h-[calc(100%-24px)]",
        wide ? "md:w-[380px]" : "md:w-[300px]",
        "hr-panel-in",
      )}
    >
      <div className="mb-4 flex items-center justify-between gap-3">
        <h3 className="text-sm font-bold text-ink">{title}</h3>
        <button type="button" onClick={onClose} aria-label={t("common.action.close")} className="grid size-7 place-items-center rounded-full text-ink-3 transition-colors hover:bg-subtle hover:text-ink">
          <X className="size-4" />
        </button>
      </div>
      {children}
    </aside>
  );
}

function ColorPicker({ value, onChange }: { value: ColorName; onChange: (c: ColorName) => void }) {
  const t = useT();
  return (
    <div>
      <p className="mb-2 text-xs font-semibold text-ink-2">{t("tuzilma.color")}</p>
      <div className="flex flex-wrap gap-2">
        {COLORS.map((c) => (
          <button
            key={c}
            type="button"
            onClick={() => onChange(c)}
            aria-label={t(`tuzilma.color.${c}`)}
            title={t(`tuzilma.color.${c}`)}
            className={cn(
              "grid size-8 place-items-center rounded-full border transition-[transform,box-shadow] duration-150 hover:scale-105",
              TINT[c].box,
              value === c && "shadow-[0_0_0_2px_var(--color-surface),0_0_0_4px_var(--color-brand)]",
            )}
          >
            <span className={cn("size-2.5 rounded-full", TINT[c].dot)} />
          </button>
        ))}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ department formulas
function FormulaPanel({ data, edit, onClose }: { data: Tuzilma; edit: boolean; onClose: () => void }) {
  const t = useT();
  const client = useQueryClient();
  const [draft, setDraft] = useState<FormulaDef[]>(data.canvas.formulas);
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [saving, setSaving] = useState(false);
  const dirty = JSON.stringify(draft) !== JSON.stringify(data.canvas.formulas);

  const check = async (i: number, expr: string) => {
    if (!expr.trim()) return;
    const r = await checkFormula(expr).catch(() => null);
    setErrors((e) => ({ ...e, [i]: r && !r.ok ? r.error ?? "" : "" }));
  };

  const save = async () => {
    setSaving(true);
    try {
      await saveCanvas(data.canvas.version, { formulas: draft });
      await client.invalidateQueries({ queryKey: TUZILMA_KEY });
      toast.success(t("tuzilma.formula.saved"));
    } catch (exc) {
      toast.error(exc instanceof HttpError && exc.status === 409 ? t("tuzilma.save.conflict") : exc instanceof Error ? exc.message : t("tuzilma.save.error"));
    } finally {
      setSaving(false);
    }
  };

  const set = (i: number, patch: Partial<FormulaDef>) => setDraft((d) => d.map((f, j) => (j === i ? { ...f, ...patch } : f)));

  return (
    <SidePanel title={t("tuzilma.formulas")} onClose={onClose} wide>
      <p className="text-xs font-medium leading-5 text-ink-2">{t("tuzilma.formula.intro")}</p>
      <div className="mt-4 flex flex-col gap-3">
        {draft.map((f, i) => {
          const value = data.total.formulas.find((v) => v.key === f.key);
          return (
            <div key={i} className="rounded-[16px] border border-line p-3">
              {edit ? (
                <>
                  <div className="flex items-center gap-2">
                    <Input size="sm" wrapperClassName="flex-1" value={f.label} maxLength={60} placeholder={t("tuzilma.formula.label")} aria-label={t("tuzilma.formula.label")} onChange={(e) => set(i, { label: e.target.value })} />
                    <button type="button" aria-label={t("tuzilma.remove")} onClick={() => setDraft((d) => d.filter((_, j) => j !== i))} className="grid size-8 shrink-0 place-items-center rounded-full text-ink-3 transition-colors hover:bg-danger-soft hover:text-danger">
                      <Trash2 className="size-4" />
                    </button>
                  </div>
                  <Input size="sm" wrapperClassName="mt-2" className="font-mono" value={f.expr} maxLength={300} aria-label={t("tuzilma.formula.expr")} onChange={(e) => set(i, { expr: e.target.value })} onBlur={(e) => void check(i, e.target.value)} />
                  <label className="mt-2 flex items-center gap-2 text-xs font-medium text-ink-2">
                    <input type="checkbox" className="accent-[var(--color-brand)]" checked={f.money} onChange={(e) => set(i, { money: e.target.checked })} />
                    {t("tuzilma.formula.money")}
                  </label>
                </>
              ) : (
                <>
                  <p className="text-sm font-semibold text-ink">{formulaLabel(f)}</p>
                  <p className="mt-1 font-mono text-xs text-ink-2">{f.expr}</p>
                </>
              )}
              {errors[i] ? <p className="mt-1.5 text-xs font-medium text-danger">{errors[i]}</p> : null}
              {value && !value.hidden && !errors[i] ? (
                <p className="mt-1.5 text-xs font-medium text-ink-3">{t("tuzilma.formula.companyValue", { value: value.error ? "—" : formulaText(value.value, value.money) })}</p>
              ) : null}
            </div>
          );
        })}
      </div>
      {edit ? (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button size="sm" variant="outline" leadingIcon={<Plus />} disabled={draft.length >= 12}
            onClick={() => setDraft((d) => [...d, { key: `f${Date.now().toString(36).slice(-5)}`, label: "", expr: "=count", money: false }])}>
            {t("tuzilma.formula.add")}
          </Button>
          <Button size="sm" loading={saving} disabled={!dirty || draft.some((f) => !f.label.trim())} onClick={() => void save()}>{t("common.action.save")}</Button>
        </div>
      ) : null}
      <div className="mt-5 border-t border-line pt-4">
        <p className="mb-2 text-xs font-semibold text-ink-2">{t("tuzilma.formula.fields")}</p>
        <ul className="flex flex-col gap-1.5">
          {data.fields.map((f) => (
            <li key={f} className="flex items-baseline gap-2 text-xs">
              <code className="shrink-0 rounded-md bg-subtle px-1.5 py-0.5 font-mono text-[11px] text-ink">{f}</code>
              <span className="font-medium text-ink-2">{t(`tuzilma.field.${f}` as MessageKey)}</span>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-xs font-medium leading-5 text-ink-3">{t("tuzilma.formula.example")}</p>
      </div>
    </SidePanel>
  );
}
