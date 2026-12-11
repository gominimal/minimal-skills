import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { accessSync, constants, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const denialPattern = /command not found|fish: unknown command|cannot run interactive tasks/i;

function inMinimalSandbox(): boolean {
	try {
		accessSync(process.env.MINIMAL_SANDBOX_MIN_PATH || "/usr/bin/min", constants.X_OK);
		return true;
	} catch {
		return false;
	}
}

function readText(name: string): string | undefined {
	try {
		const text = readFileSync(join(here, name), "utf8").trim();
		return text === "" ? undefined : text;
	} catch {
		return undefined;
	}
}

export default function (pi: ExtensionAPI) {
	pi.on("before_agent_start", (event) => {
		if (!inMinimalSandbox()) return;
		const primer = readText("primer.md");
		if (primer === undefined) return;
		event.systemPromptOptions.sections.minimal_sandbox = primer;
	});

	pi.on("tool_result", (event) => {
		if (event.toolName !== "bash" || !event.isError || !inMinimalSandbox()) return;
		const output = event.content
			.map((block) => (block.type === "text" ? block.text : ""))
			.join("\n");
		if (!denialPattern.test(output)) return;
		const denial = readText("denial.md");
		if (denial === undefined) return;
		return {
			content: [...event.content, { type: "text", text: denial }],
			structuredContent: event.structuredContent,
		};
	});
}
