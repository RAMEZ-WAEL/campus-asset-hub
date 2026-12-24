import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation, useNavigate } from "react-router";
import { describe, expect, it } from "vitest";

import { ApiError } from "../api/client";
import { usePageFallback, useSearchBox, useUrlFilters } from "./hooks";

function Filters({ error = null }: { error?: unknown }) {
  const { values, page, set, update, setPage } = useUrlFilters(["status", "open", "search", "ticket"] as const, ["ticket"]);
  const [text, setText] = useSearchBox(values.search, (value) => set("search", value));
  const navigate = useNavigate();
  const past = usePageFallback(page > 1 ? error : null, page, setPage);
  return (
    <>
      <output>{useLocation().search}</output>
      <p>{past ? "stepping back" : `page ${page}`}</p>
      <input aria-label="Search" value={text} onChange={(e) => setText(e.target.value)} />
      <button onClick={() => update({ status: "", open: "all" })}>two at once</button>
      <button onClick={() => set("ticket", "7")}>open ticket</button>
      <button onClick={() => navigate("/")}>menu link</button>
    </>
  );
}

const show = (route: string, error?: unknown) =>
  render(
    <MemoryRouter initialEntries={[route]}>
      <Filters error={error} />
    </MemoryRouter>,
  );
const url = () => screen.getByRole("status").textContent;

describe("list filters in the URL", () => {
  it("applies several changes together and goes back to page one", () => {
    show("/?status=done&page=3");
    fireEvent.click(screen.getByText("two at once"));
    expect(url()).toBe("?open=all");
  });

  it("keeps the page when a key only opens something on top of the list", () => {
    show("/?page=3");
    fireEvent.click(screen.getByText("open ticket"));
    expect(url()).toBe("?page=3&ticket=7");
  });

  it("ignores a page that is not a positive whole number", () => {
    for (const bad of ["0", "-2", "abc", ""]) {
      const { unmount } = show(`/?page=${bad}`);
      expect(screen.getByText("page 1")).toBeInTheDocument();
      unmount();
    }
  });

  it("commits a search after a pause and follows changes made elsewhere", async () => {
    show("/?page=2");
    fireEvent.change(screen.getByLabelText("Search"), { target: { value: "scope" } });
    await waitFor(() => expect(url()).toBe("?search=scope"));
    act(() => fireEvent.click(screen.getByText("menu link")));
    expect(screen.getByLabelText("Search")).toHaveValue("");
    await new Promise((resolve) => setTimeout(resolve, 400));
    expect(url()).toBe("");
  });

  it("steps back once, then to the first page, when a page does not exist", () => {
    show("/?page=40", new ApiError(404, "Invalid page."));
    expect(screen.getByText("page 1")).toBeInTheDocument();
    expect(url()).toBe("");
  });
});
