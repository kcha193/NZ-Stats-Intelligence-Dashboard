import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "@/api/client";
import { QueryBoundary } from "./QueryBoundary";

const base = { data: undefined, error: null, isLoading: false, isError: false, refetch: vi.fn() };

describe("QueryBoundary", () => {
  it("shows a loading skeleton", () => {
    render(<QueryBoundary query={{ ...base, isLoading: true }}>{() => <p>data</p>}</QueryBoundary>);
    expect(screen.getByRole("status", { name: /loading/i })).toBeInTheDocument();
  });

  it("shows the error and a working retry", async () => {
    const refetch = vi.fn();
    render(
      <QueryBoundary
        query={{ ...base, isError: true, error: new ApiError(500, "boom"), refetch }}
      >
        {() => <p>data</p>}
      </QueryBoundary>,
    );
    expect(screen.getByRole("alert")).toHaveTextContent(/boom/);
    await userEvent.click(screen.getByRole("button", { name: /try again/i }));
    expect(refetch).toHaveBeenCalledOnce();
  });

  it("shows the empty explanation when there is nothing to show", () => {
    render(
      <QueryBoundary
        query={{ ...base, data: [] }}
        isEmpty={(d: unknown[]) => d.length === 0}
        empty={<p>Nothing ingested yet</p>}
      >
        {() => <p>data</p>}
      </QueryBoundary>,
    );
    expect(screen.getByText("Nothing ingested yet")).toBeInTheDocument();
  });

  it("renders children with the data", () => {
    render(
      <QueryBoundary query={{ ...base, data: { n: 3 } }}>{(d: { n: number }) => <p>n={d.n}</p>}</QueryBoundary>,
    );
    expect(screen.getByText("n=3")).toBeInTheDocument();
  });

  // Two files of one page may come from two deploys, and a list may not hold the item asked for: only a page that asks keeps old data.
  it("shows the error of a failed refetch, and keeps what was loaded only where the page asks for it", () => {
    const query = { ...base, data: { n: 3 }, isError: true, error: new ApiError(500, "boom") };
    const { rerender } = render(<QueryBoundary query={query}>{(d: { n: number }) => <p>n={d.n}</p>}</QueryBoundary>);
    expect(screen.getByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("n=3")).not.toBeInTheDocument();
    rerender(<QueryBoundary query={query} keepLoaded>{(d: { n: number }) => <p>n={d.n}</p>}</QueryBoundary>);
    expect(screen.getByText("n=3")).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("could not be updated just now");
  });

  it("does not build the page again when a refetch fails, so what the reader typed and focused stays", () => {
    const child = () => <input aria-label="date" />;
    const { rerender } = render(<QueryBoundary query={{ ...base, data: 1 }} keepLoaded>{child}</QueryBoundary>);
    const field = screen.getByLabelText("date");
    field.focus();
    rerender(<QueryBoundary query={{ ...base, data: 1, isError: true }} keepLoaded>{child}</QueryBoundary>);
    expect(screen.getByLabelText("date")).toBe(field);
    expect(field).toHaveFocus();
  });
});
