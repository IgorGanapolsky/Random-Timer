"""Automated tests for marketing/site/home.js browser demo timer."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess

import pytest

HOME_JS = Path(__file__).resolve().parents[2] / "marketing" / "site" / "home.js"


@pytest.mark.skipif(shutil.which("node") is None, reason="node is required to execute home.js")
def test_browser_demo_timer_lifecycle() -> None:
    harness = r"""
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const src = fs.readFileSync(process.argv[1], "utf8");

function makeHarness(randomValue) {
  let listeners = {};
  const els = {
    demo: { addEventListener: (ev, fn) => { listeners[ev] = fn; } },
    min: { value: "2", disabled: false },
    max: { value: "5", disabled: false },
    go: { textContent: "Start" },
    status: { textContent: "" },
  };
  let nextId = 1;
  const timers = new Map();
  let cleared = [];
  let audioStarts = 0;

  class FakeAudioContext {
    constructor() { this.currentTime = 0; this.destination = {}; this.resumed = false; }
    resume() { this.resumed = true; }
    createOscillator() {
      return {
        type: "",
        frequency: { value: 0 },
        connect(target) { return target; },
        start() { audioStarts += 1; },
        stop() {},
      };
    }
    createGain() {
      return { gain: { value: 0 }, connect(target) { return target; } };
    }
  }

  const sandbox = {
    document: { getElementById: (id) => els[id] },
    window: { AudioContext: FakeAudioContext },
    Math: Object.assign(Object.create(Math), { random: () => randomValue }),
    setTimeout: (fn, delay) => {
      const id = nextId++;
      timers.set(id, { fn, delay });
      return id;
    },
    clearTimeout: (id) => {
      cleared.push(id);
      timers.delete(id);
    },
  };
  vm.runInNewContext(src, sandbox);

  function submit() {
    let prevented = false;
    listeners.submit({ preventDefault: () => { prevented = true; } });
    assert.strictEqual(prevented, true);
  }
  return { els, timers, cleared, submit, getAudioStarts: () => audioStarts };
}

// 1. Reversed bounds rejected without scheduling
{
  const h = makeHarness(0.5);
  h.els.min.value = "10";
  h.els.max.value = "3";
  h.submit();
  assert.strictEqual(h.timers.size, 0);
  assert.strictEqual(h.els.min.disabled, false);
  assert.strictEqual(h.els.go.textContent, "Start");
  assert.match(h.els.status.textContent, /at least the shortest/i);
}

// 2. Start -> Stop cancels pending timer and restores controls
{
  const h = makeHarness(0.5);
  h.els.min.value = "2";
  h.els.max.value = "6";
  h.submit();
  assert.strictEqual(h.timers.size, 1);
  const [[id, entry]] = Array.from(h.timers.entries());
  assert.strictEqual(entry.delay, 4000);
  assert.strictEqual(h.els.min.disabled, true);
  assert.strictEqual(h.els.max.disabled, true);
  assert.strictEqual(h.els.go.textContent, "Stop");

  h.submit();
  assert.ok(h.cleared.includes(id));
  assert.strictEqual(h.timers.size, 0);
  assert.strictEqual(h.els.min.disabled, false);
  assert.strictEqual(h.els.max.disabled, false);
  assert.strictEqual(h.els.go.textContent, "Start");
  assert.strictEqual(h.els.status.textContent, "Stopped.");
}

// 3. Equal bounds -> Expiry fires beep & restores controls -> Restart works cleanly
{
  const h = makeHarness(0.9);
  h.els.min.value = "3";
  h.els.max.value = "3";
  h.submit();
  const [[, entry]] = Array.from(h.timers.entries());
  assert.strictEqual(entry.delay, 3000);
  entry.fn();
  assert.strictEqual(h.getAudioStarts(), 4);
  assert.strictEqual(h.els.status.textContent, "Go!");
  assert.strictEqual(h.els.min.disabled, false);
  assert.strictEqual(h.els.max.disabled, false);
  assert.strictEqual(h.els.go.textContent, "Start");

  // Restart
  h.els.min.value = "1";
  h.els.max.value = "5";
  h.submit();
  assert.strictEqual(h.timers.size, 1);
  assert.strictEqual(h.els.go.textContent, "Stop");
}

console.log(JSON.stringify({ ok: true }));
"""
    proc = subprocess.run(
        ["node", "-e", harness, str(HOME_JS)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert proc.returncode == 0, f"node failed: {proc.stderr}"
    assert json.loads(proc.stdout.strip()) == {"ok": True}
