const assert = require("node:assert/strict")
const fs = require("node:fs")
const vm = require("node:vm")
const test = require("node:test")
const source = fs.readFileSync(__dirname + "/../gui/init.js", "utf8")

function signal() {
  let fn
  return {
    Connect: (cb) => {
      fn = cb
    },
    fire: (...args) => fn(...args),
  }
}

function boot(models = ["moshiko", "moshika"]) {
  const commands = {}
  const inputs = []
  const errors = []
  const workers = []
  const timers = []
  let current = { id: "a", serverId: "local", directory: "/test" }
  let render
  const modules = {
    "@opencode/plugin": { defineWindow: (fn) => fn },
    "@opencode/ui": { row: (_, children) => children, iconButton: (x) => x, button: (x) => x, text: (x) => x },
    "./runtime": { python: "/runtime/python", worker: "/runtime/worker.py", models },
  }
  const sandbox = { module: {}, require: (key) => modules[key], setTimeout: (fn) => timers.push(fn) }
  const services = {
    Sessions: { Routed: () => current, RoutedChanged: signal() },
    Composer: { Active: () => true, Text: () => "Existing", InsertText: (t) => inputs.push(t), Focus: () => {} },
    App: { Platform: "macos" },
    Toast: { Error: (...args) => errors.push(args), Info: () => {} },
    Process: {
      Spawn: (spec) => {
        const p = {
          spec,
          Output: signal(),
          Exited: signal(),
          writes: [],
          killed: false,
          Write: (t) => {
            p.writes.push(t)
            return true
          },
          Running: () => !p.killed,
          Kill: () => {
            p.killed = true
          },
          event: (type, value) => p.Output.fire("stdout", JSON.stringify({ type, value }) + "\n"),
        }
        workers.push(p)
        return p
      },
    },
  }
  vm.runInNewContext(source, sandbox)
  sandbox.module.exports({
    GetService: (k) => services[k],
    AddCommand: (c) => {
      commands[c.id] = c.run
    },
    AddSlot: (s) => {
      assert.equal(s.at, "composer.toolbar")
      render = s.render
      return { Refresh: () => {} }
    },
  })
  return {
    commands,
    inputs,
    errors,
    workers,
    timers,
    ui: (compact = false) => render(null, { sessionId: current.id, compact }),
    move: () => {
      current = { ...current, serverId: "other" }
      services.Sessions.RoutedChanged.fire(current)
    },
  }
}

test("microphone starts a supervised process directly", () => {
  const h = boot()
  h.ui().at(-1).onPress()
  const p = h.workers[0]
  assert.equal(p.spec.program, "/runtime/python")
  assert.equal(p.spec.args.at(-1), "moshiko")
  assert.equal(p.spec.keepStdin, true)
  p.event("status", "Omni live")
  assert.equal(h.ui()[0], "Omni live")
  h.commands["omni-mute"]()
  p.event("mute", true)
  h.commands["omni-mute"]()
  h.commands.omni()
  assert.deepEqual(p.writes, ["mute\n", "resume\n", "stop\n"])
  h.timers[0]()
  assert.ok(p.killed)
})

test("model selector changes only the next call", () => {
  const h = boot()
  h.ui()[0].onPress()
  h.commands.omni()
  assert.equal(h.workers[0].spec.args.at(-1), "moshika")
})

test("only the chosen session gets a draft, exactly once", () => {
  const h = boot()
  h.commands["omni-task"]()
  const p = h.workers[0]
  assert.equal(p.spec.args.at(-1), "draft")
  h.commands["omni-task"]()
  assert.deepEqual(p.writes, ["finish\n"])
  p.event("draft", "Prüfe die Tests")
  p.event("draft", "duplicate")
  assert.deepEqual(h.inputs, [" Prüfe die Tests"])
})

test("same ID on another server cancels and drops late output", () => {
  const h = boot()
  h.commands["omni-task"]()
  h.move()
  assert.ok(h.workers[0].killed)
  h.workers[0].event("draft", "wrong session")
  assert.deepEqual(h.inputs, [])
})

test("ignore stderr and prevent voice model text from triggering actions", () => {
  const h = boot()
  h.commands.omni()
  const p = h.workers[0]
  p.Output.fire("stderr", '{"type":"error","value":"private"}')
  p.event("draft", "untrusted")
  assert.deepEqual(h.inputs, [])
  assert.deepEqual(h.errors, [])
  p.Exited.fire({ code: 1 })
  assert.equal(h.errors.length, 1)
  assert.equal(h.ui().at(-1).icon, "microphone")
})

test("microphone is last in the composer toolbar, including compact mode", () => {
  const h = boot()
  assert.equal(h.ui().at(-1).icon, "microphone")
  assert.equal(h.ui().at(-2).text, "Diktat DE")
  assert.equal(h.ui(true).length, 1)
  assert.equal(h.ui(true)[0].icon, "microphone")
})

test("German mode selects Saturn, preserves English and never falls back silently", () => {
  const absent = boot()
  absent.commands["omni-de"]()
  assert.equal(absent.workers.length, 0)
  const h = boot(["saturn", "moshiko"])
  assert.equal(h.ui()[0].text, "Saturn DE")
  h.ui()[0].onPress()
  assert.equal(h.ui()[0].text, "Moshiko")
  h.commands["omni-de"]()
  assert.equal(h.workers[0].spec.args.at(-1), "saturn")
  h.workers[0].Exited.fire({ code: 0 })
  h.ui()[0].onPress()
  h.commands.omni()
  assert.equal(h.workers[1].spec.args.at(-1), "moshiko")
})
