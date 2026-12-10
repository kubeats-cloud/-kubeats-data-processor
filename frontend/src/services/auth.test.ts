/**
 * The bearer token: stored per browser, attached to every request, and
 * absent entirely when nothing is configured.
 *
 * The last property is the one that matters most: the product default is a
 * local install with `KU_AUTH_ENABLED=false`, and that must need no token and
 * send no header.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  authHeaders,
  canPersist,
  clearToken,
  getToken,
  hasToken,
  onTokenChange,
  setToken,
} from "./auth";

const KEY = "ku-beats.api-token";

beforeEach(() => {
  window.localStorage.clear();
});

afterEach(() => {
  vi.restoreAllMocks();
  window.localStorage.clear();
});

describe("token storage", () => {
  it("has no token by default", () => {
    expect(getToken()).toBe("");
    expect(hasToken()).toBe(false);
  });

  it("sends NO Authorization header when nothing is configured", () => {
    expect(authHeaders()).toEqual({});
  });

  it("stores and returns a token", () => {
    setToken("s3cret-value");
    expect(getToken()).toBe("s3cret-value");
    expect(hasToken()).toBe(true);
    expect(window.localStorage.getItem(KEY)).toBe("s3cret-value");
  });

  it("sends the bearer header once a token is stored", () => {
    setToken("s3cret-value");
    expect(authHeaders()).toEqual({ Authorization: "Bearer s3cret-value" });
  });

  it("trims surrounding whitespace, which a paste usually brings", () => {
    setToken("  padded-token \n");
    expect(getToken()).toBe("padded-token");
    expect(authHeaders()).toEqual({ Authorization: "Bearer padded-token" });
  });

  it("clears the token", () => {
    setToken("s3cret-value");
    clearToken();
    expect(getToken()).toBe("");
    expect(hasToken()).toBe(false);
    expect(window.localStorage.getItem(KEY)).toBeNull();
  });

  it("treats an empty value as a clear rather than an empty token", () => {
    setToken("s3cret-value");
    setToken("   ");
    expect(hasToken()).toBe(false);
    expect(authHeaders()).toEqual({});
  });

  it("survives a reload, which is the point of storing it", () => {
    setToken("s3cret-value");
    // a fresh read, as a reloaded module would do
    expect(window.localStorage.getItem(KEY)).toBe("s3cret-value");
    expect(getToken()).toBe("s3cret-value");
  });
});

describe("a browser that blocks site data", () => {
  // Spied on the PROTOTYPE, not on window.localStorage: jsdom's Storage
  // methods live there, so an instance spy is simply never consulted and the
  // test would pass against an unguarded implementation.
  const refuse = (method: "getItem" | "setItem") =>
    vi.spyOn(Storage.prototype, method).mockImplementation(() => {
      throw new DOMException("denied", "SecurityError");
    });

  it("reads as no token rather than throwing", () => {
    refuse("getItem");
    expect(getToken()).toBe("");
    expect(authHeaders()).toEqual({});
  });

  it("does not throw when a write is refused", () => {
    refuse("setItem");
    expect(() => setToken("s3cret-value")).not.toThrow();
  });

  it("reports that it cannot persist, so the UI can say so", () => {
    expect(canPersist()).toBe(true);
    refuse("setItem");
    expect(canPersist()).toBe(false);
  });
});

describe("change notification", () => {
  it("tells subscribers the new value", () => {
    const seen: string[] = [];
    const stop = onTokenChange((token) => seen.push(token));

    setToken("one");
    setToken("two");
    clearToken();

    expect(seen).toEqual(["one", "two", ""]);
    stop();
    setToken("three");
    expect(seen).toEqual(["one", "two", ""]);
  });
});
