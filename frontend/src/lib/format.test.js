import { describe, expect, it } from "vitest";
import { inr, shortInr, newKey } from "./format";

describe("inr", () => {
  it("uses Indian digit grouping", () => {
    expect(inr(1234567.5)).toBe("₹12,34,567.50");
    expect(inr(50000)).toBe("₹50,000");
    expect(inr(999)).toBe("₹999");
  });
  it("shows negatives with a minus sign and optional plus", () => {
    expect(inr(-2000)).toBe("−₹2,000");
    expect(inr(2000, { sign: true })).toBe("+₹2,000");
  });
  it("shows a dash for missing values", () => {
    expect(inr(null)).toBe("—");
    expect(inr(undefined)).toBe("—");
  });
});

describe("helpers", () => {
  it("shortens large amounts", () => { expect(shortInr(12000)).toBe("₹12k"); expect(shortInr(250000)).toBe("₹2.5L"); });
  it("makes unique idempotency keys of at least 8 characters", () => {
    const a = newKey(), b = newKey();
    expect(a).not.toBe(b); expect(a.length).toBeGreaterThanOrEqual(8);
  });
});
