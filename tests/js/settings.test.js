import { describe, expect, it } from "vitest";

import utils from "../../app/web/static/utils.js";
import settings from "../../app/web/static/views/settings.js";

globalThis.ABUtils = utils;

describe("preferencePayload", () => {
  it("keeps valid themes and pairs contrast with the high-contrast flag", () => {
    expect(settings.preferencePayload("theme", "dark")).toEqual({ theme: "dark" });
    expect(settings.preferencePayload("theme", "light")).toEqual({ theme: "light" });
    expect(settings.preferencePayload("theme", "system")).toEqual({ theme: "system" });
    expect(settings.preferencePayload("theme", "contrast")).toEqual({
      theme: "contrast",
      high_contrast: true,
    });
  });

  it("refuses values the backend would silently coerce instead of sending junk", () => {
    expect(settings.preferencePayload("theme", "neon")).toBeNull();
    expect(settings.preferencePayload("theme", undefined)).toBeNull();
    expect(settings.preferencePayload("unknown_field", 1)).toBeNull();
    expect(settings.preferencePayload("", "")).toBeNull();
  });

  it("coerces toggles to real booleans", () => {
    expect(settings.preferencePayload("notifications", true)).toEqual({ notifications: true });
    expect(settings.preferencePayload("notifications", 0)).toEqual({ notifications: false });
    expect(settings.preferencePayload("email_notifications", "yes")).toEqual({
      email_notifications: true,
    });
    expect(settings.preferencePayload("high_contrast", "")).toEqual({ high_contrast: false });
  });
});

describe("roleLabel", () => {
  const activeAdmin = {
    authenticated: true,
    workspace: { workspace_id: "ws_1" },
    workspaces: [{ workspace_id: "ws_1", name: "One", role: "admin" }],
  };

  it("maps membership roles from the active workspace", () => {
    expect(settings.roleLabel(activeAdmin)).toBe("Administrator");
    expect(
      settings.roleLabel({ ...activeAdmin, workspaces: [{ workspace_id: "ws_1", role: "viewer" }] })
    ).toBe("Viewer");
    expect(
      settings.roleLabel({ ...activeAdmin, workspaces: [{ workspace_id: "ws_1", role: "member" }] })
    ).toBe("Member");
  });

  it("is honest for guests and accounts without a role in the active workspace", () => {
    expect(settings.roleLabel(null)).toBe("Guest");
    expect(settings.roleLabel({ authenticated: false })).toBe("Guest");
    expect(
      settings.roleLabel({ authenticated: true, workspace: { workspace_id: "ws_1" }, workspaces: [] })
    ).toBe("No role in this workspace");
    // Signed in, but the active workspace is not one of their memberships —
    // exactly the state the server treats as a viewer.
    expect(
      settings.roleLabel({
        ...activeAdmin,
        workspaces: [{ workspace_id: "ws_other", role: "admin" }],
      })
    ).toBe("No role in this workspace");
  });
});

describe("providerOptionIds", () => {
  it("extracts unique provider ids from the status payload", () => {
    const payload = {
      providers: [{ provider_id: "nvidia" }, { provider_id: "nvidia" }, { provider_id: "open-meteo" }],
    };
    expect(settings.providerOptionIds(payload)).toEqual(["nvidia", "open-meteo"]);
  });

  it("never throws on unexpected payloads", () => {
    expect(settings.providerOptionIds(undefined)).toEqual([]);
    expect(settings.providerOptionIds(null)).toEqual([]);
    expect(settings.providerOptionIds({ providers: null })).toEqual([]);
    expect(settings.providerOptionIds({ providers: [{}, { provider_id: 7 }] })).toEqual(["7"]);
  });
});
