import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import ReviewDialog from "./ReviewDialog";

const proposal = { proposal_id: "p1", amount: 1500, fee: 0, total_debit: 1500, purpose: "Laptop goal", source: "main pocket", destination: "savings pocket", source_balance: 5000, sufficient_funds: true, notice: "Nothing happens until you confirm." };

describe("ReviewDialog", () => {
  it("shows amount, source, destination and a simulated label", () => {
    render(<ReviewDialog proposal={proposal} onConfirm={() => {}} onCancel={() => {}} />);
    expect(screen.getByText("Simulated action")).toBeInTheDocument();
    expect(screen.getAllByText("₹1,500").length).toBeGreaterThan(0);
    expect(screen.getByText("main pocket")).toBeInTheDocument();
    expect(screen.getByText("savings pocket")).toBeInTheDocument();
  });
  it("cannot be confirmed until the user acknowledges it is simulated", async () => {
    const onConfirm = vi.fn();
    render(<ReviewDialog proposal={proposal} onConfirm={onConfirm} onCancel={() => {}} />);
    const btn = screen.getByRole("button", { name: /confirm simulated action/i });
    expect(btn).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox"));
    expect(btn).toBeEnabled();
    await userEvent.click(btn);
    expect(onConfirm).toHaveBeenCalledTimes(1);
  });
  it("blocks confirmation when funds are insufficient", async () => {
    render(<ReviewDialog proposal={{ ...proposal, sufficient_funds: false }} onConfirm={() => {}} onCancel={() => {}} />);
    await userEvent.click(screen.getByRole("checkbox"));
    expect(screen.getByRole("button", { name: /confirm simulated action/i })).toBeDisabled();
    expect(screen.getByRole("alert")).toHaveTextContent(/cannot confirm/i);
  });
  it("shows a failed result with its reason and never claims real money moved", () => {
    render(<ReviewDialog proposal={proposal} result={{ status: "failed", failure_reason: "Simulated failure", amount: 1500 }} onConfirm={() => {}} onCancel={() => {}} />);
    expect(screen.getByText("Simulated failure")).toBeInTheDocument();
    expect(screen.getByText(/no real money moved/i)).toBeInTheDocument();
  });
});
