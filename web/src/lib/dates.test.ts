import { describe, expect, it } from "vitest";
import { isoToDisplay, toIsoDate } from "./dates";
import { fromText, toText } from "./values";

describe("isoToDisplay", () => {
  it("shows an ISO date day first", () => {
    expect(isoToDisplay("2026-12-08")).toBe("08-12-2026");
  });

  it("shows nothing for no date and leaves other text alone", () => {
    expect(isoToDisplay(null)).toBe("");
    expect(isoToDisplay("")).toBe("");
    expect(isoToDisplay("next week")).toBe("next week");
  });
});

describe("toIsoDate", () => {
  it("reads day-month-year with dashes, dots, slashes or spaces", () => {
    for (const text of ["08-12-2026", "8.12.2026", "08/12/2026", "8 12 2026", " 08-12-2026 "]) {
      expect(toIsoDate(text)).toBe("2026-12-08");
    }
  });

  it("reads a two-digit year, a compact date and an ISO date", () => {
    expect(toIsoDate("08-12-26")).toBe("2026-12-08");
    expect(toIsoDate("08122026")).toBe("2026-12-08");
    expect(toIsoDate("2026-12-08")).toBe("2026-12-08");
  });

  it("places a date without a year near the reference date", () => {
    expect(toIsoDate("8/12", "2026-11-30T09:12:00+01:00")).toBe("2026-12-08");
    expect(toIsoDate("2-1", "2026-12-20")).toBe("2027-01-02");
    expect(toIsoDate("28-12", "2027-01-05")).toBe("2026-12-28");
  });

  it("refuses dates that do not exist and text that is not a date", () => {
    expect(toIsoDate("31-02-2026")).toBeNull();
    expect(toIsoDate("2026-13-01")).toBeNull();
    expect(toIsoDate("Tuesday")).toBeNull();
    expect(toIsoDate("08-12-202")).toBeNull();
  });

  it("round-trips through the display form", () => {
    expect(toIsoDate(isoToDisplay("2026-02-28"))).toBe("2026-02-28");
  });
});

describe("date fields in the form", () => {
  it("shows the value day first and stores it as ISO", () => {
    expect(toText("date", "2026-12-08")).toBe("08-12-2026");
    expect(fromText("date", "08-12-2026")).toEqual({ value: "2026-12-08" });
  });

  it("stores an empty box as no value and says how to type a bad one", () => {
    expect(fromText("date", "  ")).toEqual({ value: null });
    expect(fromText("date", "soon")).toHaveProperty("error");
  });
});

describe("other typed fields", () => {
  it("reads a clock in its usual spellings", () => {
    for (const text of ["8:30", "08.30", "8h30", "0830", "830"]) expect(fromText("time", text)).toEqual({ value: "08:30" });
    expect(fromText("time", "8")).toEqual({ value: "08:00" });
    expect(fromText("time", "25:00")).toHaveProperty("error");
  });

  it("reads whole numbers with thousands separators and decimals with a comma", () => {
    expect(fromText("weight", "24.000")).toEqual({ value: 24000 });
    expect(fromText("weight", "24 000")).toEqual({ value: 24000 });
    expect(fromText("integer", "33")).toEqual({ value: 33 });
    expect(fromText("weight", "24.5")).toHaveProperty("error");
    expect(fromText("decimal", "13,6")).toEqual({ value: 13.6 });
    expect(fromText("decimal", "13.6 m")).toHaveProperty("error");
  });
});
