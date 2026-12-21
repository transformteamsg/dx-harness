/**
 * The open browser session that rendered-check.py's self-test runs the real
 * driver against, with `node --require page-stub.cjs axe-driver.mjs`.
 *
 * It replaces the three modules the driver requires, so the self-test needs no
 * browser and no install. Its page runs the driver's in-page scripts against a
 * small fake `window` and `document`. When the process exits, it writes to
 * DX_STUB_LOG every call the driver made, in order, and the session's state
 * before and after the run.
 *
 * DX_STUB_SCENARIO is a JSON object:
 *   minWidth     the narrowest viewport the browser applies, as a real window has
 *   failAnalyze  make axe throw, to drive the failure path
 */
"use strict";

const fs = require("node:fs");
const Module = require("node:module");

const scenario = JSON.parse(process.env.DX_STUB_SCENARIO || "{}");
const log = [];
const record = (...entry) => log.push(entry);

// The session as the capture step left it: scrolled, in a dark theme, at its
// own size. A correct restore puts back every value.
const state = {
  url: "http://localhost:3000/standards",
  scrollX: 0,
  scrollY: 250,
  innerWidth: 1024,
  innerHeight: 700,
  scrollHeight: 2400,
  classes: new Set(["dark"]),
  attrs: new Map([["data-theme", "dark"]]),
  media: { colorScheme: null, reducedMotion: null },
};

const documentElement = {
  get scrollHeight() {
    return state.scrollHeight;
  },
  classList: {
    contains: (name) => state.classes.has(name),
    add: (name) => state.classes.add(name),
    remove: (name) => state.classes.delete(name),
  },
  getAttribute: (name) => (state.attrs.has(name) ? state.attrs.get(name) : null),
  hasAttribute: (name) => state.attrs.has(name),
  setAttribute: (name, value) => state.attrs.set(name, String(value)),
  removeAttribute: (name) => state.attrs.delete(name),
};

const fakeDocument = {
  documentElement,
  styleSheets: [],
  querySelectorAll: () => [],
  querySelector: () => null,
};

const matchMedia = (query) => ({
  matches: query.includes("prefers-color-scheme: dark")
    ? state.media.colorScheme === "dark"
    : query.includes("prefers-reduced-motion: reduce") && state.media.reducedMotion === "reduce",
});

const fakeWindow = {
  get scrollX() {
    return state.scrollX;
  },
  get scrollY() {
    return state.scrollY;
  },
  get innerWidth() {
    return state.innerWidth;
  },
  get innerHeight() {
    return state.innerHeight;
  },
  matchMedia,
  scrollTo(x, y) {
    state.scrollX = x;
    state.scrollY = y;
    record("scrollTo", x, y);
  },
};

const getComputedStyle = () => ({ display: "block", visibility: "visible" });

/** A call to a method the stub does not offer, such as `launch` or `click`. */
function logged(name, impl) {
  return new Proxy(impl, {
    get(target, prop) {
      if (typeof prop === "symbol" || prop === "then" || prop in target) return target[prop];
      return () => {
        record("unexpected", `${name}.${prop}`);
        return Promise.resolve();
      };
    },
  });
}

const page = logged("page", {
  url: () => state.url,
  async goto(url) {
    record("goto", url);
    state.url = url;
  },
  async waitForLoadState() {},
  async setViewportSize({ width, height }) {
    record("setViewportSize", width, height);
    state.innerWidth = Math.max(width, scenario.minWidth || 0);
    state.innerHeight = height;
  },
  async emulateMedia(options) {
    record("emulateMedia", options);
    for (const key of ["colorScheme", "reducedMotion"]) {
      if (key in options) state.media[key] = options[key];
    }
  },
  async evaluate(expression) {
    const run = new Function(
      "window",
      "document",
      "matchMedia",
      "getComputedStyle",
      `return (${expression});`,
    );
    const value = run(fakeWindow, fakeDocument, matchMedia, getComputedStyle);
    // Playwright calls a string expression that evaluates to a function.
    return typeof value === "function" ? value() : value;
  },
});

const context = logged("context", { pages: () => [page] });

const browser = logged("browser", {
  contexts: () => [context],
  async close() {
    record("close");
  },
});

const chromium = logged("chromium", {
  async connectOverCDP(url) {
    record("connectOverCDP", url);
    return browser;
  },
});

class AxeBuilder {
  constructor(options) {
    record("AxeBuilder", options.page === page);
  }

  options() {
    return this;
  }

  async analyze() {
    record("analyze");
    if (scenario.failAnalyze) throw new Error("axe failed in the stub");
    return { violations: [], incomplete: [], passes: [], inapplicable: [], testEngine: { version: "stub" } };
  }
}

const stubs = {
  "playwright-core": { chromium },
  "@axe-core/playwright": { default: AxeBuilder },
  "axe-core": { version: "stub", getRules: () => [{ ruleId: "aria-allowed-attr" }] },
};

const load = Module._load;
Module._load = function (request, ...rest) {
  if (!request.startsWith("node:")) record("require", request);
  if (Object.hasOwn(stubs, request)) return stubs[request];
  return load.call(this, request, ...rest);
};

const write = process.stdout.write.bind(process.stdout);
process.stdout.write = (chunk, ...rest) => {
  record("stdout");
  return write(chunk, ...rest);
};

function snapshot() {
  return {
    url: state.url,
    scrollX: state.scrollX,
    scrollY: state.scrollY,
    innerWidth: state.innerWidth,
    innerHeight: state.innerHeight,
    scrollHeight: state.scrollHeight,
    classes: [...state.classes].sort(),
    attrs: Object.fromEntries(state.attrs),
    media: { ...state.media },
  };
}

const before = snapshot();
process.on("exit", () => {
  fs.writeFileSync(process.env.DX_STUB_LOG, JSON.stringify({ log, before, after: snapshot() }));
});
