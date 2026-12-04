/* The documents, grouped by who reads them (monitor.js renderKnowledge's `docs`, docState): each file's type, name
   (its path on hover), size, age and whether it has been read, with a button that deletes it after asking. */
import { Fragment, useEffect, useRef } from "react";
import { Icon } from "../../../components/Icon";
import { fill } from "../../../lib/i18n";
import { Ago, errorText } from "../bits";
import { useMonitor } from "../context";
import { ConfirmDialog } from "../Modal";
import { extOf, groupDocs, modifiedIso, tileClass, tileLabel } from "./docs";
import { moreTexts } from "./moreTexts";
import type { KnowledgeDoc } from "./types";

export function DocList({ docs, onDeleted }: { docs: KnowledgeDoc[]; onDeleted: () => void }) {
  const { t, f, lang, openModal } = useMonitor();
  if (!docs.length) {
    return (
      <div className="empty">
        <div className="art"><Icon name="doc" /></div>
        <p>{t.knNone}</p>
      </div>
    );
  }
  return (
    <>
      {groupDocs(docs).map(([dept, files]) => (
        <Fragment key={dept}>
          <div className="section-title">{dept ? files[0].department_name || dept : t.knEveryone} · {files.length}</div>
          <div className="doc-list">
            {files.map((doc) => {
              const ext = extOf(doc.name);
              return (
                <div className="doc" data-path={doc.path} key={doc.path}>
                  <span className={tileClass(ext)}>{tileLabel(ext)}</span>
                  <div className="doc-name">
                    <b title={doc.path}>{doc.name}</b>
                    <small>{f.size(doc.size)} · <Ago iso={modifiedIso(doc.modified)} /></small>
                  </div>
                  <DocState doc={doc} />
                  <button type="button" className="icon-btn" data-doc="delete" title={t.knDelete}
                          aria-label={fill(moreTexts[lang].knDeleteFile, { name: doc.name })}
                          onClick={() => openModal(<DeleteDialog path={doc.path} onDeleted={onDeleted} />)}>
                    <Icon name="trash" />
                  </button>
                </div>
              );
            })}
          </div>
        </Fragment>
      ))}
    </>
  );
}

/** Whether the agents have read a file: read (how many passages), waiting, read but empty, could not read (the
 *  server's reason on hover), not a document. */
export function DocState({ doc }: { doc: KnowledgeDoc }) {
  const { t } = useMonitor();
  if (doc.state === "read") {
    return <span className="src real">{doc.passages === 1 ? t.knStRead1 : fill(t.knStRead, { n: doc.passages })}</span>;
  }
  if (doc.state === "waiting") return <span className="src demo">{t.knStWaiting}</span>;
  if (doc.state === "empty") return <span className="src none">{t.knStEmpty}</span>;
  if (doc.state === "problem") {
    return <span className="src err" title={doc.problem || ""}>{fill(t.knStProblem, { p: doc.problem || "" })}</span>;
  }
  return <span className="src none">{t.knStUnreadable}</span>;
}

/** "Delete rules.md?": the file goes when the person confirms; the list is read again. When the dialog was closed
 *  while the server worked, its answer no longer closes whatever dialog is open by then, and a refusal is told in
 *  the toast (it has no dialog left to show in). */
function DeleteDialog({ path, onDeleted }: { path: string; onDeleted: () => void }) {
  const { t, lang, server, closeModal, toast } = useMonitor();
  const open = useRef(true);
  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);
  const name = path.split("/").pop() ?? path;
  return (
    <ConfirmDialog
      title={fill(t.knDeleteTitle, { name })}
      lead={t.knDeleteLead}
      go={t.knDelete}
      tone="danger"
      action={async () => {
        try {
          await server.post("/api/data/documents/delete", { path }, lang);
        } catch (err) {
          if (!open.current) toast(errorText(err));
          throw err;
        }
        if (open.current) closeModal();
        onDeleted();
      }}
    />
  );
}
