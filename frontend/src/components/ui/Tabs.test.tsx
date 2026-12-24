import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";

import { Tabs } from "./Tabs";

const TABS = [
  ["a", "Alpha"],
  ["b", "Beta"],
  ["c", "Gamma"],
] as const;

function Example() {
  const [value, setValue] = useState<"a" | "b" | "c">("a");
  return (
    <Tabs label="Letters" tabs={TABS} value={value} onChange={setValue}>
      Panel {value}
    </Tabs>
  );
}

describe("Tabs", () => {
  it("has one tab stop and moves with arrows, Home and End, wrapping around", () => {
    render(<Example />);
    const tab = (name: string) => screen.getByRole("tab", { name });
    expect(screen.getAllByRole("tab").map((t) => t.tabIndex)).toEqual([0, -1, -1]);
    tab("Alpha").focus();
    fireEvent.keyDown(tab("Alpha"), { key: "ArrowLeft" });
    expect(tab("Gamma")).toHaveFocus();
    expect(screen.getByRole("tabpanel", { name: "Gamma" })).toHaveTextContent("Panel c");
    fireEvent.keyDown(tab("Gamma"), { key: "ArrowRight" });
    expect(tab("Alpha")).toHaveFocus();
    fireEvent.keyDown(tab("Alpha"), { key: "End" });
    expect(tab("Gamma")).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(tab("Gamma"), { key: "Home" });
    expect(tab("Alpha")).toHaveAttribute("aria-selected", "true");
  });
});
