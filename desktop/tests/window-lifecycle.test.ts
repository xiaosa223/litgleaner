import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { test } from "node:test";

import { decodePngRgba } from "../scripts/icons.mjs";
import {
  createWindowLifecycle,
  shouldHideOnWindowClose,
  shouldQuitOnAllWindowsClosed,
  shouldRestoreOnTrayClick,
  tintTemplatePng,
  trayIconChoice,
} from "../src/window-lifecycle.ts";

test("win32 hides window to tray on close and keeps backend alive when tray is available", () => {
  assert.equal(shouldHideOnWindowClose({ platform: "win32", quitting: false, hasTray: true }), true);
  assert.equal(shouldQuitOnAllWindowsClosed({ platform: "win32", quitting: false, hasTray: true }), false);
  assert.equal(shouldRestoreOnTrayClick("win32"), true);
});

test("win32 closes and quits cleanly when quitting or when tray is unavailable", () => {
  assert.equal(shouldHideOnWindowClose({ platform: "win32", quitting: true, hasTray: true }), false);
  assert.equal(shouldQuitOnAllWindowsClosed({ platform: "win32", quitting: true, hasTray: true }), true);
  assert.equal(shouldHideOnWindowClose({ platform: "win32", quitting: false, hasTray: false }), false);
  assert.equal(shouldQuitOnAllWindowsClosed({ platform: "win32", quitting: false, hasTray: false }), true);
});

test("darwin hides window on close regardless of tray and keeps macOS menu behavior on tray click", () => {
  assert.equal(shouldHideOnWindowClose({ platform: "darwin", quitting: false, hasTray: true }), true);
  assert.equal(shouldHideOnWindowClose({ platform: "darwin", quitting: false, hasTray: false }), true);
  assert.equal(shouldQuitOnAllWindowsClosed({ platform: "darwin", quitting: false, hasTray: true }), false);
  assert.equal(shouldRestoreOnTrayClick("darwin"), false);
  assert.equal(shouldHideOnWindowClose({ platform: "darwin", quitting: true, hasTray: true }), false);
  assert.equal(shouldQuitOnAllWindowsClosed({ platform: "darwin", quitting: true, hasTray: true }), true);
});

test("trayIconChoice picks template on darwin and theme-contrasting tinted PNG on win32", () => {
  assert.deepEqual(trayIconChoice("darwin", true), {
    asset: "trayTemplate.png",
    template: true,
    tintRgb: null,
  });
  assert.deepEqual(trayIconChoice("win32", true), {
    asset: "trayTemplate@2x.png",
    template: false,
    tintRgb: [245, 245, 247],
  });
  assert.deepEqual(trayIconChoice("win32", false), {
    asset: "trayTemplate@2x.png",
    template: false,
    tintRgb: [29, 29, 31],
  });
});

test("tintTemplatePng converts grayscale+alpha trayTemplate@2x.png to tinted RGBA while preserving alpha", () => {
  const src = readFileSync(join(import.meta.dirname, "..", "assets", "trayTemplate@2x.png"));
  const out = tintTemplatePng(src, [245, 245, 247]);
  const decoded = decodePngRgba(out);
  assert.equal(decoded.width, 36);
  assert.equal(decoded.height, 36);

  let opaqueCount = 0;
  let transparentCount = 0;
  for (let i = 0; i < decoded.rgba.length; i += 4) {
    const r = decoded.rgba[i];
    const g = decoded.rgba[i + 1];
    const b = decoded.rgba[i + 2];
    const a = decoded.rgba[i + 3];
    if (a === 0) {
      transparentCount += 1;
      assert.deepEqual([r, g, b], [0, 0, 0]);
    } else {
      opaqueCount += 1;
      assert.deepEqual([r, g, b], [245, 245, 247]);
    }
  }
  assert.ok(opaqueCount > 0, "tinted tray icon must contain visible pixels");
  assert.ok(transparentCount > 0, "tinted tray icon must preserve transparent background");
});

for (const platform of ["win32", "darwin"] as const) {
  test(`simulated ${platform} window close hides to tray, tray restores, and explicit quit stops service once`, async () => {
    let windowHidden = false;
    let windowShown = 0;
    let serviceStopped = 0;
    let trayDestroyed = 0;
    let appQuits = 0;
    let hasTray = true;
    let hasService = true;

    const lifecycle = createWindowLifecycle({
      platform,
      hasTray: () => hasTray,
      hasService: () => hasService,
      onShowWindow: () => {
        windowHidden = false;
        windowShown += 1;
      },
      stopService: async () => {
        serviceStopped += 1;
        hasService = false;
      },
      destroyTray: () => {
        trayDestroyed += 1;
        hasTray = false;
      },
      quitApp: () => {
        appQuits += 1;
      },
    });

    const closeEvent = {
      prevented: false,
      preventDefault() {
        this.prevented = true;
      },
    };
    const hideableWindow = {
      hide() {
        windowHidden = true;
      },
    };

    lifecycle.onWindowClose(closeEvent, hideableWindow);
    assert.equal(closeEvent.prevented, true);
    assert.equal(windowHidden, true);
    assert.equal(serviceStopped, 0);
    assert.equal(appQuits, 0);

    lifecycle.onWindowAllClosed();
    assert.equal(appQuits, 0);

    if (platform === "win32") {
      lifecycle.onTrayClick();
      assert.equal(windowShown, 1);
      assert.equal(windowHidden, false);
    }

    const beforeQuit = {
      prevented: false,
      preventDefault() {
        this.prevented = true;
      },
    };
    const stopPromise = lifecycle.onBeforeQuit(beforeQuit);
    assert.equal(beforeQuit.prevented, true);
    await stopPromise;
    assert.equal(serviceStopped, 1);
    assert.equal(trayDestroyed, 1);
    assert.equal(appQuits, 1);

    const quitClose = {
      prevented: false,
      preventDefault() {
        this.prevented = true;
      },
    };
    lifecycle.onWindowClose(quitClose, hideableWindow);
    assert.equal(quitClose.prevented, false);
  });
}

test("main.ts delegates window close and tray click lifecycle to window-lifecycle.ts", () => {
  const source = readFileSync(join(import.meta.dirname, "..", "src", "main.ts"), "utf-8");
  assert.match(source, /from "\.\/window-lifecycle\.ts"/);
  assert.match(source, /shouldHideOnWindowClose/);
  assert.match(source, /shouldQuitOnAllWindowsClosed/);
  assert.match(source, /shouldRestoreOnTrayClick/);
  assert.doesNotMatch(source, /if\s*\(\s*!quitting\s*&&\s*process\.platform\s*===\s*"darwin"\s*\)/);
  assert.doesNotMatch(source, /window-all-closed[\s\S]{0,120}process\.platform\s*!==\s*"darwin"/);
});
