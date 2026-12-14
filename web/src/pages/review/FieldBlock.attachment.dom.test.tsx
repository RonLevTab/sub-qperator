// @vitest-environment jsdom
// A value read from an attachment names the file, and its source line opens where it can be seen.
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { OrderField } from "../../api/types";
import { FieldBlock } from "./FieldBlock";

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

afterEach(() => {
  document.body.innerHTML = "";
});

const field = (over: Partial<OrderField>): OrderField =>
  ({
    key: "gross_weight",
    label: "Gross weight",
    type: "text",
    group: "goods",
    required: false,
    origin: "mail",
    hint: "",
    values: [],
    table: null,
    min: null,
    max: null,
    max_length: null,
    value: "24000",
    model_value: "24000",
    source: "mail",
    quote: "24.000 kg",
    quote_span: null,
    past_orders: [],
    note: "",
    flags: [],
    edited: false,
    master: null,
    habit: [],
    ...over,
  }) as unknown as OrderField;

function show(f: OrderField, doc: string | null, onShow: (tab: string) => void) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  act(() =>
    root.render(
      <MemoryRouter>
        <FieldBlock
          field={f}
          value={f.value}
          edited={false}
          lit={false}
          readOnly={false}
          refDate="2026-12-14"
          onChange={() => {}}
          onReset={() => {}}
          onFocus={() => {}}
          onBlur={() => {}}
          onHover={() => {}}
          onShow={onShow}
          doc={doc}
        />
      </MemoryRouter>,
    ),
  );
  return { src: host.querySelector<HTMLElement>(".src"), root };
}

it("opens the Attachments tab for a value read from a file sent whole", () => {
  const onShow = vi.fn();
  const { src, root } = show(field({}), "loads.pdf", onShow);
  expect(src?.tagName).toBe("BUTTON");
  expect(src?.textContent).toBe("Attachment · loads.pdf");
  act(() => src?.click());
  expect(onShow).toHaveBeenCalledExactlyOnceWith("attachments");
  act(() => root.unmount());
});

it("opens the mail's text for a value with a span, and still names the attachment", () => {
  const onShow = vi.fn();
  const { src, root } = show(field({ quote_span: [120, 129] }), "pallets.csv", onShow);
  expect(src?.tagName).toBe("BUTTON");
  expect(src?.textContent).toBe("Attachment · pallets.csv");
  act(() => src?.click());
  expect(onShow).toHaveBeenCalledExactlyOnceWith("email");
  act(() => root.unmount());
});

it("shows This mail as plain text when the value has no span and no attachment", () => {
  const onShow = vi.fn();
  const { src, root } = show(field({}), null, onShow);
  expect(src?.tagName).toBe("SPAN");
  expect(src?.textContent).toBe("This mail");
  act(() => root.unmount());
});
