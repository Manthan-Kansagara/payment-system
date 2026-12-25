import { expect, test } from "vitest";
import { money, toPaise } from "./format";

test("money uses Indian grouping", () => {
  expect(money(12345678)).toBe("₹1,23,456.78");
  expect(money(5)).toBe("₹0.05");
});

test("text becomes exact paise", () => {
  expect(toPaise("499")).toBe(49900);
  expect(toPaise("499.5")).toBe(49950);
  expect(toPaise("1.15")).toBe(115);
  expect(toPaise(" 0.07 ")).toBe(7);
  for (const bad of ["", "-5", "1e3", "1.234", "1,000", "abc"]) expect(toPaise(bad)).toBeNull();
});
