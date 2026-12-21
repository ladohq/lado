// Tests for the OpenCode-family plugin (src/lado/providers/opencode_plugin.js), which Kilo CLI
// and OpenCode run with the same API (Kilo 7.8.3, OpenCode 1.18.34).
// Run: node --test tests/js/*.test.mjs
import assert from "node:assert/strict"
import { existsSync, mkdtempSync, readFileSync, rmSync } from "node:fs"
import { tmpdir } from "node:os"
import { dirname, join } from "node:path"
import { afterEach, beforeEach, test } from "node:test"
import { fileURLToPath } from "node:url"

import { LadoPlugin } from "../../src/lado/providers/opencode_plugin.js"

const RECORDER = fileURLToPath(new URL("record_hook.mjs", import.meta.url))
let log

beforeEach(() => {
  log = join(mkdtempSync(join(tmpdir(), "lado-plugin-")), "hooks.jsonl")
})

afterEach(() => {
  rmSync(dirname(log), { recursive: true, force: true })
})

// A hook argv that records its call; `reply` is what the hook prints.
function hook(event, reply) {
  return [process.execPath, RECORDER, log, event, ...(reply ? [reply] : [])]
}

// The recorder makes its file before it writes the line: only lines that end are read.
function calls() {
  if (!existsSync(log)) return []
  const text = readFileSync(log, "utf8")
  const done = text.slice(0, text.lastIndexOf("\n") + 1)
  return done.split("\n").filter((line) => line).map((line) => JSON.parse(line))
}

// A fake client of the CLI that records the prompts the plugin sends.
function fakeClient() {
  const prompts = []
  const aborts = []
  return {
    prompts,
    aborts,
    session: {
      promptAsync: async (request) => prompts.push(request),
      abort: async (request) => aborts.push(request),
    },
  }
}

async function load(hooks, client = fakeClient()) {
  const plugin = await LadoPlugin({ client, directory: "/repo" }, { hooks })
  return { plugin, client }
}

test("init reports nothing: the TUI plugin says when the agent is ready", async () => {
  await load({ "plugin.init": hook("plugin.init") })
  assert.deepEqual(calls(), [])
})

test("a live server plugin says the TUI was silent when its wait is over", async () => {
  const client = fakeClient()
  const hooks = { "tui.silent": hook("tui.silent") }
  await LadoPlugin({ client, directory: "/repo" }, { hooks, tuiWait: 10 })
  for (let n = 0; n < 200 && calls().length === 0; n++) {
    await new Promise((resolve) => setTimeout(resolve, 10))
  }
  assert.deepEqual(calls(), [{ event: "tui.silent", payload: {} }])
})

test("a plugin disposed of in its wait says nothing of the TUI", async () => {
  const hooks = { "tui.silent": hook("tui.silent") }
  const plugin = await LadoPlugin({ client: fakeClient(), directory: "/repo" }, { hooks, tuiWait: 50 })
  await plugin.dispose()
  await new Promise((resolve) => setTimeout(resolve, 300))
  assert.deepEqual(calls(), [])
})

test("chat.message passes the prompt without synthetic parts", async () => {
  const { plugin } = await load({ "chat.message": hook("chat.message") })
  await plugin["chat.message"](
    { sessionID: "s1" },
    {
      parts: [
        { type: "text", text: "[from w1] done" },
        { type: "text", text: "added by the CLI", synthetic: true },
        { type: "file", url: "file:///x" },
        { type: "text", text: "second line" },
      ],
    },
  )
  assert.deepEqual(calls(), [
    { event: "chat.message", payload: { sessionID: "s1", prompt: "[from w1] done\nsecond line" } },
  ])
})

test("chat.message passes the model of the prompt and its variant", async () => {
  const { plugin } = await load({ "chat.message": hook("chat.message") })
  const model = { providerID: "anthropic", modelID: "claude-sonnet-5-5", variant: "high" }
  await plugin["chat.message"](
    { sessionID: "s1" },
    { message: { role: "user", model }, parts: [{ type: "text", text: "hi" }] },
  )
  assert.deepEqual(calls(), [
    {
      event: "chat.message",
      payload: { sessionID: "s1", prompt: "hi", model: "anthropic/claude-sonnet-5-5", variant: "high" },
    },
  ])
})

test("chat.message without a model passes the prompt alone", async () => {
  const { plugin } = await load({ "chat.message": hook("chat.message") })
  const text = [{ type: "text", text: "hi" }]
  await plugin["chat.message"]({ sessionID: "s1" }, { message: { role: "user" }, parts: text })
  await plugin["chat.message"]({ sessionID: "s1" }, { message: { model: { modelID: "m" } }, parts: text })
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: text })
  const plain = { event: "chat.message", payload: { sessionID: "s1", prompt: "hi" } }
  assert.deepEqual(calls(), [plain, plain, plain])
})

test("session.idle sends what the hook prints as the next message", async () => {
  const { plugin, client } = await load({ "session.idle": hook("session.idle", "[from w1] hi") })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1" } }])
  assert.deepEqual(client.prompts, [
    { path: { id: "s1" }, body: { parts: [{ type: "text", text: "[from w1] hi" }] } },
  ])
})

test("session.idle sends nothing when the hook prints nothing", async () => {
  const { plugin, client } = await load({ "session.idle": hook("session.idle") })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.equal(calls().length, 1)
  assert.deepEqual(client.prompts, [])
})

// A turn that ends on an error (Kilo 7.8.3, OpenCode 1.18.34): "session.error", then
// "session.idle" of the same session. The human's Esc is a MessageAbortedError.
const API_ERROR = { name: "APIError", data: { message: "Overloaded", statusCode: 529 } }

function sessionEvent(type, sessionID, more = {}) {
  return { event: { type, properties: { sessionID, ...more } } }
}

test("an error, then idle, give one turn end with the error", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  await plugin.event(sessionEvent("session.error", "s1", { error: API_ERROR }))
  await plugin.event(sessionEvent("session.idle", "s1"))
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [] })
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [
    {
      event: "session.idle",
      payload: { sessionID: "s1", error: { name: "APIError", message: "Overloaded", status: 529 } },
    },
    { event: "session.idle", payload: { sessionID: "s1" } },
  ])
})

test("an error with no status of a server says none", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  const error = { name: "UnknownError", data: { message: "broke", statusCode: "soon" } }
  await plugin.event(sessionEvent("session.error", "s1", { error }))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [
    {
      event: "session.idle",
      payload: { sessionID: "s1", error: { name: "UnknownError", message: "broke" } },
    },
  ])
})

// A server's 500 (OpenCode 1.18.35, Kilo 7.8.8): "session.error", then two "session.idle".
test("the second idle of a turn that ended on an error is no turn's end", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  await plugin.event(sessionEvent("session.error", "s1", { error: API_ERROR }))
  await plugin.event(sessionEvent("session.idle", "s1"))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [
    {
      event: "session.idle",
      payload: { sessionID: "s1", error: { name: "APIError", message: "Overloaded", status: 529 } },
    },
  ])
})

test("a clean turn's idles all reach the hook", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  await plugin.event(sessionEvent("session.idle", "s1"))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.equal(calls().length, 2)
})

test("an error without a message is passed by its name", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  const aborted = { name: "MessageAbortedError", data: {} }
  await plugin.event(sessionEvent("session.error", "s1", { error: aborted }))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [
    { event: "session.idle", payload: { sessionID: "s1", error: { name: "MessageAbortedError" } } },
  ])
})

test("an error of another session or a subagent's is not taken for the turn's", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  const info = { id: "sub", parentID: "s1" }
  await plugin.event({ event: { type: "session.created", properties: { info } } })
  await plugin.event(sessionEvent("session.error", "sub", { error: API_ERROR }))
  await plugin.event(sessionEvent("session.error", "s2", { error: API_ERROR }))
  await plugin.event(sessionEvent("session.error", undefined, { error: API_ERROR }))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1" } }])
})

test("an error the CLI compacts its way out of ends no turn", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  const overflow = { name: "ContextOverflowError", data: { message: "too long" } }
  await plugin.event(sessionEvent("session.error", "s1", { error: overflow }))
  await plugin.event(sessionEvent("session.compacted", "s1"))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1" } }])
})

// A model too small for the agent's request (OpenCode 1.18.35): each round is an overflow, a
// compaction whose own model step succeeds, and "session.compacted", with no idle ever.
const OVERFLOW = { name: "ContextOverflowError", data: { message: "too long." } }
const STOPPED = { name: "ContextOverflowError", message: "too long.", stopped: 3 }

function step(sessionID, messageID) {
  const part = { type: "step-finish", sessionID, messageID }
  return sessionEvent("message.part.updated", sessionID, { part })
}

async function compactionRound(plugin, sessionID, n) {
  await plugin.event(sessionEvent("session.error", sessionID, { error: OVERFLOW }))
  const info = { id: `summary${n}`, role: "assistant", summary: true }
  await plugin.event(sessionEvent("message.updated", sessionID, { info }))
  await plugin.event(step(sessionID, `summary${n}`))
  await plugin.event(sessionEvent("session.compacted", sessionID))
}

test("the third overflow in a row stops the turn, and the turn ends on that error", async () => {
  const { plugin, client } = await load({ "session.idle": hook("session.idle") })
  await compactionRound(plugin, "s1", 1)
  await compactionRound(plugin, "s1", 2)
  assert.deepEqual(client.aborts, [])
  await compactionRound(plugin, "s1", 3)
  assert.deepEqual(client.aborts, [{ path: { id: "s1" } }])
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1", error: STOPPED } }])
})

test("the abort's own error does not replace the stop's", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  for (const n of [1, 2, 3]) await compactionRound(plugin, "s1", n)
  const aborted = { name: "MessageAbortedError", data: {} }
  await plugin.event(sessionEvent("session.error", "s1", { error: aborted }))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1", error: STOPPED } }])
})

test("an abort that fails leaves the stop's error for the turn's end", async () => {
  const client = fakeClient()
  client.session.abort = async () => Promise.reject(new Error("closed"))
  const { plugin } = await load({ "session.idle": hook("session.idle") }, client)
  for (const n of [1, 2, 3]) await compactionRound(plugin, "s1", n)
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1", error: STOPPED } }])
})

test("a step of the turn itself starts the count again", async () => {
  const { plugin, client } = await load({})
  await compactionRound(plugin, "s1", 1)
  await compactionRound(plugin, "s1", 2)
  await plugin.event(step("s1", "answer"))
  await compactionRound(plugin, "s1", 3)
  await compactionRound(plugin, "s1", 4)
  assert.deepEqual(client.aborts, [])
})

test("a compaction alone does not start the count again", async () => {
  const { plugin, client } = await load({})
  for (const n of [1, 2, 3]) await compactionRound(plugin, "s1", n)
  assert.equal(client.aborts.length, 1)
})

test("a new prompt starts the count again", async () => {
  const { plugin, client } = await load({})
  await compactionRound(plugin, "s1", 1)
  await compactionRound(plugin, "s1", 2)
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [] })
  await compactionRound(plugin, "s1", 3)
  await compactionRound(plugin, "s1", 4)
  assert.deepEqual(client.aborts, [])
})

test("the second idle an abort gives is no turn's end", async () => {
  const { plugin } = await load({ "session.idle": hook("session.idle") })
  for (const n of [1, 2, 3]) await compactionRound(plugin, "s1", n)
  await plugin.event(sessionEvent("session.idle", "s1"))
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1", error: STOPPED } }])
})

test("the turn after a stop counts from nothing and ends clean", async () => {
  const { plugin, client } = await load({ "session.idle": hook("session.idle") })
  for (const n of [1, 2, 3]) await compactionRound(plugin, "s1", n)
  await plugin.event(sessionEvent("session.idle", "s1"))
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [] })
  await compactionRound(plugin, "s1", 4)
  await plugin.event(sessionEvent("session.idle", "s1"))
  assert.equal(client.aborts.length, 1)
  assert.deepEqual(calls()[1], { event: "session.idle", payload: { sessionID: "s1" } })
})

test("overflows of two sessions are counted apart, a subagent's not at all", async () => {
  const { plugin, client } = await load({})
  const info = { id: "sub", parentID: "s1" }
  await plugin.event({ event: { type: "session.created", properties: { info } } })
  for (const n of [1, 2, 3]) await compactionRound(plugin, "sub", n)
  await compactionRound(plugin, "s1", 4)
  await compactionRound(plugin, "s1", 5)
  await compactionRound(plugin, "s2", 6)
  assert.deepEqual(client.aborts, [])
})

// Requests for the human and their answers (Kilo 7.8.3, OpenCode 1.18.34): a request has its
// `id`, an answer names it as `requestID`. A permission refused is replied with reply "reject".
const REQUESTS = {
  "permission.asked": { id: "per_1", sessionID: "s1", permission: "edit", patterns: ["*"] },
  "permission.replied": { requestID: "per_1", sessionID: "s1", reply: "reject" },
  "question.asked": { id: "que_1", sessionID: "s1", questions: [] },
  "question.replied": { requestID: "que_1", sessionID: "s1", answers: [["yes"]] },
  "question.rejected": { requestID: "que_1", sessionID: "s1" },
}

function requestHooks() {
  return Object.fromEntries(Object.keys(REQUESTS).map((event) => [event, hook(event)]))
}

test("requests for the human and their answers run their hooks with the request's id", async () => {
  const { plugin } = await load(requestHooks())
  for (const [type, properties] of Object.entries(REQUESTS)) {
    await plugin.event({ event: { type, properties } })
  }
  assert.deepEqual(calls(), [
    { event: "permission.asked", payload: { sessionID: "s1", id: "per_1" } },
    { event: "permission.replied", payload: { sessionID: "s1", id: "per_1" } },
    { event: "question.asked", payload: { sessionID: "s1", id: "que_1" } },
    { event: "question.replied", payload: { sessionID: "s1", id: "que_1" } },
    { event: "question.rejected", payload: { sessionID: "s1", id: "que_1" } },
  ])
})

test("requests of subagent sessions are reported, their other events are not", async () => {
  const { plugin, client } = await load({
    "chat.message": hook("chat.message"),
    "session.idle": hook("session.idle", "queued"),
    ...requestHooks(),
  })
  const info = { id: "sub", parentID: "s1" }
  await plugin.event({ event: { type: "session.created", properties: { info } } })
  await plugin["chat.message"]({ sessionID: "sub" }, { parts: [{ type: "text", text: "x" }] })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "sub" } } })
  assert.deepEqual(calls(), [])
  assert.deepEqual(client.prompts, [])
  // The agent waits for the human all the same when its subagent asks.
  for (const [type, properties] of Object.entries(REQUESTS)) {
    await plugin.event({ event: { type, properties: { ...properties, sessionID: "sub" } } })
  }
  assert.deepEqual(
    calls().map((call) => [call.event, call.payload.sessionID]),
    Object.keys(REQUESTS).map((event) => [event, "sub"]),
  )
  rmSync(log)
  // The main session is still reported.
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.deepEqual(calls(), [{ event: "session.idle", payload: { sessionID: "s1" } }])
})

test("events without a hook are skipped", async () => {
  const plugin = await LadoPlugin({ client: fakeClient(), directory: "/repo" })
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [] })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  await plugin.event({ event: { type: "permission.asked", properties: { sessionID: "s1" } } })
  await plugin.dispose()
  assert.deepEqual(calls(), [])
})

test("a failing hook never throws", async () => {
  const failing = { "session.idle": ["/nonexistent/lado"] }
  for (const event of ["chat.message", "permission.asked", "dispose"]) {
    failing[event] = [process.execPath, "-e", "process.exit(3)"]
  }
  const { plugin, client } = await load(failing)
  await plugin["chat.message"]({ sessionID: "s1" }, { parts: [] })
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  await plugin.event({ event: { type: "permission.asked", properties: { sessionID: "s1" } } })
  await plugin.event({ event: { type: "session.idle" } }) // no properties at all
  await plugin.dispose()
  assert.deepEqual(client.prompts, [])
})

test("a failing client never throws", async () => {
  const client = { session: { promptAsync: async () => Promise.reject(new Error("closed")) } }
  const { plugin } = await load({ "session.idle": hook("session.idle", "hi") }, client)
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.equal(calls().length, 1)
})

test("a client that cannot send the hook's output reports it with plugin.error", async () => {
  const client = { session: { promptAsync: async () => Promise.reject(new Error("closed")) } }
  const hooks = { "session.idle": hook("session.idle", "hi"), "plugin.error": hook("plugin.error") }
  const { plugin } = await load(hooks, client)
  await plugin.event({ event: { type: "session.idle", properties: { sessionID: "s1" } } })
  assert.deepEqual(calls(), [
    { event: "session.idle", payload: { sessionID: "s1" } },
    {
      event: "plugin.error",
      payload: { sessionID: "s1", error: { name: "promptAsync", message: "closed" } },
    },
  ])
})

test("dispose runs its hook", async () => {
  const { plugin } = await load({ dispose: hook("dispose") })
  await plugin.dispose()
  assert.deepEqual(calls(), [{ event: "dispose", payload: {} }])
})
