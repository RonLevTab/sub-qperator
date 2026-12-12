import { useEffect, useState } from "react";
import { useResource } from "../../lib/hooks";

/** An editable copy of a saved resource: what changed, saving it, and what the server said. */
export function useDraft<T>(load: () => Promise<T>, save: (value: T) => Promise<unknown>) {
  const source = useResource(load, []);
  const [draft, setDraft] = useState<T | undefined>(undefined);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    if (source.data !== undefined) setDraft(source.data);
  }, [source.data]);

  const change = (next: T) => {
    setDraft(next);
    setSaved(false);
  };

  const commit = async () => {
    if (draft === undefined) return;
    setSaving(true);
    setError(null);
    try {
      await save(draft);
      await source.reload();
      setSaved(true);
    } catch (e) {
      setError(e as Error);
    } finally {
      setSaving(false);
    }
  };

  return {
    draft,
    change,
    commit,
    saving,
    saved,
    error,
    loadError: source.error,
    dirty: draft !== undefined && JSON.stringify(draft) !== JSON.stringify(source.data),
  };
}

export type Draft<T> = ReturnType<typeof useDraft<T>>;
