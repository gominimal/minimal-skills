import { accessSync, constants, readFileSync } from "node:fs"
import type { Plugin } from "@opencode/plugin"

const signature = /command not found|fish: unknown command|cannot run interactive tasks/i

const minPath = process.env.MINIMAL_SANDBOX_MIN_PATH || "/usr/bin/min"
const textDir = process.env.MINIMAL_SANDBOX_TEXT_DIR || "/usr/share/opencode/minimal"

function executable(file: string) {
  try {
    accessSync(file, constants.X_OK)
    return true
  } catch {
    return false
  }
}

function readText(name: string) {
  try {
    return readFileSync(`${textDir}/${name}`, "utf8").trimEnd()
  } catch {
    return ""
  }
}

function texts(content: unknown): string[] {
  if (typeof content === "string") return [content]
  if (!Array.isArray(content)) return []
  return content.flatMap((part) => (part?.type === "text" && typeof part.text === "string" ? [part.text] : []))
}

export default {
  id: "minimal.sandbox",
  setup: async (ctx) => {
    if (!executable(minPath)) return
    await ctx.session.hook("context", (event) => {
      try {
        const text = readText("primer.md")
        if (text) event.system.push({ type: "text", text })
      } catch {}
    })
    await ctx.tool.hook("execute.after", (event) => {
      try {
        if (event.tool !== "shell" || event.codemode || event.status !== "completed") return
        const exit = (event.result.metadata as { exit?: unknown } | undefined)?.exit
        if (typeof exit !== "number" || exit === 0) return
        const parts = texts(event.result.content)
        if (parts.length === 0 || !signature.test(parts.join("\n"))) return
        const text = readText("denial.md")
        if (!text) return
        const existing = Array.isArray(event.result.content)
          ? event.result.content
          : parts.map((part) => ({ type: "text" as const, text: part }))
        event.result = { ...event.result, content: [...existing, { type: "text" as const, text }] }
      } catch {}
    })
  },
} satisfies Plugin.Plugin
