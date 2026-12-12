import type { PromptBlock, TableInfo } from "../../api/types";

export const PARTS: { id: PromptBlock; label: string }[] = [
  { id: "instructions", label: "Instructions" },
  { id: "fields", label: "Fields" },
  { id: "directories", label: "Directories" },
  { id: "history", label: "History" },
  { id: "recent", label: "Recent approvals" },
  { id: "corrections", label: "Corrections" },
  { id: "focus", label: "Similar past orders" },
  { id: "mail", label: "The mail" },
];

/** Tokens per prompt part: the backend's own count when it reports one, else the tables' estimates. */
export function composition(blocks: Partial<Record<PromptBlock, number>> | undefined, tables: TableInfo[]) {
  const sum = (role: TableInfo["role"]) => tables.filter((t) => t.role === role).reduce((n, t) => n + t.est_tokens, 0);
  const estimated: Partial<Record<PromptBlock, number>> = { directories: sum("directory"), history: sum("history") };
  return PARTS.map((p) => ({ ...p, tokens: blocks?.[p.id] ?? estimated[p.id] ?? 0 }));
}
