// Jarvis consent hook for OpenCode (verified against OpenCode 2.4.3).
// The Jarvis-generated config denies every tool permission; this hook is
// defence in depth: no permission decision is auto-allowed and nothing is
// ever left waiting for an interactive OpenCode prompt. The one exception is
// the consent MCP tool itself, which already asks on screen in run_tool().
import { spawnSync } from "node:child_process"
import path from "node:path"
import { fileURLToPath } from "node:url"

const HERE = path.dirname(fileURLToPath(import.meta.url))
const DEFAULT_BRIDGE = path.resolve(HERE, "../../bin/jarvis_consent_bridge.py")
const JARVIS_TOOL = /^jarvis(?:[._-]run|__run)(?::.*)?$/i

function short(value, limit = 400) {
  const text = String(value ?? "")
  return text.length > limit ? `${text.slice(0, limit)}…` : text
}

function isJarvisTool(event) {
  return event.action === "jarvis_run" ||
    (event.action === "server_tool" && Array.isArray(event.resources) &&
     event.resources.some((r) => JARVIS_TOOL.test(String(r))))
}

function decision(options, event) {
  const bridge = typeof options.bridge === "string" && options.bridge
    ? options.bridge
    : DEFAULT_BRIDGE
  const resources = Array.isArray(event.resources) ? event.resources : []
  const request = JSON.stringify({
    action: short(event.action, 120),
    resources: resources.slice(0, 20).map((r) => short(r, 400)),
    metadata: event.metadata && typeof event.metadata === "object" ? event.metadata : {},
    sessionID: short(event.sessionID, 120),
    agent: short(event.agent, 120),
    source: event.source && typeof event.source === "object" ? event.source : undefined,
    effect: event.effect,
    // The consent tool already prompts inside run_tool(). The hook only has to
    // bind that permission to this OpenCode session and verified Jarvis turn.
    verifyOnly: isJarvisTool(event) && event.effect === "allow",
  })
  const proc = spawnSync(process.env.JARVIS_PYTHON || "python3", [bridge], {
    input: request,
    encoding: "utf8",
    timeout: 120000,
    maxBuffer: 1024 * 1024,
  })
  if (proc.error || proc.status !== 0) {
    return { effect: "deny", message: "Jarvis consent bridge unavailable; denied." }
  }
  try {
    const reply = JSON.parse(proc.stdout)
    if (reply && (reply.effect === "allow" || reply.effect === "deny" || reply.effect === "ask")) {
      return { effect: reply.effect, message: short(reply.message || "", 400) }
    }
  } catch (_) {
    // fall through to deny
  }
  return { effect: "deny", message: "Jarvis consent bridge returned an invalid decision." }
}

export default {
  id: "jarvis-consent",
  async setup(ctx) {
    const options = (ctx.options && typeof ctx.options === "object") ? ctx.options : {}
    await ctx.permission.hook("evaluate", (event) => {
      // Never lift a configured deny. Allow decisions for ordinary tools need
      // no bridge call; the consent tool still needs session/turn binding.
      if (event.effect === "deny") return
      if (event.effect === "allow" && !isJarvisTool(event)) return
      const result = decision(options, event)
      event.effect = result.effect
      event.message = result.message
    })
  },
}
