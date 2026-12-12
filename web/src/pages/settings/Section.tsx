import type { ReactNode } from "react";
import { Button } from "../../components/Button";
import { Loader } from "../../components/Loader";
import type { Draft } from "./useDraft";

interface Props {
  title: string;
  actions?: ReactNode;
  note?: ReactNode;
  children: ReactNode;
}

export function Section({ title, actions, note, children }: Props) {
  return (
    <section className="sect">
      <header className="sect__head">
        <h1>{title}</h1>
        {actions && <div className="sect__actions">{actions}</div>}
      </header>
      {note && <p className="sect__note">{note}</p>}
      {children}
    </section>
  );
}

export function SectionLoading({ error }: { error?: Error }) {
  return error ? <p className="alert sect__alert">{error.message}</p> : <Loader text="Loading" />;
}

/** The save button of a section, with what the last save did. */
export function SaveButton<T>({ draft, label = "Save" }: { draft: Draft<T>; label?: string }) {
  return (
    <>
      <span className="sect__state" role="status">
        {draft.error ? "Not saved, see the messages below." : draft.saved && !draft.dirty ? "Saved." : ""}
      </span>
      <Button variant="primary" write disabled={!draft.dirty || draft.saving} onClick={draft.commit}>
        {label}
      </Button>
    </>
  );
}
