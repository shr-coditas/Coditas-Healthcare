import { renderHook } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { usePolling } from "./usePolling";

describe("usePolling (M2-AC8)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("calls the callback every interval while enabled", () => {
    const cb = vi.fn();
    renderHook(() => usePolling(cb, 2000, true));
    expect(cb).not.toHaveBeenCalled();
    vi.advanceTimersByTime(2000);
    expect(cb).toHaveBeenCalledTimes(1);
    vi.advanceTimersByTime(4000);
    expect(cb).toHaveBeenCalledTimes(3);
  });

  it("does nothing while disabled", () => {
    const cb = vi.fn();
    renderHook(() => usePolling(cb, 2000, false));
    vi.advanceTimersByTime(20000);
    expect(cb).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("starts when enabled turns true and stops when it turns false", () => {
    const cb = vi.fn();
    const { rerender } = renderHook(({ on }) => usePolling(cb, 2000, on), { initialProps: { on: false } });
    vi.advanceTimersByTime(4000);
    expect(cb).not.toHaveBeenCalled();
    rerender({ on: true });
    vi.advanceTimersByTime(2000);
    expect(cb).toHaveBeenCalledTimes(1);
    rerender({ on: false });
    expect(vi.getTimerCount()).toBe(0);
    vi.advanceTimersByTime(10000);
    expect(cb).toHaveBeenCalledTimes(1);
  });

  it("clears the timer on unmount", () => {
    const cb = vi.fn();
    const { unmount } = renderHook(() => usePolling(cb, 2000, true));
    expect(vi.getTimerCount()).toBe(1);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
    vi.advanceTimersByTime(10000);
    expect(cb).not.toHaveBeenCalled();
  });

  it("always calls the latest callback without restarting the timer", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(({ cb }) => usePolling(cb, 2000, true), { initialProps: { cb: first } });
    vi.advanceTimersByTime(1000);
    rerender({ cb: second });
    vi.advanceTimersByTime(1000); // the original schedule is kept: fires 2000 ms after the start
    expect(first).not.toHaveBeenCalled();
    expect(second).toHaveBeenCalledTimes(1);
  });
});
