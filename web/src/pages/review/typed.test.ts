import { expect, it } from "vitest";
import { blankFields, typedValues } from "./typed";

it("sends the filled boxes as text, in the field's own form", () => {
  const values = {
    customer_code: " FRESHNL01 ",
    load_date: "2026-12-14",
    load_time: "08:30",
    gross_weight_kg: 24000,
    loading_meters: 13.6,
    load_reference: " ",
    goods_description: null,
  };
  expect(typedValues(values)).toEqual({
    customer_code: "FRESHNL01",
    load_date: "2026-12-14",
    load_time: "08:30",
    gross_weight_kg: "24000",
    loading_meters: "13.6",
  });
});

it("offers every field of the profile empty, none mandatory", () => {
  const [customer, weight] = blankFields([
    { key: "customer_code", label: "Customer", type: "code", table: "customers", group: "Order", required: true, origin: "either", hint: "" },
    { key: "gross_weight_kg", label: "Gross weight", type: "weight", group: "Goods", required: true, origin: "mail", hint: "", min: "1", max: "40000" },
  ]);
  expect(customer).toMatchObject({ table: "customers", required: false, value: null, model_value: null });
  expect(weight).toMatchObject({ group: "Goods", values: [], table: null, required: false, min: 1, max: 40000 });
});
